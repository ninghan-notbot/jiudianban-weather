"""Bounded official-source transport; calculations remain in the owner's private Worker.
No quote originals or per-security trading information are published by this runner.
"""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import parse_qs,urlencode,urlsplit
from tempfile import TemporaryDirectory
import base64,hashlib,json,os,subprocess,sys,time
from observation_transport import sync_extras
from collection_windows import (
    DAILY, SATURDAY, SHANGHAI, closed_sessions, collection_mode, daily_target, exchange_sessions, light_window,
    automatic_run, market_gaps, merge_market_fields, scheduled_cutoff, target_fault,
)
from projection_checks import (
    AMOUNT, DAILY as DAILY_FILE, DATA_FILES, LEDGER, LONG, MONTHLY, OBSERVATIONS, daily_archive, finite,
    monthly_projection, observation_projection, project_market_sections, share_history,
)
from verify_publication import natural_progress, original_upload, scheduled_attempt
from public_projection_dates import Bounds
from public_receipts import (
    checked_ledger, confirmed_disclosure_wait, ledger_json, minute_proof_fields, receipt as checked_receipt,
    run_meta, source_outcome, worker_outcome,
)

worker='https://jiudianban-weather-test.jiudianban-market-weather.workers.dev'
secret=os.environ['DAILY_INGEST_SECRET']
if len(secret)<40:raise RuntimeError('The project sync secret is missing')
now=datetime.now(timezone.utc);local=now.astimezone(SHANGHAI)
catalog=json.loads(Path('etf-catalog.json').read_text())['funds'];funds={f['code'] for f in catalog}
assert len(funds)==37
index_market={'000001':'sse','000300':'sse','000905':'sse','000852':'sse','000510':'sse','399001':'szse','399006':'szse'}
blocked=set();outcomes=[]
szse_transport_failed=False
event=os.environ.get('GITHUB_EVENT_NAME');cron=os.environ.get('JDB_SCHEDULE','')
# run_trigger.py claims the daily window before collection and records who started this run.
claim_file=Path(os.environ.get('JDB_TRIGGER_FILE','run-trigger.json'))
claimed=json.loads(claim_file.read_bytes()) if claim_file.is_file() else {}
if (claimed.get('run_id'),claimed.get('event'))!=(os.environ.get('GITHUB_RUN_ID',''),event):claimed={}
if claimed.get('duplicate'):raise SystemExit('This daily window is owned by another run; collection must be skipped')
trigger='cloudflare' if event=='workflow_dispatch' and claimed.get('trigger')=='cloudflare' else 'schedule' if event=='schedule' else 'manual'
dispatch_proof=claimed.get('proof') if trigger=='cloudflare' else None
if trigger=='manual':cron=''
auto=trigger!='manual' and cron in DAILY
intraday=collection_mode(event,cron)=='minute'
options=sys.argv[1:]
if options not in ([], ['--market-first'], ['--target-phase'], ['--finish-phase']):
    raise SystemExit('Usage: refresh_official.py [--market-first|--target-phase|--finish-phase]')
market_first=options==['--market-first']
target_phase=options==['--target-phase']
finish_phase=options==['--finish-phase']
handoff=Path(os.environ.get('RUNNER_TEMP','.'))/'jiudianban-target-phase.json'
if market_first and (intraday or not auto):sys.exit(0)
market_receipt=Path('market-first-receipt.json')

def atomic_json(file,data):
    path=Path(file);tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8');tmp.replace(path)

def source_failure(kind,**details):
    outcomes.append({'kind':kind,**details})

def quote_url(market,code,lookback=100):
    if market=='sse':return 'https://yunhq.sse.com.cn:32042/v1/sh1/dayk/'+code+'?'+urlencode({'select':'date,open,high,low,close,volume,amount','begin':-lookback,'end':-1})
    return 'https://www.szse.cn/api/market/ssjjhq/getHistoryData?'+urlencode({'marketId':'1','code':code,'cycleType':'32'})

def request(url,dest,headers=None,body=None,timeout=None):
    global szse_transport_failed
    host=urlsplit(url).hostname

    def relay():
        with TemporaryDirectory() as private_dir:
            auth=Path(private_dir)/'relay.headers'
            auth.write_text('Authorization: Bearer '+secret+'\n')
            status=request(worker+'/api/private/szse-fetch?'+urlencode({'url':url}),dest,headers=auth,timeout=timeout)
            if status in (401,403,412,429):blocked.add(host)
            return status

    szse=host=='www.szse.cn' and not headers and not body
    if host in blocked:return 0
    if szse and szse_transport_failed:return relay()
    # A slow optional market or evening source cannot consume the ETF collection window.
    short=(not headers and (market_first or (auto and DAILY[cron][0]>=20)))
    args=['curl','--silent','--show-error','--location','--connect-timeout','5' if short else '12','--max-time',str(timeout or (12 if short else 40)),'--max-redirs','1','--output',str(dest),'--write-out','%{http_code}']
    args+=['--user-agent', 'Jiudianban-Collector/1.0' if host==urlsplit(worker).hostname
           else 'Mozilla/5.0 (compatible; Jiudianban-Collector/1.0)']
    if szse or host=='query.sse.com.cn':args+=['--tlsv1.2','--http1.1']
    if headers:
        args=[x for x in args if x!='--location']
        args+=['--header','@'+str(headers)]
    if body:args+=['--data-binary','@'+str(body)]
    if host.endswith('sse.com.cn'):args+=['--referer','https://www.sse.com.cn/']
    if host.endswith('szse.cn'):args+=['--referer','https://www.szse.cn/']
    r=subprocess.run(args+[url],capture_output=True,text=True)
    status=int(r.stdout[-3:]) if r.stdout[-3:].isdigit() else 0
    if szse and (status==0 or status>=500) and r.returncode not in (51,60,77):
        if r.returncode in (35,52,56):szse_transport_failed=True
        return relay()
    if status in (401,403,412,429) and urlsplit(url).path!='/api/private/szse-fetch':
        blocked.add(host)
        print('Source refused:',host,'HTTP',status,flush=True)
    if r.returncode:
        print('Transport unavailable:',host,'exit',r.returncode)
        return 0
    return status

def repair_sessions(eligible,target,baseline_day,auto,cron):
    if auto:
        return [target] if cron in SATURDAY else eligible[-3:]
    recent=eligible[-10:]
    return sorted(set(recent[-3:]) | {day for day in recent if baseline_day < day <= target})


def sync_turnover_day(day,temp,request,ingest):
    results=[]
    sh='https://query.sse.com.cn/commonQuery.do?'+urlencode({'sqlId':'COMMON_SSE_SJ_GPSJ_CJGK_MRGK_C','PRODUCT_CODE':'01,02,03,11,17','type':'inParams','SEARCH_DATE':day})
    file=temp/('sse-turnover-'+day+'.json');status=request(sh,file)
    if status==200:ingest(file,'sse_turnover',date=day)
    else:results.append({'market':'sse_turnover','date':day,'http':status,'state':'source_unavailable'})
    prefix='https://www.szse.cn/api/report/ShowReport';extra={'CATALOGID':'1803_sczm','TABKEY':'tab1','txtQueryDate':day}
    dated=temp/('szse-turnover-'+day+'.json');book=temp/('szse-turnover-'+day+'.xlsx')
    status=request(prefix+'/data?'+urlencode({'SHOWTYPE':'JSON',**extra}),dated)
    if status!=200:return results+[{'market':'szse_turnover','date':day,'http':status,'state':'date_source_unavailable'}]
    status=request(prefix+'?'+urlencode({'SHOWTYPE':'xlsx',**extra}),book)
    if status==200:
        packet=temp/('szse-turnover-'+day+'.packet.json');packet.write_text(json.dumps({'dated_json':dated.read_bytes().decode('utf-8'),'xlsx_base64':base64.b64encode(book.read_bytes()).decode('ascii')},separators=(',',':'),ensure_ascii=False),encoding='utf-8');ingest(packet,'szse_turnover',date=day)
    else:results.append({'market':'szse_turnover','date':day,'http':status,'state':'amount_source_unavailable'})
    return results


def should_handoff_sse(sse_share_status=None, nav_sse_failures=0, sse_blocked=False, allow_retry=False):
    return bool(allow_retry and (
        sse_blocked or nav_sse_failures >= 2 or
        (sse_share_status is not None and
         (sse_share_status in (0, 401, 403, 412, 429) or sse_share_status >= 500))))


allow_runner_retry = target_phase and os.environ.get('JDB_ALLOW_RUNNER_RETRY') == '1'
sse_retry_needed = False
sse_share_status = None
nav_sse_failures = 0

with TemporaryDirectory() as temp:
    temp=Path(temp);headers=temp/'auth.headers'
    def authorize(extra=''):
        headers.write_text('Authorization: Bearer '+secret+'\n'+extra);headers.chmod(0o600)
    def post_source(file,path,params,source_url=None):
        content=file.read_bytes();digest=hashlib.sha256(content).hexdigest()
        authorize('X-Source-SHA256: '+digest+'\n'+('X-Source-URL: '+source_url+'\n' if source_url else ''))
        dest=temp/'upload-reply.json'
        status=request(worker+path+'?'+urlencode(params),dest,headers,file)
        try:body=json.loads(dest.read_bytes()) if status else {}
        except (ValueError,OSError):body={}
        if status >= 400 and status != 409 and path == '/api/private/daily-ingest':
            diagnostic = {k:params[k] for k in ('market','code','date') if k in params}
            diagnostic['status'] = status
            for key in ('error','detail'):
                value = body.get(key) if isinstance(body,dict) else None
                if isinstance(value,str) and secret not in value and all(
                        c.isalnum() or c in '_ .,-()（），' for c in value):
                    diagnostic[key] = value[:100]
            print('Ingest rejected',json.dumps(diagnostic,ensure_ascii=False),flush=True)
        return worker_outcome(params,status,body,digest,datetime.now(timezone.utc))
    def ingest(file,market,*,target_date=None,**query):
        try:result=post_source(file,'/api/private/daily-ingest',{'market':market,**query})
        except (OSError,ValueError,TimeoutError) as error:
            result={'market':market,**query,'state':'private_ingest_unavailable','error_type':type(error).__name__}
        if target_date is not None:result['target_date']=target_date
        outcomes.append(result)
        return result
    def observation(file,kind,**query):
        source_url=query.pop('source_url',None)
        return post_source(file,'/api/private/observation-ingest',{'kind':kind,**query},source_url)
    def snapshot(path,name):
        authorize();file=temp/name;status=request(worker+path,file,headers)
        if status!=200:raise RuntimeError('Private snapshot unavailable HTTP '+str(status)+' '+name)
        return json.loads(file.read_text())
    # Read the actual published last generation before making a new one. A run
    # may certify only a generation that an ordinary canonical URL really serves.
    ledgerfile=Path('natural-run.v1.json');ledger=ledger_json(ledgerfile.read_bytes()) if ledgerfile.exists() else {'schema_version':'jiudianban.natural-run.v1','runs':[]}
    prior=ledger.get('runs',[])
    def run_info(run_id,attempt=None):
        if not str(run_id).isdigit() or not os.environ.get('GH_TOKEN'):return None
        gh_headers=temp/'github.headers'
        gh_headers.write_text('Authorization: Bearer '+os.environ['GH_TOKEN']+'\nAccept: application/vnd.github+json\n')
        gh_headers.chmod(0o600)
        url='https://api.github.com/repos/'+os.environ['GITHUB_REPOSITORY']+'/actions/runs/'+str(run_id)
        if attempt:url+='/attempts/'+str(attempt)
        dest=temp/'github-run.json'
        if request(url,dest,gh_headers,timeout=8)!=200:return None
        try:
            obj=json.loads(dest.read_bytes())
            return run_meta(obj,run_id,attempt)
        except (KeyError,TypeError,ValueError):return None
    attempt=int(os.environ.get('GITHUB_RUN_ATTEMPT','0'));run_id=os.environ.get('GITHUB_RUN_ID','')
    minute_collect=intraday and attempt==1
    baseline_files={file:Path(file).read_bytes() for file in DATA_FILES}
    baseline_hashes={file:hashlib.sha256(content).hexdigest() for file,content in baseline_files.items()}
    baseline=json.loads(baseline_files[DAILY_FILE])
    identity={'run_id':run_id,'attempt':attempt,'event':event,'cron':cron,
              'baseline_sha256':baseline_hashes}
    if finish_phase:
        handoff_bytes=handoff.read_bytes()
        expected_handoff=handoff.with_suffix('.sha256').read_text().strip()
        if hashlib.sha256(handoff_bytes).hexdigest()!=expected_handoff:
            raise RuntimeError('Target collection handoff digest changed')
        stage=json.loads(handoff_bytes)
        if stage['identity']!=identity:
            raise RuntimeError('Target collection handoff belongs to another run or archive')
        api_proof,calendar=stage['run_api'],stage['calendar']
        cutoff=datetime.fromisoformat(stage['cutoff'])
        local=datetime.fromisoformat(stage['started'])
        outcomes.extend(stage['outcomes'])
    else:
        api_proof=run_info(run_id,attempt) if attempt else run_info(run_id)
        cutoff=local
        if auto:
            if (not api_proof or api_proof['id']!=run_id or api_proof['run_attempt']!=attempt
                    or api_proof['event']!=event or api_proof['head_branch']!='main'
                    or not automatic_run(api_proof,trigger,dispatch_proof)):
                raise RuntimeError('Cannot establish this scheduled run and attempt')
            cutoff=scheduled_cutoff(api_proof['created_at'],cron)
        def fetch_calendar(url):
            file=temp/'official-sessions.json'
            status = request(url,file)
            if status != 200 and urlsplit(url).hostname not in blocked:
                time.sleep(1.5)
                status = request(url,file)
            if status != 200:
                month = parse_qs(urlsplit(url).query).get('month',[''])[0]
                if month:
                    status = request(worker+'/api/v1/trading-calendar?'+urlencode({'month':month}),file)
            if status != 200:
                raise RuntimeError('Official SZSE session calendar unavailable')
            return json.loads(file.read_bytes())
        calendar=exchange_sessions(fetch_calendar,cutoff,local)
    eligible,superseded,late_recovery=daily_target(
        calendar,cutoff,local,baseline['latest_data_date'],cron if auto else '',intraday)
    target=eligible[-1]
    if finish_phase and (target!=stage['target'] or superseded!=stage['superseded'] or
                         late_recovery!=stage['late_recovery']):
        raise RuntimeError('Target collection handoff and official session disagree')
    sweep=(cron=='55 4 * * 1-5' and not late_recovery) or not auto
    evening=auto and DAILY[cron][0]>=20
    gap_only=evening or late_recovery or (auto and cron in SATURDAY)
    first_auto=lambda:scheduled_attempt(api_proof,run_id,trigger=trigger,proof=dispatch_proof)
    def collect_index(code,market):
        file=temp/('index-'+code);lookback=300 if code=='000001' else 100
        status=request(quote_url(market,code,lookback+20 if code=='000001' else lookback),file)
        if status==200:ingest(file,market+'_prices',code=code,lookback=lookback)
        else:source_failure(market+'_prices',code=code,http=status,state='source_unavailable')
        return status==200
    if market_first and superseded:
        print('Market prepublication skipped for superseded target',target)
        sys.exit(0)
    if market_first:
        turnover_needed,missing=market_gaps(baseline,target,index_market)
        if sweep:turnover_needed,missing=True,set(index_market)
        if turnover_needed:
            try:outcomes.extend(sync_turnover_day(target,temp,request,ingest))
            except (RuntimeError,ValueError,OSError,KeyError) as error:
                source_failure('market_turnover',date=target,state='source_unavailable',error_type=type(error).__name__)
        for code in sorted(missing):
            collect_index(code,index_market[code])
        if turnover_needed or missing:
            incoming=snapshot('/api/private/daily-snapshot','market.json')
            if incoming.get('mode')!='public' or incoming.get('public_allowed') is not True or incoming.get('schema_version')!='jiudianban.daily.v1':
                raise ValueError('not a public market projection')
            project_market_sections(incoming)
            project_market_sections(baseline)
            merge_market_fields(baseline,incoming,index_market,target)
            daily_archive(baseline)
            Bounds(target,closed_sessions(calendar,local)[-1],local.date().isoformat(),datetime.now(timezone.utc)).check(baseline,'daily')
            atomic_json(DAILY_FILE,baseline)
        atomic_json(market_receipt,{'run_id':run_id,'attempt':attempt,'target':target,'source_outcomes':outcomes})
        sys.exit(0)
    market_checked=False
    if market_receipt.is_file():
        early=json.loads(market_receipt.read_bytes())
        market_checked=(early.get('run_id'),early.get('attempt'),early.get('target'))==(run_id,attempt,target)
        if market_checked:outcomes.extend(early['source_outcomes'])
    light=not intraday and auto and light_window(cron,target,baseline)
    mode=('minute' if intraday else 'superseded_window' if superseded else 'late_daytime_recovery' if late_recovery
          else 'complete_recheck' if light else 'full_daily')
    full=not intraday and not light and not superseded
    verify_current=evening and attempt==1 and first_auto()
    expected_core={f['code'] for f in catalog if f['core']}
    by_day={day['date']:day for day in baseline['daily']}
    if finish_phase and mode!=stage['mode']:
        raise RuntimeError('Target collection handoff mode changed')

    transient_retries = {}

    def disclosure_request(url,file):
        status = request(url,file)
        host = urlsplit(url).hostname
        retries = transient_retries.get(host, 0)
        if (status == 0 or status >= 500) and host not in blocked and retries < 3:
            transient_retries[host] = retries + 1
            time.sleep(1.5)
            return request(url,file)
        return status

    def collect_shares(day):
        global sse_share_status, sse_retry_needed
        coverage=by_day.get(day,{}).get('all_summary',{}).get('shares_coverage')
        if gap_only and coverage==37 and not (verify_current and day==target):
            return
        for market in ('sse','szse'):
            url=('https://query.sse.com.cn/commonQuery.do?'+urlencode({
                'isPagination':'true','pageHelp.pageSize':10000,'pageHelp.pageNo':1,'pageHelp.beginPage':1,
                'pageHelp.cacheSize':1,'pageHelp.endPage':1,'sqlId':'COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L',
                'STAT_DATE':day}) if market=='sse' else 'https://www.szse.cn/api/report/ShowReport?'+urlencode({
                'SHOWTYPE':'xlsx','CATALOGID':'scsj_fund_jjgm','TABKEY':'tab1','txtStart':day,'txtEnd':day,'jjlb':'ETF'}))
            file=temp/(market+'-'+day);status=disclosure_request(url,file)
            if market == 'sse' and allow_runner_retry:
                sse_share_status = status
                if should_handoff_sse(sse_share_status=sse_share_status,
                                      sse_blocked='query.sse.com.cn' in blocked, allow_retry=True):
                    sse_retry_needed = True
                    return
            if status==200:ingest(file,market,date=day)
            else:source_failure('etf_shares',market=market,date=day,http=status,state='source_unavailable')
            time.sleep(.5)

    def collect_nav(codes):
        global nav_sse_failures, sse_retry_needed
        # NAV uses statutory accounting disclosures. SSE PCF is latest-only and
        # the SZSE workbook is validated against its dated bounded query.
        nav_to=cutoff.date().isoformat();nav_from=(cutoff.date()-timedelta(days=14)).isoformat()
        for code in codes:
            sh=code.startswith('5');market='nav_sse' if sh else 'nav_szse'
            url=('https://query.sse.com.cn/commonQuery.do?'+urlencode({
                'isPagination':'false','FUNDID2':code,'sqlId':'COMMON_SSE_CP_JJLB_ETFJJGK_GGSGSHQD_JBXX_C'})
                if sh else 'https://www.szse.cn/api/report/ShowReport?'+urlencode({
                'SHOWTYPE':'xlsx','CATALOGID':'1833','txtDmorjc':code,'txtKsrq':nav_from,'txtZzrq':nav_to,'TABKEY':'tab1'}))
            file=temp/('nav-'+code);status=disclosure_request(url,file)
            if sh and (status in (0, 401, 403, 412, 429) or status >= 500):
                nav_sse_failures += 1
                if allow_runner_retry and should_handoff_sse(
                        nav_sse_failures=nav_sse_failures,
                        sse_blocked='query.sse.com.cn' in blocked, allow_retry=True):
                    sse_retry_needed = True
                    return
            if status==200:
                ingest(file,market,code=code,target_date=target,**{'from':nav_from,'to':nav_to})
            else:
                source_failure('nav',market=market,code=code,target_date=target,http=status,state='source_unavailable')
            time.sleep(.8 if sh else .5)

    if full and not finish_phase:
        nav_ready={row['code'] for row in by_day.get(target,{}).get('rows',[])
                   if row.get('nav_date')==target and finite(row.get('unit_nav')) and row['unit_nav']>0}
        nav_codes=[code for code in sorted(funds)
                   if not gap_only or code not in nav_ready or (verify_current and code in expected_core)]
        shares_due=not gap_only or by_day.get(target,{}).get('all_summary',{}).get('shares_coverage')!=37 or verify_current
        announce=target_phase and attempt==1 and first_auto() and (shares_due or bool(nav_codes))
        marker=f'{run_id}/{attempt}/{target}/{mode}/{local.isoformat()}'
        if announce:
            print('::notice title=Jiudianban ETF collection started::'+marker,flush=True)
        try:
            if shares_due:collect_shares(target)
            if not sse_retry_needed:collect_nav(nav_codes)
        finally:
            if announce:
                print('::notice title=Jiudianban ETF collection ended::'+marker,flush=True)
    if target_phase:
        retry = allow_runner_retry and sse_retry_needed
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
                print('retry_sse=' + ('true' if retry else 'false'), file=output)
        if retry:
            print('SSE source unreachable on primary runner; handing off to fresh runner job', flush=True)
            sys.exit(0)
        atomic_json(handoff,{'identity':identity,'run_api':api_proof,'calendar':calendar,
                             'cutoff':cutoff.isoformat(),'started':local.isoformat(),'outcomes':outcomes,
                             'target':target,'superseded':superseded,'late_recovery':late_recovery,'mode':mode})
        handoff.with_suffix('.sha256').write_text(hashlib.sha256(handoff.read_bytes()).hexdigest())
        sys.exit(0)

    turnover_needed,missing_indices=market_gaps(baseline,target,index_market)
    if superseded:source_failure('daily_collection',date=target,state='superseded_window_preserved')
    if light:source_failure('daily_collection',date=target,state='already_complete_recheck_at_1255')
    if late_recovery:source_failure('daily_collection',date=target,state='late_daytime_recovery')
    if full:
        # Target disclosures already ran. Historical repair and market-only work
        # must not be interpreted as the active target collection step.
        repair_days=repair_sessions(eligible,target,baseline['latest_data_date'],auto,cron)
        for day in repair_days:
            if day!=target and (sweep or by_day.get(day,{}).get('all_summary',{}).get('shares_coverage')!=37):
                collect_shares(day)
            if day==target and (market_checked or (not sweep and not turnover_needed)):continue
            try:outcomes.extend(sync_turnover_day(day,temp,request,ingest))
            except (RuntimeError,ValueError,UnicodeError,KeyError) as exc:
                source_failure('market_turnover',date=day,state='validation_or_transport_failure',error_type=type(exc).__name__)
    if full:
        price_codes=(funds if sweep else set()) | (set() if market_checked else missing_indices)
        if sweep and not market_checked:
            price_codes.add('000001')
        for code in sorted(price_codes):
            market=index_market.get(code) or ('szse' if code.startswith('15') else 'sse')
            collect_index(code,market)
            time.sleep(.5)
    elif minute_collect and not market_checked:
        if not collect_index('000001','sse'):
            collect_index('399001','szse')
    published=json.loads(baseline_files[OBSERVATIONS])
    old_long=json.loads(baseline_files[LONG])
    old_monthly=json.loads(baseline_files[MONTHLY])
    published_observations={**published,'month_end':{'last':old_monthly.get('last')}}
    try:
        if not light and not superseded and (minute_collect or (not intraday and sweep)):
            outcomes.extend(sync_extras(target,local.date().isoformat(),sorted(funds),temp,request,observation,
                                       published_observations,intraday_only=intraday))
    except (RuntimeError,ValueError,UnicodeError,KeyError) as exc:
        source_failure('auxiliary',state='validation_or_transport_failure',error_type=type(exc).__name__)
    data,long,observations,monthly=baseline,old_long,published,old_monthly
    validation_failed=False
    def check_dates(projection,kind):
        checked_now=datetime.now(timezone.utc)
        checked_local=checked_now.astimezone(SHANGHAI)
        bounds=Bounds(target,closed_sessions(calendar,checked_local)[-1],
                      max(day for day in calendar if day<=checked_local.date().isoformat()),checked_now)
        bounds.check(projection,kind)

    projection_errors = (RuntimeError,OSError,ValueError,KeyError,TypeError,IndexError,
                         AttributeError,ArithmeticError,AssertionError)

    def rejected(component,error):
        source_failure(component,date=target,state='preserved_last_good',error_type=type(error).__name__)
        print('Projection replacement rejected:',component,type(error).__name__,flush=True)

    def checked_observations(candidate):
        candidate = {**candidate,'etf_analysis':long}
        observation_projection(candidate,published)
        check_dates(candidate,'observations')
        return candidate

    core_validation_failed = False
    if full:
        component = 'daily_snapshot'
        try:
            data=snapshot('/api/private/daily-snapshot','daily.json')
            if not baseline['latest_data_date']<=data['latest_data_date']<=target:
                raise ValueError('Snapshot share date is outside the authorized window')
            project_market_sections(data)
            latest_market={'market_brief':baseline.get('market_brief'),'market_turnover':baseline.get('market_turnover')}
            project_market_sections(latest_market)
            merge_market_fields(latest_market,data,index_market,target)
            # Assign both keys even when there is no accepted section.
            data.update(latest_market)
            daily_archive(data,catalog,baseline,eligible)
            check_dates(data,'daily')
            component='share_history'
            long=snapshot('/api/private/daily-snapshot?section=share_history','share-history.json')
            share_history(long,data,old_long)
            check_dates(long,'long')
        except projection_errors as error:
            rejected(component,error)
            core_validation_failed = True

    if (full and not core_validation_failed) or minute_collect:
        try:
            observations = checked_observations(snapshot('/api/private/observation-snapshot','observations.json'))
        except projection_errors as error:
            rejected('observations',error)
            if minute_collect:
                validation_failed = True
            else:
                try:
                    observations = checked_observations(published)
                except projection_errors as fallback_error:
                    rejected('publication_validation',fallback_error)
                    core_validation_failed = True

    if full and sweep and not core_validation_failed:
        try:
            candidate = snapshot('/api/private/observation-snapshot?section=month_end','month-end.json')
            monthly_projection(candidate,old_monthly)
            check_dates(candidate,'monthly')
            monthly = candidate
        except projection_errors as error:
            rejected('month_end',error)

    if core_validation_failed:
        data,long,observations,monthly = baseline,old_long,published,old_monthly
        validation_failed = True

    def archive_facts(projection):
        observed_day=projection['latest_data_date']
        latest=projection['daily'][-1]
        core_rows=[row for row in latest['rows'] if row['code'] in expected_core]
        shares_count=latest['all_summary']['shares_coverage']
        return observed_day,shares_count,core_rows,latest['core_summary']['delta_coverage'],latest['core_summary']['nav_estimate_coverage']

    observed_day,shares_count,core_rows,delta_count,nav_count=archive_facts(data)
    missing_nav={row['code'] for row in core_rows if observed_day!=target or row.get(AMOUNT) is None}
    fault=validation_failed or any(target_fault(item,target,expected_core) for item in outcomes)
    waiting=confirmed_disclosure_wait(outcomes,target,observed_day,missing_nav)
    complete=observed_day==target and nav_count==34 and delta_count==34
    if not full:
        collection_status='failed' if validation_failed else 'skipped'
    elif fault or (not complete and not waiting):
        collection_status='failed'
    else:
        collection_status='complete' if complete else 'waiting_disclosure'
    if full and collection_status=='waiting_disclosure' and not data.get('nav_state'):
        # Only a confirmed upstream disclosure wait may be shown as "净值待披露".
        data['nav_state']='pending_disclosure'
    minute_changed=minute_collect and not validation_failed and observations!=published
    if collection_status=='failed':
        # No projection has been staged yet. The diagnostic receipt publishes
        # only the prior generation's hashes, even when a new snapshot was valid.
        observed_day,shares_count,core_rows,delta_count,nav_count=archive_facts(baseline)
        print('Dated collection failed; preserving the exact bound baseline projections',flush=True)
    elif full or minute_changed:
        if full:
            atomic_json(DAILY_FILE,data)
            atomic_json(LONG,long)
            if sweep and monthly is not old_monthly:atomic_json(MONTHLY,monthly)
        atomic_json(OBSERVATIONS,observations)
    outcomes=[source_outcome(outcome) for outcome in outcomes]
    source_proofs={market:any(row.get('market')==market and row.get('date')==observed_day
                              and row.get('verified_date')==observed_day and row.get('coverage')==count
                              and original_upload(row,('stored','already_stored')) for row in outcomes)
                   for market,count in [('sse',21),('szse',16)]}
    nav_rows={row['code']:row for row in core_rows if row.get('nav_date')==observed_day}
    nav_proofs={row['code'] for row in outcomes if row.get('market') in ('nav_sse','nav_szse')
                and original_upload(row,('stored_nav','already_stored_nav'))
                and observed_day in (row.get('verified_from'),row.get('verified_to'))
                and nav_rows.get(row['code'],{}).get('nav_source_sha256')==row['sha256']}
    natural=bool(full and collection_status=='complete' and auto and attempt==1
                 and first_auto() and not late_recovery and all(source_proofs.values())
                 and len(expected_core)==34 and expected_core.issubset(nav_proofs))
    hashes={file:hashlib.sha256(Path(file).read_bytes()).hexdigest() for file in DATA_FILES}
    receipt={'proof_version':2,'run_id':run_id,'run_attempt':attempt,'event':event,'schedule':cron,'run_api':api_proof,
             'trigger':trigger,'dispatch_proof':dispatch_proof,
             'natural_eod_candidate':natural,'executed_at':local.astimezone(timezone.utc).isoformat(),
             'execution_date_shanghai':local.date().isoformat(),'source_calendar_latest':closed_sessions(calendar,local)[-1],
             'latest_completed_market_date':target,'scheduled_cutoff_shanghai':cutoff.isoformat(),
             'collection_mode':mode,'collection_status':collection_status,'share_date':observed_day,
             'same_date_fund_coverage':shares_count,'core_delta_coverage':delta_count,
             'core_nav_coverage':nav_count,'verified_market_uploads':source_proofs,'same_day_core_nav_uploads':len(nav_proofs),
             'public_daily_sha256':hashes[DAILY_FILE],'expected_public_hashes':hashes,
             'publication_verified_at':None,'source_outcomes':outcomes}
    if collection_status=='failed':
        if hashes!=baseline_hashes:
            raise RuntimeError('A failed run cannot publish changed projection bytes')
        receipt['preserved_baseline_hashes']=baseline_hashes
    if minute_changed:
        receipt['prior_observations_sha256']=baseline_hashes[OBSERVATIONS]
    checked_receipt(receipt)
    if minute_changed:
        ledger['minute_publication']=minute_proof_fields(receipt)
        checked_ledger(ledger)
        atomic_json(LEDGER,ledger)
    if not intraday:
        prior=[row for row in prior if (row.get('run_id'),row.get('run_attempt'))!=(run_id,attempt)]
        prior.append(receipt)
        ledger['runs']=prior[-64:]
        ledger['acceptance']=natural_progress(ledger['runs'],calendar,run_info)
        checked_ledger(ledger)
        atomic_json(LEDGER,ledger)
    Path('run-receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
    print('Validated',observed_day,'37 same-date shares; NAV coverage',nav_count,
          'collection',collection_status,'natural acceptance',ledger['acceptance']['state'])
