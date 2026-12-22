#!/usr/bin/env python3
"""Claim this collector run's daily window once, before any collection step runs.

The Worker keeps one owner per (window, planned Shanghai slot). The first automatic run
to claim a slot collects it; any later automatic run for the same slot (for example the
late GitHub schedule after a punctual Cloudflare dispatch) is marked duplicate and every
collection step is skipped. Hand-started runs never claim a slot and never count as
automatic; a dispatch whose Worker proof cannot be verified is treated as hand-started.
"""
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from collection_windows import DAILY, automatic_run, scheduled_cutoff
from public_receipts import run_meta

WORKER = 'https://jiudianban-weather-test.jiudianban-market-weather.workers.dev'
TRIGGERS = ('schedule', 'cloudflare', 'manual')


def read_json(request, timeout):
    request.add_header('User-Agent', 'Jiudianban-Collector/1.0')
    for delay in (2, 4, 8, None):
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read())
        except HTTPError as error:
            error.close()
            if not 500 <= error.code < 600 or delay is None:
                raise
        except (URLError, TimeoutError, ConnectionError):
            if delay is None:
                raise
        time.sleep(delay)


def diagnostic(error):
    return 'HTTP ' + str(error.code) if isinstance(error, HTTPError) else type(error).__name__


def github_run(run_id):
    token, repo = os.environ.get('GH_TOKEN'), os.environ.get('GITHUB_REPOSITORY')
    if not (token and repo and str(run_id).isdigit()):
        return None
    url = f'https://api.github.com/repos/{repo}/actions/runs/{run_id}/attempts/1'
    request = Request(url, headers={'Authorization': 'Bearer ' + token,
                                    'Accept': 'application/vnd.github+json'})
    try:
        return run_meta(read_json(request, 10), run_id, 1)
    except (HTTPError, URLError, OSError, ValueError) as error:
        print('GitHub run lookup:', diagnostic(error), file=sys.stderr)
        return None


def worker_claim(body):
    secret = os.environ.get('DAILY_INGEST_SECRET', '')
    request = Request(WORKER + '/api/private/run-claim', data=json.dumps(body).encode(), method='POST',
                      headers={'Authorization': 'Bearer ' + secret, 'Content-Type': 'application/json'})
    return read_json(request, 15)


def decide(event, cron, nonce, run_id, info, claim):
    """Pure decision used by the workflow and by the deterministic tests."""
    result = {'run_id': run_id, 'event': event, 'window': cron if cron in DAILY else '',
              'trigger': 'schedule' if event == 'schedule' else 'manual',
              'proof': None, 'duplicate': False, 'claim': 'not_applicable', 'owner_run_id': None}
    if cron not in DAILY or event not in ('schedule', 'workflow_dispatch'):
        return result
    if event == 'workflow_dispatch' and not nonce:
        return result
    if info is None:
        result['claim'] = 'run_identity_unavailable'
        return result
    body = {'run_id': run_id, 'run_created_at': info['created_at'], 'window': cron,
            'planned_shanghai': scheduled_cutoff(info['created_at'], cron).isoformat(),
            'trigger': 'schedule' if event == 'schedule' else 'cloudflare'}
    if event == 'workflow_dispatch':
        body['nonce'] = nonce
    try:
        reply = claim(body)
    except (HTTPError, URLError, OSError, ValueError, TimeoutError) as error:
        result['claim_error'] = diagnostic(error)
        result['claim'] = 'worker_unavailable'
        return result
    def reject(claim_status):
        result['claim'] = claim_status
        reason = str(reply.get('reason') or '') if isinstance(reply, dict) else ''
        if re.fullmatch(r'[A-Za-z0-9_]{1,40}', reason) and reason != nonce:
            result['claim_reason'] = reason
        return result

    if not isinstance(reply, dict) or reply.get('trigger') not in TRIGGERS:
        return reject('worker_reply_invalid')
    proof = reply.get('proof') if reply['trigger'] == 'cloudflare' else None
    if reply['trigger'] == 'cloudflare' and not automatic_run(info, 'cloudflare', proof):
        return reject('dispatch_proof_rejected')
    if reply['trigger'] == 'manual' or (reply['trigger'] == 'schedule') != (event == 'schedule'):
        return reject('dispatch_proof_rejected' if event == 'workflow_dispatch' else 'worker_reply_invalid')
    owner = str(reply.get('owner_run_id') or '')
    result.update(trigger=reply['trigger'], proof=proof, owner_run_id=owner or None,
                  claim='owner' if owner == run_id else 'duplicate', duplicate=bool(owner) and owner != run_id)
    if not owner:
        return reject('worker_reply_invalid')
    return result


def main():
    event = os.environ.get('GITHUB_EVENT_NAME', '')
    cron = os.environ.get('JDB_SCHEDULE', '')
    nonce = os.environ.get('JDB_NONCE', '').strip().lower()
    run_id = os.environ.get('GITHUB_RUN_ID', '')
    needs_info = cron in DAILY and (event == 'schedule' or (event == 'workflow_dispatch' and nonce))
    info = github_run(run_id) if needs_info else None
    result = decide(event, cron, nonce, run_id, info, worker_claim)
    out = Path(os.environ.get('JDB_TRIGGER_FILE', 'run-trigger.json'))
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    if needs_info:
        import os as _os
        _first_attempt = _os.environ.get('GITHUB_RUN_ATTEMPT') == '1'
        _run_id = '' if run_id is None else str(run_id)
        _owner_raw = result.get('owner_run_id') if isinstance(result, dict) else None
        _owner = '' if _owner_raw is None else str(_owner_raw)
        _dup = result.get('duplicate') if isinstance(result, dict) else None
        _confirmed_owner = _dup is False and bool(_owner) and bool(_run_id) and _owner == _run_id and _first_attempt
        _confirmed_duplicate = _dup is True and bool(_owner) and _owner != _run_id
        if not (_confirmed_owner or _confirmed_duplicate):
            raise SystemExit(
                f"daily claim not confirmed: claim={result['claim']} error={result.get('claim_error', '-')} "
                f"reason={result.get('claim_reason', '-')} "
                'duplicate=%r owner_run_id=%r run_id=%r GITHUB_RUN_ATTEMPT=%r'
                % (_dup, _owner, _run_id, _os.environ.get('GITHUB_RUN_ATTEMPT'))
            )
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as handle:
            handle.write('skip=' + ('true' if result['duplicate'] else 'false') + '\n')
    print(json.dumps({key: result[key] for key in ('trigger', 'window', 'claim', 'duplicate', 'owner_run_id')}))
    if result['duplicate']:
        print('::notice title=Jiudianban duplicate window skipped::' + result['window'] + ' owned by run ' +
              str(result['owner_run_id']), flush=True)


if __name__ == '__main__':
    sys.exit(main())
