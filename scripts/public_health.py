"""Read the public generation and prove health from dated collector and canonical facts."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from collection_windows import (
    DAILY as DAILY_WINDOWS, MINUTE, SATURDAY, SHANGHAI, automatic_row, closed_sessions, daily_target, exchange_sessions,
    scheduled_cutoff,
    target_fault,
)
from projection_checks import (
    AMOUNT, DAILY, DATA_FILES, LEDGER, LONG, MONTHLY, OBSERVATIONS, daily_archive, iso_day, monthly_projection,
    observation_projection, require, share_history,
)

from public_projection_dates import Bounds
from public_receipts import confirmed_disclosure_wait, identifier, ledger_json, minute_proof_fields
from verify_publication import immutable_file

AUTOMATIC_EVENTS = ('schedule', 'workflow_dispatch')

PUBLIC = 'https://ninghan-notbot.github.io/jiudianban-weather/'
GITHUB = 'https://api.github.com/repos/ninghan-notbot/jiudianban-weather'
HEARTBEAT = ('https://jiudianban-weather-test.jiudianban-market-weather.workers.dev'
             '/api/v1/collection-status?jdb_health=automatic')
QUOTE_CALENDAR = ('https://yunhq.sse.com.cn:32042/v1/sh1/dayk/000001'
                  '?select=date,open,high,low,close,volume,amount&begin=-40&end=-1')
TARGET_STEP = 'Collect target ETF shares and NAV'
BIND_STEP = 'Bind the collector to the newest public archive'
FINISH_STEP = 'Validate the dated archive and auxiliary projections'
PUBLISH_STEP = 'Publish bounded fund disclosures and original observations'
WORKFLOW_PATH = '.github/workflows/daily-source.yml'
RUN_NAME = 'Daily ETF observatory'
START = 'Jiudianban ETF collection started'
END = 'Jiudianban ETF collection ended'
FULL = ('full_daily', 'late_daytime_recovery')
FAILURES = ('failure', 'timed_out', 'cancelled')
READ_ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, ArithmeticError)


def stamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(url, headers=None):
    headers = {'User-Agent': 'Jiudianban public health', 'Cache-Control': 'no-cache', **(headers or {})}
    authorization = headers.pop('Authorization', None)
    request = Request(url, headers=headers)
    if authorization:
        request.add_unredirected_header('Authorization', authorization)
    with urlopen(request, timeout=8) as response:
        require(response.status == 200, 'Unexpected public HTTP status')
        return response.read()


def witness(url, headers=None):
    return json.loads(read(url, headers))


def calendar_witness(url, headers):
    try:
        return witness(url, headers)
    except HTTPError as error:
        if not 500 <= error.code < 600:
            raise
    except READ_ERRORS:
        pass
    month = url.rsplit('?month=', 1)[1]
    return witness('https://jiudianban-weather-test.jiudianban-market-weather.workers.dev'
                   '/api/v1/trading-calendar?month=' + month, {'User-Agent': 'Jiudianban public health'})


def actions_witness(path):
    token = os.environ.get('HEALTH_ACTIONS_TOKEN')
    return witness(GITHUB + path, {'Authorization': 'Bearer '+token} if token else None)


def market_witness(data):
    market = data.get('market_turnover') or {}
    indices = (data.get('market_brief') or {}).get('indices', [])
    observed = {row['date'] for row in indices
                if iso_day(row.get('date')) and type(row.get('point')) in (int, Decimal) and row['point'] > 0}
    observed.update(row['date'] for row in market.get('history', [])
                    if row.get('complete') is True and iso_day(row.get('date')))
    return max(observed, default=None)


def run_start(run):
    return stamp(run.get('run_started_at') or run['created_at'])


def named_window(name, label):
    prefix = label+' ['
    if isinstance(name, str) and name.startswith(prefix) and name.endswith(']'):
        return name[len(prefix):-1]
    return None


def target_job(job, run, now, active):
    steps = [item for item in job.get('steps', [])
             if item.get('name') == TARGET_STEP or
             (isinstance(item.get('name'), str) and item['name'].startswith(TARGET_STEP+' ['))]
    if len(steps)!=1 or str(job.get('run_id'))!=str(run['id']):
        return None
    step = steps[0]
    if not phase_times(step,run,now):
        return None
    if active and job.get('status') == step.get('status') == 'in_progress':
        return step
    if (not active and job.get('status') == step.get('status') == 'completed'
            and step.get('conclusion') in ('success', *FAILURES)):
        return step
    return None


def phase_times(step,run,now):
    if not step.get('started_at'):
        return None
    begun=stamp(step['started_at'])
    ended=stamp(step['completed_at']) if step.get('completed_at') else now
    return (begun,ended) if run_start(run)<=begun<=ended<=now else None


def dated_mode(cron,run,executed,calendar,share_date,target):
    if cron not in DAILY_WINDOWS or named_window(run.get('display_title'),RUN_NAME) not in (None,cron):
        return None
    cutoff=scheduled_cutoff(run['created_at'],cron)
    eligible,superseded,late=daily_target(calendar,cutoff,executed.astimezone(SHANGHAI),share_date,cron,False)
    if not superseded and eligible and eligible[-1]==target:
        return 'late_daytime_recovery' if late else 'full_daily'
    return None


def planned_target(step,run,calendar,share_date,target,label=TARGET_STEP):
    cron=named_window(step['name'],label)
    return dated_mode(cron,run,stamp(step['started_at']),calendar,share_date,target) is not None


def binding_failed(job, run, due, now, calendar, share_date, target):
    if str(job.get('run_id'))!=str(run['id']) or job.get('status')!='completed':
        return False
    steps=job.get('steps',[])
    bindings=[step for step in steps if named_window(step.get('name'),BIND_STEP) is not None]
    # A terminal bind failure precedes collection. A later started collector
    # means the bind step is not the cause of the current run failure.
    collectors=[step for step in steps if step.get('name')==TARGET_STEP or
                named_window(step.get('name'),TARGET_STEP) is not None]
    if len(bindings)!=1 or any(step.get('conclusion')!='skipped' and step.get('started_at') for step in collectors):
        return False
    step=bindings[0]
    return (step.get('status')=='completed' and step.get('started_at') and
            due<=stamp(step['started_at'])<=now and
            step.get('conclusion') in FAILURES and planned_target(step,run,calendar,share_date,target,BIND_STEP))


def completed_receipt(run, row):
    meta=row.get('run_api') or {}
    return (run.get('event')==meta.get('event') and automatic_row(run,row) and
            run.get('run_attempt')==row.get('run_attempt')==meta.get('run_attempt')==1 and
            str(run.get('id'))==str(row.get('run_id'))==str(meta.get('id')) and
            run.get('head_branch')==meta.get('head_branch')=='main' and
            run.get('status')=='completed' and run.get('created_at')==meta.get('created_at'))


def first_read_proof(row):
    expected=row.get('expected_public_hashes') or {}
    actual=row.get('actual_public_hashes') or {}
    return (bool(row.get('publication_verified_at')) and bool(row.get('publication_commit')) and
            row.get('publication_scope')=='before_ledger_writeback' and
            set(expected)==set(DATA_FILES) and set(actual)=={*DATA_FILES,LEDGER} and
            all(expected[file]==actual[file] for file in DATA_FILES))


def failed_downstream_stage(job,target_step,now):
    if target_step.get('conclusion')!='success':
        return None
    stages=[step for step in job.get('steps',[]) if step.get('name') in (FINISH_STEP,PUBLISH_STEP)
            and step.get('status')=='completed' and step.get('conclusion') in FAILURES]
    if len(stages)!=1 or not stages[0].get('started_at'):
        return None
    stage=stages[0]
    prior_ended=stamp(target_step.get('completed_at') or target_step['started_at'])
    begun=stamp(stage['started_at'])
    if prior_ended<=begun<=now and (not stage.get('completed_at') or begun<=stamp(stage['completed_at'])<=now):
        return stage
    return None


def collector_evidence(job,step,run,row,due,now,calendar,share_date,target):
    """Bind collection to the observed process clock, not a near-boundary job timestamp."""
    begun,ended=phase_times(step,run,now)
    cron=named_window(step['name'],TARGET_STEP)

    def matches(executed,mode,schedule=None):
        if not begun<=executed<=now or executed<due or executed.replace(microsecond=0)>ended:
            return False
        window=cron if schedule is None else schedule
        return ((cron is None or window==cron) and
                dated_mode(window,run,executed,calendar,share_date,target)==mode)

    # A dated receipt also carries the process clock, including when no
    # annotation is visible and publication failed before the first stamp.
    receipt_proves=bool(row and row.get('executed_at') and completed_receipt(run,row) and
                        matches(stamp(row['executed_at']),row['collection_mode'],row.get('schedule')))
    begin_mode=dated_mode(cron,run,begun,calendar,share_date,target)
    assumed=bool(due<=begun and begin_mode and
                 begin_mode==dated_mode(cron,run,ended,calendar,share_date,target))
    annotations=[]
    check_url=job.get('check_run_url') or ''
    if re.fullmatch(re.escape(GITHUB)+r'/check-runs/[0-9]+',check_url):
        try:
            annotations=actions_witness(check_url[len(GITHUB):]+'/annotations?per_page=100')
        except READ_ERRORS:
            # Dated receipts and unambiguous weekday timing still work.
            pass
    prefix=f"{run['id']}/1/"
    started={item['message'] for item in annotations if item.get('title')==START and
             isinstance(item.get('message'),str) and item['message'].startswith(prefix)}
    ended_markers={item['message'] for item in annotations if item.get('title')==END and
                   isinstance(item.get('message'),str)}
    proven=set()
    for marker in started:
        parts=marker[len(prefix):].split('/',2)
        if len(parts)<2 or parts[0]!=target or parts[1] not in FULL:
            continue
        try:
            if len(parts)==3 and matches(stamp(parts[2]),parts[1]):
                proven.add(marker)
            elif len(parts)==2 and assumed and begin_mode==parts[1]:
                # Legacy markers had no clock and can only corroborate an
                # already unambiguous window.
                proven.add(marker)
        except (TypeError,ValueError):
            continue
    # A successful Saturday step may have skipped all source calls. Without
    # dated proof it cannot assign a later publication failure to Friday.
    inferred=not started and assumed and (cron not in SATURDAY or step.get('conclusion') in FAILURES)
    return bool(proven-ended_markers),bool(proven or receipt_proves or inferred)


def activity_for(runs,first_attempt,target,due,now,last_good,note,calendar,share_date,dated_receipts):
    def relevant(run):
        return (due-timedelta(days=1)<=run_start(run)<=now and
                named_window(run.get('display_title'),RUN_NAME) in (None,*DAILY_WINDOWS) and
                (last_good is None or run_start(run)>last_good) and
                (run.get('status')=='in_progress' or
                 (run.get('status')=='completed' and run.get('conclusion') in FAILURES)))

    candidates=[]
    for listed in runs.values():
        if named_window(listed.get('display_title'),RUN_NAME) not in (None,*DAILY_WINDOWS):
            continue
        if listed.get('run_attempt')==1:
            if relevant(listed):
                candidates.append(listed)
        elif due-timedelta(days=1)<=stamp(listed['created_at'])<=now:
            # A later rerun in the list has no bearing on the first attempt.
            original=first_attempt(listed['id'])
            if original and relevant(original):
                candidates.append(original)
    for run in sorted(candidates,key=run_start,reverse=True):
        run_id=str(run['id'])
        job_path='/actions/runs/'+run_id+'/attempts/1/jobs'
        active=run['status']=='in_progress'
        try:
            for job in actions_witness(job_path)['jobs']:
                if type(job.get('run_attempt',1)) is not int or job.get('run_attempt',1)!=1:
                    continue
                if not active and binding_failed(job,run,due,now,calendar,share_date,target):
                    return 'failed',run['id'],BIND_STEP
                step=target_job(job,run,now,active)
                if not step:
                    continue
                collecting,proved=collector_evidence(
                    job,step,run,dated_receipts.get(run_id),due,now,calendar,share_date,target)
                if not active and proved:
                    if step.get('conclusion') in FAILURES:
                        return 'failed',run['id'],TARGET_STEP+' ('+step['conclusion']+')'
                    failed_stage=failed_downstream_stage(job,step,now)
                    if failed_stage:
                        return 'failed',run['id'],failed_stage['name']+' ('+failed_stage['conclusion']+')'
                if active and collecting and any(
                    other.get('id')==job.get('id') and target_job(other,run,now,True)
                    for other in actions_witness(job_path)['jobs']
                ):
                    return 'collecting',run['id'],None
        except READ_ERRORS as error:
            note('Target collection activity unavailable: '+type(error).__name__)
    return None,None,None


def disclosure_body(data):
    # Only the independently published market sections may change.
    return {key:value for key,value in data.items() if key not in ('market_turnover','market_brief')}


def matches_daily_core(current, current_hash, row, immutable):
    expected=row['expected_public_hashes'][DAILY]
    if current_hash==expected:
        return True
    historic=json.loads(immutable(row['publication_commit'],DAILY,expected),parse_float=Decimal)
    daily_archive(historic)
    return disclosure_body(historic)==disclosure_body(current)


def minute_covers(slot, daily, current, hashes, first_attempt, now, immutable):
    if not slot or not first_read_proof(slot):
        return False
    run=first_attempt(slot['run_id']) or {}
    expected=slot['expected_public_hashes']
    if (not completed_receipt(run,slot) or run.get('conclusion')!='success' or
            slot['schedule'] not in MINUTE or named_window(run.get('display_title'),RUN_NAME)!=slot['schedule'] or
            slot['latest_completed_market_date']!=daily['latest_completed_market_date'] or
            slot['share_date']!=daily['share_date'] or
            not all(expected[file]==hashes[file] for file in (OBSERVATIONS,LONG,MONTHLY)) or
            not stamp(daily['publication_verified_at'])<=stamp(slot['executed_at'])<=stamp(slot['publication_verified_at'])<=now):
        return False
    manifest=ledger_json(immutable(slot['publication_commit'],LEDGER,slot['actual_public_hashes'][LEDGER]))
    original=minute_proof_fields(slot)
    original['publication_verified_at']=None
    return manifest.get('minute_publication')==original and matches_daily_core(current,hashes[DAILY],slot,immutable)


def exit_code(summary):
    status = summary.get('health_status')
    if status == 'PASS':
        return 0
    if status in ('WAITING_DISCLOSURE', 'CATCHING_UP'):
        return 2
    if status == 'UNVERIFIED':
        return 3
    if (status == 'RUN_FAILURE' and summary.get('collection_window_status') == 'IN_COLLECTION_WINDOW'
            and summary.get('observed_lag_lower_bound') in (0, 1)
            and summary.get('collection_activity_run_id') is not None
            and summary.get('failed_run_already_alerted') is True
            and summary.get('failed_run_is_final_window') is not True):
        return 4
    return 1


def check():
    now = datetime.now(timezone.utc)
    local = now.astimezone(SHANGHAI)
    warnings = []
    diagnostics = []

    def note(message):
        diagnostics.append(message)

    def warn(message):
        warnings.append(message)

    homepage=read(PUBLIC).decode('utf-8')
    require('id="hero-date"' in homepage and 'daily.js' in homepage,
            'Public root is not the daily ETF homepage')
    daily_bytes = read(PUBLIC+DAILY)
    data = json.loads(daily_bytes, parse_float=Decimal)
    core_count = daily_archive(data)
    share_date = data['latest_data_date']
    latest_market = market_witness(data)
    target = None
    sessions = []
    try:
        month_headers = {'Referer': 'https://www.szse.cn/aboutus/calendar/'}
        calendar = exchange_sessions(lambda url: calendar_witness(url, month_headers), local)
        sessions = closed_sessions(calendar, local)
        target = sessions[-1]
        daily_archive(data, sessions=sessions)
        bounds=Bounds(target,target,calendar[-1],now)
        bounds.check(data,'daily')
    except READ_ERRORS as error:
        target = None
        warn('Official trading sessions or archive dates unavailable: '+type(error).__name__)

    latest_sse = None
    try:
        source = witness(QUOTE_CALENDAR, {'Referer': 'https://www.sse.com.cn/'})
        require(source['code'] == '000001', 'Unexpected SSE index')
        quote_dates = [datetime.strptime(str(row[0]), '%Y%m%d').date().isoformat() for row in source['kline']]
        require(quote_dates and quote_dates == sorted(set(quote_dates)) and quote_dates[-1] <= local.date().isoformat(),
                'Invalid official index dates')
        latest_sse = max(closed_sessions(quote_dates, local), default=None)
        if latest_sse != target or share_date not in quote_dates:
            warn('SSE index quotes do not corroborate the official session and share dates.')
    except READ_ERRORS as error:
        warn('Independent SSE quote dates unavailable: '+type(error).__name__)
    if not latest_market or latest_market < share_date:
        warn('No product market-date witness at or after the share date.')
    source_stamp=data.get('source_snapshot_at')
    source_age_hours=round((now-stamp(source_stamp)).total_seconds()/3600,1) if source_stamp else None
    listed={}
    try:
        # Automatic collector runs are GitHub schedules or Cloudflare-started dispatches.
        for run_event in AUTOMATIC_EVENTS:
            run_path='/actions/workflows/daily-source.yml/runs?event='+run_event+'&branch=main&per_page=100'
            listed.update({identifier(run.get('id')):run for run in actions_witness(run_path)['workflow_runs']
                           if identifier(run.get('id')) and run.get('event')==run_event and run.get('head_branch')=='main'})
    except READ_ERRORS as error:
        note('Recent Actions activity unavailable: '+type(error).__name__)

    original_attempts={}
    attempts_blocked=False

    def first_attempt(run_id):
        nonlocal attempts_blocked
        rid=identifier(run_id)
        if rid is None:
            return None
        if rid not in original_attempts:
            if attempts_blocked:
                return None
            original_attempts[rid]=None
            try:
                candidate=actions_witness('/actions/runs/'+rid+'/attempts/1')
                require(identifier(candidate.get('id'))==rid and type(candidate.get('run_attempt')) is int and
                        candidate['run_attempt']==1 and candidate['event'] in AUTOMATIC_EVENTS and
                        candidate['head_branch']=='main' and candidate['path'].split('@',1)[0]==WORKFLOW_PATH,
                        'Unexpected collector attempt identity')
                require(stamp(candidate['created_at'])<=run_start(candidate)<=now,
                        'Unexpected collector attempt timing')
                original_attempts[rid]=candidate
            except READ_ERRORS as error:
                if isinstance(error,HTTPError) and error.code in (403,429):
                    attempts_blocked=True
                note('Original scheduled attempt unavailable: '+type(error).__name__)
        return original_attempts[rid]
    completion_id = identifier(os.environ.get('HEALTH_SOURCE_RUN_ID')) if os.environ.get('GITHUB_EVENT_NAME')=='workflow_run' else None
    # The recent page may lag the just-completed event.
    completion = first_attempt(completion_id) if completion_id else None
    daily_runs = []
    minute = None
    ledger_matches = False
    ledger_digest = None
    try:
        ledger_bytes = read(PUBLIC+LEDGER)
        ledger = ledger_json(ledger_bytes)
        ledger_digest = sha(ledger_bytes)
        ledger_matches = ledger_bytes == Path(LEDGER).read_bytes()
        if not ledger_matches:
            warn('Public ledger differs from the current checked-out main ledger.')
        minute=ledger.get('minute_publication')
        if ledger_matches and target:
            daily_runs=[row for row in ledger['runs'] if row.get('proof_version')==2 and row.get('run_attempt')==1
                        and row.get('trigger','schedule') in ('schedule','cloudflare')
                        and row.get('latest_completed_market_date')==target
                        and row.get('collection_mode') in FULL]
    except READ_ERRORS as error:
        warn('Published collector evidence unavailable: '+type(error).__name__)

    verified = None
    canonical_hashes = None
    def canonical():
        nonlocal canonical_hashes
        if canonical_hashes is None:
            blobs = {file: read(PUBLIC+file) for file in DATA_FILES if file != DAILY}
            require(all(blob==Path(file).read_bytes() for file,blob in {**blobs,DAILY:daily_bytes}.items()),
                    'Canonical public projection differs from checked-out main')
            long = json.loads(blobs[LONG])
            share_history(long, data)
            obs = json.loads(blobs[OBSERVATIONS])
            observation_projection(obs)
            require(obs.get('etf_analysis') == long, 'Observation history differs from published share history')
            monthly=json.loads(blobs[MONTHLY])
            monthly_projection(monthly)
            for projection,kind in ((long,'long'),(obs,'observations'),(monthly,'monthly')):
                bounds.check(projection,kind)
            canonical_hashes = {DAILY: sha(daily_bytes), **{file: sha(blob) for file, blob in blobs.items()}}
        return canonical_hashes

    immutable_cache = {}
    def immutable(commit,file,expected):
        key=(commit,file,expected)
        if key not in immutable_cache:
            payload=immutable_file(commit,file)
            require(sha(payload)==expected,'Immutable readback digest mismatch')
            immutable_cache[key]=payload
        return immutable_cache[key]

    latest_daily=sorted(daily_runs,key=lambda row:row.get('executed_at',''),reverse=True)
    latest_completed={}
    for row in latest_daily:
        run=first_attempt(row['run_id'])
        if run and completed_receipt(run,row):
            latest_completed=row
            break

    if target and core_count==34 and ledger_matches:
        for row in latest_daily:
            if (row.get('collection_status')!='complete' or row.get('share_date')!=share_date or share_date!=target
                    or row.get('same_date_fund_coverage')!=37 or row.get('verified_market_uploads')!={'sse':True,'szse':True}
                    or row.get('core_nav_coverage')!=34 or row.get('core_delta_coverage')!=34 or not first_read_proof(row)):
                continue
            expected=row['expected_public_hashes']
            try:
                current=canonical()
                if not all(current[file]==expected[file] for file in (LONG,MONTHLY)):
                    continue
                run=first_attempt(row['run_id'])
                if (run and completed_receipt(run,row) and run.get('conclusion')=='success' and
                        matches_daily_core(data,current[DAILY],row,immutable) and
                        (current[OBSERVATIONS]==expected[OBSERVATIONS] or
                         minute_covers(minute,row,data,current,first_attempt,now,immutable))):
                    verified=row
                    break
            except READ_ERRORS as error:
                warn('Canonical projection readback failed validation: '+type(error).__name__)
                break

    row = latest_completed
    outcomes = row.get('source_outcomes', [])
    core = {fund['code'] for fund in data['catalog'] if fund['core']}
    missing_nav = {item['code'] for item in data['daily'][-1]['rows']
                   if item['code'] in core and (share_date != target or item.get(AMOUNT) is None)}
    failed_sources = [item for item in outcomes if target_fault(item, target, missing_nav)]
    source_fault = row.get('collection_status') == 'failed' or bool(failed_sources)
    source_wait = (row.get('collection_status')=='waiting_disclosure' and
                   confirmed_disclosure_wait(outcomes,target,share_date,missing_nav))

    discovered = {}
    found_activity, activity_id, activity_failure = None, None, None
    due = last_check = None
    if target:
        due = datetime.fromisoformat(target).replace(hour=20, minute=10, tzinfo=SHANGHAI)
        share_checkpoint = (due + timedelta(days=1)).replace(hour=12, minute=55)
        next_trading = next((day for day in calendar if day > target), None)
        base_nav_checkpoint = (datetime.fromisoformat(next_trading).replace(hour=12, minute=55, tzinfo=SHANGHAI)
                               if next_trading else None)
        nav_checkpoint = base_nav_checkpoint
        last_good = run_start(first_attempt(verified['run_id'])) if verified else None
        if not verified and source_wait and not source_fault and ledger_matches and first_read_proof(row):
            recovered = first_attempt(row['run_id'])
            if recovered and recovered.get('conclusion') == 'success':
                if row.get('share_date') == share_date == target and row.get('same_date_fund_coverage') == 37:
                    last_good = run_start(recovered)
                    if base_nav_checkpoint and base_nav_checkpoint <= stamp(row['executed_at']) <= now:
                        nav_checkpoint = base_nav_checkpoint.replace(hour=20, minute=10)
                elif row.get('share_date') == share_date and share_date < target:
                    # An expired wait becomes stale; the already recovered failure stays resolved.
                    last_good = run_start(recovered)
        last_check = nav_checkpoint if share_date == target else share_checkpoint
        dated_receipts={str(row['run_id']):row for row in daily_runs}
        discovered={**listed,**{rid:run for rid,run in original_attempts.items() if run}}
        found_activity,activity_id,activity_failure=activity_for(discovered,first_attempt,target,due,now,last_good,note,calendar,share_date,dated_receipts)

    lower_bound = sum(day > share_date for day in sessions)
    # The closed-session target rolls forward before the prior NAV extension expires.
    if target and lower_bound == 1 and core_count < 34 and local >= due:
        last_check = due
    if not target or share_date > target or (latest_market and latest_market > target):
        status = 'UNVERIFIED'
    elif found_activity == 'failed' or (source_fault and found_activity != 'collecting'):
        status = 'RUN_FAILURE'
    elif found_activity == 'collecting':
        status = 'CATCHING_UP'
    elif share_date < target or core_count < 34:
        if lower_bound > 1 or (last_check is not None and local >= last_check):
            status = 'STALE'
        elif source_wait or (share_date < target and local < due):
            status = 'WAITING_DISCLOSURE'
        else:
            status = 'UNVERIFIED'
    elif verified and not warnings:
        status = 'PASS'
    else:
        status = 'UNVERIFIED'
    telemetry_runs={**listed,**{rid:run for rid,run in original_attempts.items() if run}}
    recent_successes=[run_start(run) for run in telemetry_runs.values()
                      if run.get('run_attempt')==1 and run.get('status')=='completed' and run.get('conclusion')=='success'
                      and named_window(run.get('display_title'), RUN_NAME) in DAILY_WINDOWS
                      and timedelta(0)<=now-run_start(run)<=timedelta(hours=30)]
    reasons = []
    if activity_failure and status == 'RUN_FAILURE':
        reasons.append(f'Original scheduled run {activity_id}: {activity_failure}')
    if source_fault and status == 'RUN_FAILURE':
        for item in failed_sources[:6]:
            component = ' '.join(str(item[key]) for key in ('kind','market','code') if item.get(key))
            reasons.append(f"Original scheduled run {row['run_id']}: {component or 'source'} ({item['state']})")
        if not failed_sources:
            reasons.append(f"Original scheduled run {row['run_id']} reported a dated collection failure.")
    if status == 'STALE':
        reasons.append('The target disclosure is missing past the recovery checkpoint or trails more than one official session.')
    if status == 'UNVERIFIED' and not warnings and not diagnostics:
        if due and due <= local and (last_check is None or local < last_check) and (share_date < target or core_count < 34):
            reasons.append('The collection window is open; current target publication, active collection, or upstream waiting is unconfirmed.')
        else:
            reasons.append('A complete matching readback for the target session could not be established.')
    if source_wait and status == 'WAITING_DISCLOSURE':
        reasons.append('Dated exchange responses confirm disclosure is still pending.')

    readback = stamp(verified['publication_verified_at']).astimezone(SHANGHAI) if verified else None
    if not due:
        window = 'UNKNOWN'
    elif readback:
        window = 'VERIFIED_BY_RECOVERY_CHECKPOINT' if last_check is None or readback <= last_check else 'VERIFIED_AFTER_RECOVERY_CHECKPOINT'
    elif local < due:
        window = 'BEFORE_COLLECTION_WINDOW'
    else:
        window = 'RECOVERY_CHECKPOINT_PASSED' if last_check is not None and local >= last_check else 'IN_COLLECTION_WINDOW'
    same_date = share_date == target
    shares = sum(item.get('shares') is not None for item in data['daily'][-1]['rows'])
    observed_run = completion
    if not completion_id:
        scheduled_runs = [candidate for candidate in telemetry_runs.values()
                          if candidate.get('run_attempt') == 1 and candidate.get('run_started_at') and
                          candidate.get('status') in ('in_progress','completed') and
                          named_window(candidate.get('display_title'), RUN_NAME) in DAILY_WINDOWS]
        # A window owner (with a dated receipt) outranks a later duplicate that skipped collection.
        receipted = {str(row['run_id']) for row in daily_runs}
        scheduled_runs = [run for run in scheduled_runs if str(run['id']) in receipted] or scheduled_runs
        if scheduled_runs:
            observed_run = first_attempt(max(scheduled_runs,key=run_start)['id'])
    observed_id = identifier(observed_run.get('id')) if observed_run else None
    observed_cron = named_window(observed_run.get('display_title'), RUN_NAME) if observed_run else None
    scheduled = started = collector_started = None
    delay_minutes = None
    if observed_cron in DAILY_WINDOWS:
        scheduled = scheduled_cutoff(observed_run['created_at'],observed_cron)
        if observed_run.get('run_started_at'):
            started = run_start(observed_run).astimezone(SHANGHAI)
            if scheduled <= started <= local:
                delay_minutes = int((started-scheduled).total_seconds()//60)
        evidence_row = next((item for item in daily_runs if item['run_id']==observed_id),None)
        if (started and evidence_row and evidence_row.get('executed_at') and
                evidence_row.get('scheduled_cutoff_shanghai') and completed_receipt(observed_run,evidence_row) and
                stamp(evidence_row['scheduled_cutoff_shanghai']) == scheduled):
            process_time = stamp(evidence_row['executed_at']).astimezone(SHANGHAI)
            if started <= process_time <= local:
                collector_started = process_time
    final_windows = ('55 4 * * 1-5', '55 4 * * 6')
    failed_run = discovered.get(str(activity_id), {})
    failed_run_is_final_window = (
        observed_cron in final_windows or
        named_window(failed_run.get('display_title'), RUN_NAME) in final_windows or
        (str(row.get('run_id')) == str(activity_id) and row.get('schedule') in final_windows))
    summary = {
        'failed_run_already_alerted': found_activity == 'failed',
        'failed_run_is_final_window': failed_run_is_final_window,
        'checked_utc': now.isoformat(), 'event': os.environ.get('GITHUB_EVENT_NAME', 'local_read_only_check'),
        'run_attempt': os.environ.get('GITHUB_RUN_ATTEMPT'), 'homepage': 'daily', 'funds': 37, 'core': 34,
        'latest_shares': share_date, 'latest_closed_index': latest_market, 'latest_sse_session': latest_sse,
        'target_share_date': target, 'target_shares_present': (shares if same_date else 0) if target else None,
        'target_core_nav_estimates': (core_count if same_date else 0) if target else None,
        'collection_window_open_shanghai': due.isoformat() if due else None,
        'recovery_checkpoint_shanghai': last_check.isoformat() if last_check else None,
        'canonical_readback_shanghai': readback.isoformat() if readback else None,
        'collection_window_status': window, 'completed_source_run_id': completion_id, 'reasons': reasons,
        'observed_schedule_run_id': observed_id, 'observed_schedule_cron': observed_cron,
        'observed_scheduled_cutoff_shanghai': scheduled.isoformat() if scheduled else None,
        'observed_first_attempt_start_shanghai': started.isoformat() if started else None,
        'observed_collector_start_shanghai': collector_started.isoformat() if collector_started else None,
        'observed_start_delay_minutes': delay_minutes,
        'independent_trading_date_lag': lower_bound if share_date in sessions else None,
        'observed_trading_date_lag': lower_bound if share_date in sessions else None,
        'observed_lag_lower_bound': lower_bound if target else None, 'core_nav_estimates': core_count,
        'health_status': status, 'verified_publication_run_id': verified['run_id'] if verified else None,
        'verified_canonical_hashes': {**canonical_hashes, LEDGER: ledger_digest} if verified else None, 'canonical_ledger_matches_main': ledger_matches,
        'collection_activity_run_id': activity_id,
        'recent_schedule_success_at': max(recent_successes).isoformat() if recent_successes else None,
        'source_snapshot_age_hours':source_age_hours,'activity_diagnostics':diagnostics,
        'warnings': warnings, 'turnover_date': (data.get('market_turnover') or {}).get('date'),
        'stale_error': status if status in ('STALE', 'RUN_FAILURE') else None,
        'render_check': 'separate', 'three_day_natural_acceptance': 'not inferred from this check',
    }
    summary['in_window_alert_deduped'] = exit_code(summary) == 4
    return summary


def automatic_heartbeat(status):
    event = os.environ.get('GITHUB_EVENT_NAME')
    if (os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('GITHUB_RUN_ATTEMPT') != '1' or
            (event != 'schedule' and (event != 'workflow_run' or not identifier(os.environ.get('HEALTH_SOURCE_RUN_ID'))))):
        return None
    signal = {'PASS':'verified', 'WAITING_DISCLOSURE':'waiting', 'CATCHING_UP':'waiting',
              'STALE':'fault', 'RUN_FAILURE':'fault'}.get(status, 'unknown')
    evidence = {'signal': signal, 'delivery': 'unavailable'}
    try:
        request = Request(HEARTBEAT+'&status='+signal,
                          headers={'User-Agent': 'Jiudianban public health', 'Cache-Control': 'no-cache'})
        with urlopen(request, timeout=4) as response:
            evidence['http_status'] = response.status
            if response.status == 200:
                evidence['delivery'] = 'delivered'
                paired = json.loads(response.read(65_536)).get('last_complete_reported_shares') or {}
                day, coverage = paired.get('source_date'), paired.get('coverage')
                if iso_day(day) and type(coverage) is int and 0 <= coverage <= 37:
                    evidence['paired_reported_shares'] = {'source_date': day, 'coverage': coverage}
    except HTTPError as error:
        evidence['http_status'] = error.code
    except READ_ERRORS:
        pass
    return evidence


def write_summary(out, summary):
    def show(key):
        value = summary.get(key)
        return 'Unknown' if value is None else str(value)

    print('### Daily ETF publication health', file=out)
    print(f"\n**{summary['health_status']}** · Target session **{show('target_share_date')}**", file=out)
    print(f"\n- Served share date: {show('latest_shares')}", file=out)
    print(f"- Target dated shares: {show('target_shares_present')}/37", file=out)
    print(f"- Target core NAV estimates: {show('target_core_nav_estimates')}/34", file=out)
    print(f"- Collection window (Shanghai): {show('collection_window_open_shanghai')} to "
          f"{show('recovery_checkpoint_shanghai')} · {show('collection_window_status')}", file=out)
    print(f"- Verified canonical readback (Shanghai): {show('canonical_readback_shanghai')}", file=out)
    print(f"- Planned window for observed run (Shanghai): {show('observed_scheduled_cutoff_shanghai')}", file=out)
    delay = show('observed_start_delay_minutes')
    print(f"- Actual first attempt (Shanghai): {show('observed_first_attempt_start_shanghai')} · "
          f"Start delay: {delay + ' min' if delay != 'Unknown' else delay}", file=out)
    if summary.get('observed_collector_start_shanghai'):
        print(f"- Dated collector process start (Shanghai): {show('observed_collector_start_shanghai')}", file=out)
    linked = set()
    for label, key in (('Triggered by completed collector', 'completed_source_run_id'),
                       ('Observed original scheduled run', 'observed_schedule_run_id'),
                       ('Verified publication run', 'verified_publication_run_id'),
                       ('Current collection activity run', 'collection_activity_run_id')):
        run_id = identifier(summary.get(key))
        if run_id and run_id not in linked:
            linked.add(run_id)
            print(f"- {label}: [{run_id}](https://github.com/ninghan-notbot/jiudianban-weather/actions/runs/{run_id})",
                  file=out)
    pulse = summary.get('worker_heartbeat')
    if pulse:
        print(f"- Automatic Worker heartbeat: {pulse['signal']} · {pulse['delivery']}", file=out)
        paired = pulse.get('paired_reported_shares')
        if paired:
            print(f"- Worker paired reported shares: {paired['source_date']} · {paired['coverage']}/37", file=out)
    for reason in (*summary.get('reasons', ()), *summary.get('warnings', ()), *summary.get('activity_diagnostics', ())):
        print('- '+reason, file=out)


if __name__ == '__main__':
    try:
        summary = check()
    except READ_ERRORS as error:
        summary = {'checked_utc': datetime.now(timezone.utc).isoformat(), 'health_status': 'UNVERIFIED',
                   'warnings': ['Public check could not establish the archive: '+type(error).__name__]}
    status = summary['health_status']
    pulse = automatic_heartbeat(status)
    if pulse:
        summary['worker_heartbeat'] = pulse
    print(json.dumps(summary, ensure_ascii=False))
    path = Path(os.environ.get('RUNNER_TEMP', '.'))/'public-health.json'
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with Path(os.environ['GITHUB_STEP_SUMMARY']).open('a') as out:
            write_summary(out, summary)
    code = exit_code(summary)
    if code == 4:
        print('::warning::RUN_FAILURE — already alerted by failed collector run; awaiting next scheduled recovery window')
    elif code == 1:
        print('::error::'+status)
    elif code == 3:
        print('::warning::UNVERIFIED — insufficient evidence to establish product health')
    sys.exit(code)
