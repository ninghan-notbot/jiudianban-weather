"""Verify the actual Pages generation and bind its hashes to this collector attempt."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import Request, urlopen

from collection_windows import SHANGHAI, automatic_row, automatic_run, daily_target, scheduled_cutoff
from projection_checks import (
    DAILY, DATA_FILES, LEDGER, LONG, MONTHLY, OBSERVATIONS, daily_archive, iso_day, monthly_projection,
    observation_projection, require, share_history,
)

from public_projection_dates import Bounds
from public_receipts import checked_ledger, ledger_json, minute_proof_fields, public_json, receipt as checked_receipt


PUBLIC = 'https://ninghan-notbot.github.io/jiudianban-weather/'
RECEIPT = Path('run-receipt.json')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def matching_publication(ledger,receipt):
    if receipt['collection_mode']=='minute':
        if 'prior_observations_sha256' not in receipt:
            return None
        item=ledger['minute_publication']
        require(all(item.get(key)==value for key,value in minute_proof_fields(receipt).items()
                    if key!='publication_verified_at'),'Minute ledger slot belongs to another publication')
        return item
    key=(receipt['run_id'],receipt['run_attempt'])
    matched=[row for row in ledger['runs'] if (row['run_id'],row['run_attempt'])==key]
    require(len(matched)==1 and all(matched[0].get(k)==v for k,v in receipt.items()
                                   if k!='publication_verified_at'),'Ledger does not have exactly this collector receipt')
    return matched[0]


def check():
    receipt = public_json(RECEIPT.read_bytes())
    checked_receipt(receipt)
    ledger = ledger_json(Path(LEDGER).read_bytes())
    expected = receipt['expected_public_hashes']
    require(receipt['run_id'] == os.environ['GITHUB_RUN_ID'] and
            receipt['run_attempt'] == int(os.environ['GITHUB_RUN_ATTEMPT']) and
            receipt['collection_status'] in ('complete', 'waiting_disclosure', 'failed', 'skipped'),
            'Collector receipt belongs to another run or attempt')
    require(set(expected) == set(DATA_FILES) and
            expected == {file: sha(Path(file).read_bytes()) for file in DATA_FILES},
            'Collector receipt does not match staged projections')
    if receipt['collection_status'] == 'failed':
        committed = {file: sha(subprocess.check_output(['git', 'show', 'HEAD:'+file])) for file in DATA_FILES}
        require(receipt['preserved_baseline_hashes'] == expected == committed and not receipt['natural_eod_candidate'],
                'Failed collection attempted to replace its preserved baseline')
    if receipt['collection_mode']=='minute':
        protected=tuple(file for file in DATA_FILES if file!=OBSERVATIONS)
        committed={file:sha(subprocess.check_output(['git','show','HEAD:'+file])) for file in protected}
        require(all(expected[file]==committed[file] for file in protected),
                'A minute run cannot replace ETF disclosures or monthly data')
        if receipt['run_attempt']!=1:
            require('prior_observations_sha256' not in receipt and all(
                sha(Path(file).read_bytes())==sha(subprocess.check_output(['git','show','HEAD:'+file]))
                for file in (OBSERVATIONS,LEDGER)), 'A minute rerun cannot replace observations or their first-attempt proof')
        previous_obs=sha(subprocess.check_output(['git','show','HEAD:'+OBSERVATIONS]))
        require(previous_obs in (expected[OBSERVATIONS],receipt.get('prior_observations_sha256')),
                'Minute observation did not start from the published archive')
    matching_publication(ledger,receipt)
    return receipt


def readback(phase):
    receipt = check()
    expected = {**receipt['expected_public_hashes'], LEDGER: sha(Path(LEDGER).read_bytes())}
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    for file, digest in expected.items():
        require(sha(subprocess.check_output(['git', 'show', commit+':'+file])) == digest,
                'Committed projection does not match expected digest: '+file)
    if os.environ.get('JDB_CONTENT_CHANGED') == '1':
        url = 'https://api.github.com/repos/'+os.environ['GITHUB_REPOSITORY']+'/pages/builds'
        headers = {'Authorization': 'Bearer '+os.environ['GH_TOKEN'], 'Accept': 'application/vnd.github+json',
                   'X-GitHub-Api-Version': '2022-11-28'}
        with urlopen(Request(url, headers=headers, data=b'{}', method='POST'), timeout=25) as response:
            print('Pages rebuild requested', response.status)
    for attempt in range(24):
        verified = {}
        for file, digest in expected.items():
            try:
                request = Request(PUBLIC+file, headers={'Cache-Control': 'no-cache'})
                with urlopen(request, timeout=15) as response:
                    actual = sha(response.read())
                    if response.status == 200 and actual == digest:
                        verified[file] = actual
            except (OSError, TimeoutError) as error:
                print('Waiting for canonical file', file, type(error).__name__)
        if verified == expected:
            break
        if attempt < 23:
            time.sleep(20)
    else:
        raise RuntimeError('Unverified canonical files: '+','.join(sorted(expected.keys()-verified.keys())))

    checked = datetime.now(timezone.utc).isoformat()
    if phase == 'before-ledger':
        ledger_path = Path(LEDGER)
        ledger = ledger_json(ledger_path.read_bytes())
        item = matching_publication(ledger,receipt)
        if item is not None:
            item.update(publication_verified_at=checked, actual_public_hashes=verified,
                        publication_scope='before_ledger_writeback', publication_commit=commit)
            checked_ledger(ledger)
            ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    if phase == 'final':
        receipt.update(publication_verified_at=checked, actual_public_hashes=verified,
                       actual_public_sha256=verified[DAILY], final_publication={
                           'commit': commit, 'verified_at': checked, 'url': PUBLIC,
                           'actual_public_hashes': verified, 'expected_public_hashes': expected})
        checked_receipt(receipt)
        RECEIPT.write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
        if receipt['collection_status'] == 'failed':
            raise RuntimeError('Dated collection failed; preserved projection and diagnostic receipt verified')
    print('Canonical public data and ledger hashes verified', len(verified))

def digest_text(value, length=64):
    return isinstance(value, str) and len(value) == length and all(char in '0123456789abcdef' for char in value)


def scheduled_attempt(info, run_id, *, completed=False, trigger='schedule', proof=None):
    """First attempt of an automatically started run (GitHub schedule or proven Cloudflare dispatch)."""
    return (isinstance(info, dict) and str(info.get('id')) == run_id and
            automatic_run(info, trigger, proof) and type(info.get('run_attempt')) is int and info['run_attempt'] == 1 and
            info.get('head_branch') == 'main' and
            (not completed or (info.get('status') == 'completed' and info.get('conclusion') == 'success')))


def original_upload(outcome, states):
    return (outcome.get('http') == 200 and outcome.get('state') in states and
            digest_text(outcome.get('sha256')) and outcome['sha256'] == outcome.get('source_sha256'))


def natural_manifest(row, calendar):
    """Preflight historical receipt evidence before doing any immutable readback."""
    try:
        day = row['share_date']
        run_id = row['run_id']
        initial = row['run_api']
        cron = row['schedule']
        expected, actual = row['expected_public_hashes'], row['actual_public_hashes']
        executed = datetime.fromisoformat(row['executed_at'])
        verified_at = datetime.fromisoformat(row['publication_verified_at'])
        cutoff = scheduled_cutoff(initial['created_at'], cron)
        shanghai = executed.astimezone(SHANGHAI)
        eligible, superseded, recovery = daily_target(calendar, cutoff, shanghai, day, cron, False)
        if not (
            row.get('proof_version') == 2 and row.get('natural_eod_candidate') is True and
            isinstance(run_id, str) and run_id.isascii() and run_id.isdecimal() and
            type(row.get('run_attempt')) is int and row['run_attempt'] == 1 and
            automatic_row(initial, row) and
            scheduled_attempt(initial, run_id, trigger=row.get('trigger', 'schedule'), proof=row.get('dispatch_proof')) and
            row.get('collection_mode') == 'full_daily' and row.get('collection_status', 'complete') == 'complete' and
            iso_day(day) and day in calendar and row.get('latest_completed_market_date') == day and
            not superseded and not recovery and eligible[-1] == day and
            executed.tzinfo is not None and verified_at.tzinfo is not None and cutoff <= executed <= verified_at and
            row.get('scheduled_cutoff_shanghai') == cutoff.isoformat() and
            row.get('execution_date_shanghai') == shanghai.date().isoformat() and
            (row.get('same_date_fund_coverage'), row.get('core_delta_coverage'), row.get('core_nav_coverage'),
             row.get('same_day_core_nav_uploads')) == (37, 34, 34, 34) and
            row.get('verified_market_uploads') == {'sse': True, 'szse': True} and
            row.get('publication_scope') == 'before_ledger_writeback' and digest_text(row.get('publication_commit'), 40) and
            set(expected) == set(DATA_FILES) and set(actual) == {*DATA_FILES, LEDGER} and
            row.get('public_daily_sha256') == expected[DAILY] and
            all(digest_text(value) for value in actual.values()) and
            all(expected[file] == actual[file] for file in DATA_FILES)
        ):
            return None
        return actual
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None


def immutable_file(commit, file):
    """Read only a named public file from the specified immutable generation."""
    require(digest_text(commit,40) and file in (*DATA_FILES,LEDGER),'Invalid immutable publication identity')
    found = subprocess.run(['git','cat-file','-e',commit+'^{commit}'],
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
    if found:
        result=subprocess.run(['git','show',commit+':'+file],capture_output=True)
        if result.returncode==0:
            return result.stdout
    base='https://raw.githubusercontent.com/ninghan-notbot/jiudianban-weather/'
    with urlopen(Request(base+commit+'/'+file,headers={'User-Agent':'Jiudianban publication proof'}),timeout=6) as response:
        require(response.status==200,'Immutable publication bytes unavailable')
        return response.read()


def historic_blobs(commit, expected):
    """Read the exact historic Git generation, including from a shallow checkout."""
    with ThreadPoolExecutor(max_workers=len(expected)) as pool:
        blobs = dict(zip(expected, pool.map(lambda file:immutable_file(commit,file),expected)))
    require(all(sha(blobs[file]) == digest for file, digest in expected.items()),
            'Immutable publication digest mismatch')
    return blobs


def historical_natural_proof(row, manifest, cache):
    try:
        key = (row['publication_commit'], tuple(sorted(manifest.items())))
        if key not in cache:
            # Bound the byte cache, not the set of candidates we can prove.
            if len(cache)==4:
                cache.popitem(last=False)
            cache[key] = None
            cache[key] = historic_blobs(row['publication_commit'], manifest)
        cache.move_to_end(key)
        blobs=cache[key]
        if blobs is None:
            return False
        ledger = ledger_json(blobs[LEDGER])
        originals = [item for item in ledger['runs']
                     if (item['run_id'], item['run_attempt']) == (row['run_id'], 1)]
        fields = ('proof_version', 'event', 'run_api', 'scheduled_cutoff_shanghai', 'executed_at',
                  'execution_date_shanghai', 'latest_completed_market_date', 'share_date', 'collection_mode',
                  'schedule', 'natural_eod_candidate', 'same_date_fund_coverage', 'core_nav_coverage',
                  'core_delta_coverage', 'same_day_core_nav_uploads', 'verified_market_uploads',
                  'public_daily_sha256', 'expected_public_hashes', 'source_outcomes')
        require(len(originals) == 1 and all(originals[0][key] == row[key] for key in fields),
                'Immutable ledger belongs to another collector receipt')
        daily = json.loads(blobs[DAILY], parse_float=Decimal)
        day = row['share_date']
        require(daily['latest_data_date'] == day and daily_archive(daily) == 34 and
                daily['daily'][-1]['core_summary']['delta_coverage'] == 34, 'Historical daily archive lacks complete target data')
        long = json.loads(blobs[LONG])
        share_history(long, daily)
        observations = json.loads(blobs[OBSERVATIONS])
        observation_projection(observations)
        require(observations.get('etf_analysis') == long, 'Historical observation files disagree')
        monthly = json.loads(blobs[MONTHLY])
        monthly_projection(monthly)
        bounds=Bounds(day,row.get('source_calendar_latest',day),row['execution_date_shanghai'],
                      datetime.fromisoformat(row['publication_verified_at']))
        for projection,kind in ((daily,'daily'),(long,'long'),(observations,'observations'),(monthly,'monthly')):
            bounds.check(projection,kind)
        outcomes = originals[0]['source_outcomes']
        for market, count in (('sse', 21), ('szse', 16)):
            require(any(item.get('market') == market and item.get('date') == day and item.get('verified_date') == day
                        and item.get('coverage') == count and original_upload(item, ('stored', 'already_stored'))
                        for item in outcomes), 'Missing historical target share proof')
        core = {fund['code'] for fund in daily['catalog'] if fund['core']}
        nav_hashes = {item['code']: item['nav_source_sha256'] for item in daily['daily'][-1]['rows']
                      if item['code'] in core and item.get('nav_date') == day}
        proven = {item['code'] for item in outcomes if item.get('market') in ('nav_sse', 'nav_szse')
                  and original_upload(item, ('stored_nav', 'already_stored_nav'))
                  and day in (item.get('verified_from'), item.get('verified_to'))
                  and nav_hashes.get(item['code']) == item['sha256']}
        return core <= proven
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError,
            ArithmeticError, subprocess.CalledProcessError):
        return False


def natural_progress(rows, calendar, run_info):
    """Find the most recent actually verified streak among retained receipts."""
    candidates = {}
    for row in rows:
        manifest = natural_manifest(row, calendar)
        if manifest is not None:
            candidates.setdefault(row['share_date'], []).append((row, manifest))
    for group in candidates.values():
        group.sort(key=lambda pair: (pair[0]['execution_date_shanghai'], pair[0]['executed_at']))
    proofs, commits = {}, OrderedDict()

    def verify(row, manifest):
        rid = row['run_id']
        if rid not in proofs:
            info = run_info(rid, 1)
            proofs[rid] = (scheduled_attempt(info, rid, completed=True, trigger=row.get('trigger', 'schedule'),
                                             proof=row.get('dispatch_proof')) and
                           info.get('created_at') == row['run_api'].get('created_at') and
                           historical_natural_proof(row, manifest, commits))
            if proofs[rid]:
                row['completed_run_api'] = info
        return proofs[rid]

    def ordered_streak(days):
        previous = ''
        result = []
        for day in days:
            match = next((row for row, manifest in candidates.get(day, [])
                          if row['execution_date_shanghai'] > previous and verify(row, manifest)), None)
            if match is None:
                break
            previous = match['execution_date_shanghai']
            result.append({'share_date':day,'execution_date_shanghai':previous,'run_id':match['run_id']})
        return result

    matched = []
    for size in (3, 2, 1):
        for end in range(len(calendar), size-1, -1):
            days = calendar[end-size:end]
            if not all(day in candidates for day in days):
                continue
            found = ordered_streak(days)
            if len(found) == size:
                matched = found
                break
        if matched:
            break
    verified = [row for row in rows if proofs.get(row['run_id']) is True and row.get('run_attempt')==1]
    return {
        'state': 'PASS' if len(matched) == 3 else 'OBSERVING', 'required_consecutive_market_dates': 3,
        'verified_market_dates': sorted({row['share_date'] for row in verified}),
        'distinct_execution_dates': sorted({row['execution_date_shanghai'] for row in verified}),
        'matched_natural_runs': matched,
        'basis': 'First scheduled attempts, verified exchange and NAV receipts, immutable five-file readbacks, '
                 'three consecutive market dates and strictly increasing Shanghai execution dates.',
    }


if __name__ == '__main__':
    command, = sys.argv[1:]
    if command == 'check':
        check()
    elif command in ('before-ledger', 'final'):
        readback(command)
    else:
        raise SystemExit('Usage: verify_publication.py check|before-ledger|final')
