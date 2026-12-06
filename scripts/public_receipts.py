"""Approved public receipt contract. Source response payloads are never forwarded."""
from datetime import date, datetime
import json
import re

from collection_windows import SHANGHAI

from collection_windows import DAILY, MINUTE


REPO = 'ninghan-notbot/jiudianban-weather'
PUBLIC = 'https://ninghan-notbot.github.io/jiudianban-weather/'
FILES = ('daily-data.v1.json', 'observations-data.v1.json', 'share-history.v1.json', 'month-end.v1.json')
LEDGER = 'natural-run.v1.json'
BASIS = (
    'Dated first-attempt exchange and NAV receipts, successful completed-run API and canonical files; three ascending market/execution pairs.',
    'First scheduled attempts, verified exchange and NAV receipts, immutable five-file readbacks, three consecutive market dates and strictly increasing Shanghai execution dates.',
)
EVENTS = ('schedule', 'workflow_dispatch')
TRIGGERS = ('schedule', 'cloudflare', 'manual')
MODES = ('full_daily', 'late_daytime_recovery', 'complete_recheck', 'superseded_window', 'minute')
STATES = frozenset('''
    stored already_stored stored_nav already_stored_nav verified_price_rows
    no_dated_rows no_disclosed_nav_rows no_confirmed_close no_source_dated_rows
    preserved_newer_revision preserved_newer_nav_revision preserved_prior_observation preserved_newer_source_edition
    report_period_does_not_match source_unavailable date_source_unavailable amount_source_unavailable
    private_validation_failed private_transport_unavailable private_ingest_unavailable disclosure_validation_failed
    workbook_unavailable invalid_source_format unexpected_source_format index_unavailable
    no_official_dated_report no_official_month_title no_new_completed_month already_current
    source_format_or_transport_unavailable validation_or_transport_failure ingest_receipt_not_classified
    superseded_window_preserved already_complete_recheck_at_1255 late_daytime_recovery preserved_last_good
    calendar_unavailable incomplete_preserve_last_good
'''.split())
WORKER_STATES = {
    'sse': {'stored','already_stored','no_dated_rows','preserved_newer_revision'},
    'szse': {'stored','already_stored','no_dated_rows','preserved_newer_revision'},
    **{name: {'stored_nav','already_stored_nav','no_disclosed_nav_rows','preserved_newer_nav_revision'}
       for name in ('nav_sse','nav_szse')},
    **{name: {'verified_price_rows','no_confirmed_close'} for name in ('sse_prices','szse_prices')},
    **{name: {'stored','already_stored','no_dated_rows','preserved_newer_revision'}
       for name in ('sse_turnover','szse_turnover')},
    **{name: {'stored','already_stored','no_source_dated_rows','preserved_prior_observation'}
       for name in ('minute','margin','futures','sse_margin','szse_margin')},
    'margin_months': {'stored','already_stored','report_period_does_not_match','preserved_newer_source_edition'},
}
KINDS = {'etf_shares','nav','market_turnover','daily_collection','auxiliary','daily_snapshot','share_history',
         'observations','month_end','publication_validation','minute','margin','futures','sse_margin','szse_margin',
         'margin_months','reports','exchange_margin','calendar_sse','calendar_szse','szse','sse'}
ERRORS = {'OSError','TimeoutError','ValueError','KeyError','TypeError','IndexError','AttributeError',
          'ArithmeticError','AssertionError','RuntimeError','HTTPError','URLError','JSONDecodeError','UnicodeDecodeError',
          'FileNotFoundError','InvalidOperation','OverflowError'}
STATUSES = {'requested','waiting','queued','pending','in_progress','completed'}
CONCLUSIONS = {'success','failure','timed_out','cancelled','neutral','skipped','stale','action_required','startup_failure'}


def match(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def identifier(value):
    return str(value) if type(value) is int and 0 < value < 10**18 else value if match(value,r'[1-9][0-9]{0,17}') else None


def day(value):
    try:
        return match(value,r'\d{4}-\d\d-\d\d') and date.fromisoformat(value).isoformat()==value
    except ValueError:
        return False


def clock(value):
    try:
        return (match(value,r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)')
                and datetime.fromisoformat(value).utcoffset() is not None)
    except ValueError:
        return False


def hash_text(value, length=64):
    return match(value,r'[0-9a-f]{'+str(length)+'}')


def small(value, maximum):
    return type(value) is int and 0 <= value <= maximum


def named(value, allowed):
    return isinstance(value,str) and value in allowed


def run_meta(raw, run_id, attempt=None):
    if not isinstance(raw,dict):
        return None
    rid, observed_attempt = identifier(raw.get('id')), raw.get('run_attempt')
    if not (rid and rid==str(run_id) and small(observed_attempt,1000) and observed_attempt>=1
            and (attempt is None or attempt==observed_attempt) and named(raw.get('event'),EVENTS)
            and raw.get('head_branch')=='main' and clock(raw.get('created_at'))
            and named(raw.get('status'),STATUSES)
            and (raw.get('conclusion') is None or named(raw.get('conclusion'),CONCLUSIONS))):
        return None
    return {'id':rid,'run_attempt':observed_attempt,'head_branch':'main',
            'event':raw['event'],'status':raw['status'],'conclusion':raw.get('conclusion'),
            'created_at':raw['created_at'],'html_url':f'https://github.com/{REPO}/actions/runs/{rid}'}


OUTCOME = {
    **{key:day for key in ('date','from','to','target_date','verified_date')},
    **{key:lambda v:v is None or day(v) for key in ('verified_from','verified_to')},
    **{key:lambda v:match(v,r'\d{4}-(?:0[1-9]|1[0-2])') for key in ('reported_period','period')},
    **{key:hash_text for key in ('sha256','source_sha256')},
    **{key:lambda v:small(v,599) for key in ('http','status')},
    'state':lambda v:named(v,STATES),'kind':lambda v:named(v,KINDS),
    'market':lambda v:named(v,set(WORKER_STATES)-KINDS|{'sse','szse'}),
    'code':lambda v:match(v,r'[0-9]{6}|IF|IH|IC|IM|TS|TF|T|TL'),
    'verified_code':lambda v:match(v,r'[0-9]{6}'),
    'verified_market':lambda v:named(v,('sse','szse')),
    'lookback':lambda v:small(v,366),'coverage':lambda v:small(v,100000),
    'changes':lambda v:v is None or small(v,100000),'complete':lambda v:type(v) is bool,
    'observed_at':clock,'error_type':lambda v:named(v,ERRORS),
}


def source_outcome(value):
    """Project both ordinary transport diagnostics and Worker replies."""
    result={key:member for key,member in value.items() if key in OUTCOME and OUTCOME[key](member)}
    if 'state' not in result:
        result['state']='ingest_receipt_not_classified'
    if value.get('error_type') and 'error_type' not in result:
        result['error_type']='RuntimeError'
    return result


def worker_outcome(params,status,body,digest,now):
    if not isinstance(body,dict):
        body={}
    state=body.get('state')
    source=params.get('market') or params.get('kind')
    accepted=named(state,WORKER_STATES.get(source,()))
    if status>=400 and not (status==409 and accepted and state in ('preserved_newer_revision','preserved_newer_nav_revision')):
        accepted=False
    state=state if accepted else ('private_validation_failed' if status else 'private_transport_unavailable')
    facts={**params,'http':status,'state':state,'sha256':digest}
    identity_ok=body.get('code')==params.get('code')
    digest_ok=body.get('source_sha256')==digest
    if accepted and source in ('nav_sse','nav_szse'):
        if state in ('stored_nav','already_stored_nav'):
            start,end=body.get('from'),body.get('to')
            accepted=(status==200 and identity_ok and digest_ok and day(start) and day(end)
                      and params['from']<=start<=end<=params['to']
                      and small(body.get('coverage'),366) and body['coverage']>0
                      and body['coverage']<=(date.fromisoformat(end)-date.fromisoformat(start)).days+1)
        elif state=='no_disclosed_nav_rows':
            # The authenticated Worker validates the submitted digest before
            # returning its explicit empty-row 202, which only echoes the code.
            accepted=status==202 and identity_ok and ('source_sha256' not in body or digest_ok)
        else:
            accepted=status==409 and identity_ok
        if accepted:
            facts['verified_code']=params['code']
    if accepted and source in ('sse','szse'):
        if state in ('stored','already_stored'):
            accepted=(status==200 and digest_ok and body.get('verified_date')==params['date']
                      and type(body.get('coverage')) is int and body['coverage']==(21 if source=='sse' else 16))
        elif state=='no_dated_rows':
            # The 202 is available only after request-digest validation and
            # echoes the exact exchange and candidate date.
            accepted=(status==202 and body.get('market')==source and body.get('candidate_date')==params['date']
                      and ('source_sha256' not in body or digest_ok))
            if accepted:
                facts.update(verified_market=source,verified_date=params['date'])
        else:
            accepted=status==409 and body.get('market')==source and body.get('day')==params['date']
    if not accepted:
        facts['state']='private_validation_failed' if status else 'private_transport_unavailable'
    if accepted:
        for key in ('source_sha256','verified_date','coverage','complete','observed_at','reported_period','changes'):
            if key in body and OUTCOME[key](body[key]):
                facts[key]=body[key]
        if facts.get('reported_period','')>now.astimezone(SHANGHAI).date().isoformat()[:7]:
            del facts['reported_period']
        if 'observed_at' in facts and datetime.fromisoformat(facts['observed_at']) > now:
            del facts['observed_at']
        if source in ('nav_sse','nav_szse'):
            for key, out in (('from','verified_from'),('to','verified_to')):
                value=body.get(key)
                facts[out]=value if day(value) and params['from']<=value<=params['to'] else None
    return source_outcome(facts)


def confirmed_disclosure_wait(outcomes, target, share_date, missing_nav):
    if share_date!=target:
        return any(item.get('state')=='no_dated_rows' and item.get('http')==202 and
                   item.get('market') in ('sse','szse') and item['market']==item.get('verified_market') and
                   item.get('date')==item.get('verified_date')==target and hash_text(item.get('sha256'))
                   for item in outcomes)
    waiting=set()
    for item in outcomes:
        market,code=item.get('market'),item.get('code')
        if (market not in ('nav_sse','nav_szse') or code not in missing_nav or item.get('verified_code')!=code
                or item.get('target_date')!=target or not hash_text(item.get('sha256'))
                or not (day(item.get('from')) and day(item.get('to')) and item['from']<=target<=item['to'])):
            continue
        if item.get('state')=='no_disclosed_nav_rows' and item.get('http')==202:
            waiting.add(code)
        if (item.get('http')==200 and item.get('state') in ('stored_nav','already_stored_nav')
                and item.get('sha256')==item.get('source_sha256') and day(item.get('verified_from'))
                and day(item.get('verified_to')) and item['from']<=item['verified_from']<=item['verified_to']<target
                and small(item.get('coverage'),366) and item['coverage']>0
                and item['coverage']<=(date.fromisoformat(item['verified_to'])-date.fromisoformat(item['verified_from'])).days+1):
            waiting.add(code)
    return bool(missing_nav) and missing_nav<=waiting


MINUTE_KEYS = {'run_id','run_attempt','event','schedule','run_api','executed_at','latest_completed_market_date',
               'share_date','expected_public_hashes','prior_observations_sha256','publication_verified_at'}
MINUTE_STAMP = {'actual_public_hashes','publication_scope','publication_commit'}


def minute_proof_fields(value):
    return {key:member for key,member in value.items() if key in MINUTE_KEYS}


def minute_record(value):
    if (not isinstance(value,dict) or not MINUTE_KEYS <= value.keys() or not value.keys() <= MINUTE_KEYS|MINUTE_STAMP):
        return False
    try:
        receipt(value)
    except ValueError:
        return False
    expected=value['expected_public_hashes']
    if (value['event']!='schedule' or value['schedule'] not in MINUTE or value['run_api'] is None or
            set(expected)!=set(FILES) or expected['observations-data.v1.json']==value['prior_observations_sha256']):
        return False
    return (all(key in value for key in MINUTE_STAMP) == (value['publication_verified_at'] is not None)
            and (value['publication_verified_at'] is not None or not MINUTE_STAMP & value.keys()))


def record(value,fields):
    return isinstance(value,dict) and all(key in fields and fields[key](member) for key,member in value.items())


def digest_set(value, allowed):
    # Older manifests may have four digests only; acceptance separately requires all five.
    return record(value,{key:hash_text for key in allowed})


RUN_ROW = {
    **{key:day for key in ('execution_date_shanghai','source_calendar_latest','latest_completed_market_date','share_date')},
    **{key:clock for key in ('executed_at','scheduled_cutoff_shanghai')},
    'publication_verified_at':lambda v:v is None or clock(v),
    'proof_version':lambda v:type(v) is int and v==2,'run_id':lambda v:identifier(v) is not None,
    'run_attempt':lambda v:small(v,1000) and v>=1,'event':lambda v:named(v,EVENTS),
    'schedule':lambda v:named(v,('',*DAILY,*MINUTE)),'collection_mode':lambda v:named(v,MODES),
    'collection_status':lambda v:named(v,('complete','waiting_disclosure','failed','skipped')),
    'natural_eod_candidate':lambda v:type(v) is bool,
    'trigger':lambda v:named(v,TRIGGERS),
    'dispatch_proof':lambda v:v is None or (isinstance(v,dict) and v.keys()=={
        'window','nonce','planned_shanghai','dispatched_at','run_id'} and record(v,{
        'window':lambda x:named(x,tuple(DAILY)),'nonce':lambda x:match(x,r'[0-9a-f]{32}'),
        'planned_shanghai':clock,'dispatched_at':clock,'run_id':lambda x:identifier(x) is not None})),
    **{key:lambda v:small(v,37) for key in ('same_date_fund_coverage','core_nav_coverage','core_delta_coverage','same_day_core_nav_uploads')},
    'verified_market_uploads':lambda v:record(v,{'sse':lambda b:type(b) is bool,'szse':lambda b:type(b) is bool}),
    'public_daily_sha256':hash_text,'actual_public_sha256':hash_text,'prior_observations_sha256':hash_text,
    'expected_public_hashes':lambda v:digest_set(v,FILES),
    'actual_public_hashes':lambda v:digest_set(v,(*FILES,LEDGER)),
    'preserved_baseline_hashes':lambda v:digest_set(v,FILES),
    'publication_scope':lambda v:v=='before_ledger_writeback',
    'publication_commit':lambda v:hash_text(v,40),
    'source_outcomes':lambda v:type(v) is list and len(v)<=500 and all(record(out,OUTCOME) and 'state' in out for out in v),
    'final_publication':lambda v:record(v,{
        'commit':lambda x:hash_text(x,40),'verified_at':clock,'url':lambda x:x==PUBLIC,
        'expected_public_hashes':lambda x:digest_set(x,(*FILES,LEDGER)),
        'actual_public_hashes':lambda x:digest_set(x,(*FILES,LEDGER)),
    }),
}
ACCEPTANCE = {
    'state':lambda v:named(v,('OBSERVING','PASS')),
    'required_consecutive_market_dates':lambda v:type(v) is int and v==3,
    'basis':lambda v:named(v,BASIS),
    'verified_market_dates':lambda v:type(v) is list and len(v)<=64 and all(day(d) for d in v),
    'distinct_execution_dates':lambda v:type(v) is list and len(v)<=64 and all(day(d) for d in v),
    'matched_natural_runs':lambda v:type(v) is list and len(v)<=3 and all(
        record(x,{'share_date':day,'execution_date_shanghai':day,'run_id':lambda rid:identifier(rid) is not None}) for x in v),
}


def receipt(row):
    if not isinstance(row,dict):
        raise ValueError('Invalid public receipt shape')
    fields={**RUN_ROW}
    for key in ('run_api','completed_run_api'):
        fields[key]=lambda v:v is None or (isinstance(v,dict) and run_meta(v,row.get('run_id'),row.get('run_attempt'))==v)
    if not record(row,fields) or not {'run_id','run_attempt'} <= row.keys():
        raise ValueError('Invalid public receipt shape')


def checked_ledger(data):
    if (type(data) is not dict or not data.keys() <= {'schema_version','runs','acceptance','minute_publication'}
            or data.get('schema_version')!='jiudianban.natural-run.v1' or type(data.get('runs')) is not list
            or len(data['runs'])>64 or ('minute_publication' in data and not minute_record(data['minute_publication']))
            or ('acceptance' in data and not record(data['acceptance'],ACCEPTANCE))):
        raise ValueError('Invalid public run ledger')
    identities=set()
    for row in data['runs']:
        receipt(row)
        identity=(identifier(row['run_id']),row['run_attempt'])
        if identity in identities:
            raise ValueError('Duplicate public run identity')
        identities.add(identity)
    return data


def public_json(content):
    """Reject ambiguous duplicate keys before validating public receipt bytes."""
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:
                raise ValueError('Duplicate field in public receipt JSON')
            result[key]=value
        return result
    return json.loads(content, object_pairs_hook=unique)


def ledger_json(content):
    return checked_ledger(public_json(content))
