"""Bounded official-source transport; calculations remain in the owner's private Worker.
No quote originals or per-security trading information are published by this runner.
"""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import urlencode,urlsplit
from tempfile import TemporaryDirectory
import base64,hashlib,json,math,os,subprocess,sys,time
from observation_transport import sync_extras
from collection_windows import DAILY, SATURDAY, collection_mode, closed_sessions, light_window, scheduled_cutoff, market_gaps, merge_market_fields
worker='https://jiudianban-weather-test.jiudianban-market-weather.workers.dev'
public='https://ninghan-notbot.github.io/jiudianban-weather/'
secret=os.environ['DAILY_INGEST_SECRET']
if len(secret)<40:raise RuntimeError('The project sync secret is missing')
now=datetime.now(timezone.utc);local=now.astimezone(timezone(timedelta(hours=8)))
catalog=json.loads(Path('etf-catalog.json').read_text())['funds'];funds={f['code'] for f in catalog}
assert len(funds)==37
index_market={'000001':'sse','000300':'sse','000905':'sse','000852':'sse','000510':'sse','399001':'szse','399006':'szse'}
blocked=set();outcomes=[]
event=os.environ.get('GITHUB_EVENT_NAME');cron=os.environ.get('JDB_SCHEDULE','')
intraday=collection_mode(event,cron)=='minute'
market_first=sys.argv[1:]==['--market-first']
if market_first and (intraday or event!='schedule'):sys.exit(0)
market_receipt=Path('market-first-receipt.json')

def atomic_json(file,data):
    path=Path(file);tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8');tmp.replace(path)

def no_quotes(data):
    forbidden={'close','ma60','bias_pct','estimated_net_yuan','pct_change'}
    if isinstance(data,dict):
        if forbidden.intersection(data):raise RuntimeError('Trading-information field reached the public daily projection')
        for value in data.values():no_quotes(value)
    elif isinstance(data,list):
        for value in data:no_quotes(value)

def source_failure(kind,**details):
    outcomes.append({'kind':kind,**details})

def quote_url(market,code,lookback=100):
    if market=='sse':return 'https://yunhq.sse.com.cn:32042/v1/sh1/dayk/'+code+'?'+urlencode({'select':'date,open,high,low,close,volume,amount','begin':-lookback,'end':-1})
    return 'https://www.szse.cn/api/market/ssjjhq/getHistoryData?'+urlencode({'marketId':'1','code':code,'cycleType':'32'})

def request(url,dest,headers=None,body=None):
    host=urlsplit(url).hostname
    if host in blocked:return 0
    # A slow optional market or evening source cannot consume the ETF collection window.
    short=(not headers and (market_first or (event=='schedule' and cron in DAILY and DAILY[cron][0]>=20)))
    args=['curl','--silent','--show-error','--location','--connect-timeout','5' if short else '12','--max-time','12' if short else '40','--max-redirs','1','--output',str(dest),'--write-out','%{http_code}']
    if headers:
        args=[x for x in args if x!='--location']
        args+=['--header','@'+str(headers)]
    if body:args+=['--data-binary','@'+str(body)]
    if host.endswith('sse.com.cn'):args+=['--referer','https://www.sse.com.cn/']
    if host.endswith('szse.cn'):args+=['--referer','https://www.szse.cn/']
    r=subprocess.run(args+[url],capture_output=True,text=True)
    status=int(r.stdout[-3:]) if r.stdout[-3:].isdigit() else 0
    if status in (401,403,429):blocked.add(host)
    if r.returncode:
        print('Transport unavailable:',host,'exit',r.returncode)
        return 0
    return status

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
        if not isinstance(body,dict):body={}
        state=body.get('state') or ('private_validation_failed' if status else 'private_transport_unavailable')
        fact={**params,'http':status,'state':state,'sha256':digest}
        for key in ('source_sha256','verified_date','coverage','complete','observed_at','reported_period','changes'):
            if key in body:fact[key]=body[key]
        if 'market' in params and str(params['market']).startswith('nav_'):
            fact['verified_from']=body.get('from');fact['verified_to']=body.get('to')
        return fact
    def ingest(file,market,**query):
        try:result=post_source(file,'/api/private/daily-ingest',{'market':market,**query})
        except (OSError,ValueError,TimeoutError) as error:
            result={'market':market,**query,'state':'private_ingest_unavailable','error_type':type(error).__name__}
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
    ledgerfile=Path('natural-run.v1.json');ledger=json.loads(ledgerfile.read_text()) if ledgerfile.exists() else {'schema_version':'jiudianban.natural-run.v1','runs':[]}
    prior=ledger.get('runs',[])
    files=('daily-data.v1.json','observations-data.v1.json','share-history.v1.json','month-end.v1.json')
    def run_info(run_id,attempt=None):
        if not str(run_id).isdigit() or not os.environ.get('GH_TOKEN'):return None
        gh_headers=temp/'github.headers'
        gh_headers.write_text('Authorization: Bearer '+os.environ['GH_TOKEN']+'\nAccept: application/vnd.github+json\n')
        gh_headers.chmod(0o600)
        url='https://api.github.com/repos/'+os.environ['GITHUB_REPOSITORY']+'/actions/runs/'+str(run_id)
        if attempt:url+='/attempts/'+str(attempt)
        dest=temp/'github-run.json'
        if request(url,dest,gh_headers)!=200:return None
        try:
            obj=json.loads(dest.read_bytes())
            return {**{k:obj[k] for k in ('event','run_attempt','head_branch','html_url','created_at','status','conclusion')},'id':str(obj['id'])}
        except (KeyError,TypeError,ValueError):return None
    def scheduled_first(info,run_id):
        return bool(info and info['id']==str(run_id) and info['event']=='schedule' and info['run_attempt']==1 and info['head_branch']=='main')
    pending=[r for r in prior if r.get('proof_version')==2 and r.get('natural_eod_candidate') and not r.get('completed_run_api')]
    # Until the normal collector has attested the previous generation, its canonical
    # hashes must remain readable. The normal collector verifies these before writing.
    if market_first and pending:
        print('Market prepublication deferred until pending natural evidence is checked')
        sys.exit(0)
    served_hashes=None
    for item in ([] if market_first else pending):
        expected=item.get('expected_public_hashes',{})
        if set(expected)!=set(files):continue
        saved=item.get('actual_public_hashes') or {}
        attested=bool(item.get('publication_verified_at') and saved.get('natural-run.v1.json') and all(saved.get(name)==expected[name] for name in files))
        if not attested:
            if served_hashes is None:
                served_hashes={}
                for name in files:
                    dest=temp/('served-'+name)
                    if request(public+name,dest)==200:served_hashes[name]=hashlib.sha256(dest.read_bytes()).hexdigest()
            if served_hashes!=expected:continue
        info=run_info(item['run_id'],1)
        if scheduled_first(info,item['run_id']) and info['status']=='completed' and info['conclusion']=='success':
            item['completed_run_api']=info
            if not attested:item['publication_verified_at']=now.isoformat()
    attempt=int(os.environ.get('GITHUB_RUN_ATTEMPT','0'));run_id=os.environ.get('GITHUB_RUN_ID','')
    api_proof=run_info(run_id)
    cutoff=local
    if event=='schedule' and cron in DAILY:
        if not api_proof or not api_proof.get('created_at'):
            raise RuntimeError('Cannot establish this scheduled run creation date')
        cutoff=scheduled_cutoff(api_proof['created_at'],cron)
    first=temp/'calendar.json'
    for first_market,first_code in [('sse','000001'),('szse','399001')]:
        try:
            status=request(quote_url(first_market,first_code,320),first)
            if status!=200:raise ValueError('no exchange response')
            c=json.loads(first.read_bytes())
            if first_market=='sse':
                if c['code']!='000001':raise ValueError('unexpected calendar security')
                calendar=[datetime.strptime(str(r[0]),'%Y%m%d').date().isoformat() for r in c['kline']]
            else:
                if str(c['code'])!='0' or c['data']['code']!='399001':raise ValueError('unexpected calendar security')
                calendar=[datetime.strptime(r[0],'%Y-%m-%d').date().isoformat() for r in c['data']['picupdata']]
            if not calendar or calendar!=sorted(set(calendar)):raise ValueError('invalid calendar')
            break
        except (ValueError,TypeError,KeyError,IndexError,OSError) as error:
            source_failure('calendar_'+first_market,state='calendar_unavailable',error_type=type(error).__name__)
    else:raise RuntimeError('Both official trading calendars unavailable; no invented weekday date')
    eligible=closed_sessions(calendar,cutoff)
    assert eligible
    baseline=json.loads(Path('daily-data.v1.json').read_bytes())
    target=eligible[-1]
    sweep=cron=='55 4 * * 1-5' or event!='schedule'
    evening=event=='schedule' and cron in DAILY and DAILY[cron][0]>=20
    gap_only=evening or (event=='schedule' and cron in SATURDAY)
    superseded=not intraday and (target<baseline['latest_data_date'] or target<closed_sessions(calendar,local)[-1])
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
            market=index_market[code]
            file=first if code==first_code else temp/('index-'+code)
            status=200 if code==first_code else request(quote_url(market,code),file)
            if status==200:ingest(file,market+'_prices',code=code,lookback=300 if code==first_code else 100)
            else:source_failure(market+'_prices',code=code,http=status,state='source_unavailable')
        if turnover_needed or missing:
            incoming=snapshot('/api/private/daily-snapshot','market.json')
            if incoming.get('mode')!='public' or incoming.get('public_allowed') is not True or incoming.get('schema_version')!='jiudianban.daily.v1':
                raise ValueError('not a public market projection')
            no_quotes(incoming)
            merge_market_fields(baseline,incoming,index_market,target)
            atomic_json('daily-data.v1.json',baseline)
        atomic_json(market_receipt,{'run_id':run_id,'attempt':attempt,'target':target,'source_outcomes':outcomes})
        sys.exit(0)
    market_checked=False
    if market_receipt.is_file():
        early=json.loads(market_receipt.read_bytes())
        market_checked=(early.get('run_id'),early.get('attempt'),early.get('target'))==(run_id,attempt,target)
        if market_checked:outcomes.extend(early['source_outcomes'])
    light=not intraday and event=='schedule' and light_window(cron,target,baseline,prior)
    turnover_needed,missing_indices=market_gaps(baseline,target,index_market)
    if not light and not superseded and not market_checked and (intraday or sweep or first_code in missing_indices):
        ingest(first,first_market+'_prices',code=first_code,lookback=300)
    if superseded:source_failure('daily_collection',date=target,state='superseded_window_preserved')
    if light:source_failure('daily_collection',date=target,state='already_complete_recheck_at_1255')
    if not intraday and not light and not superseded:
        # Three actual market dates, not three calendar days: holiday-safe gap recovery.
        # Earlier complete days are revisited by the 12:55 revision sweep.
        by_day={d['date']:d for d in baseline['daily']}
        repair_days=[target] if cron in SATURDAY else eligible[-3:]
        for day in [d for d in repair_days if sweep or d==target or by_day.get(d,{}).get('all_summary',{}).get('shares_coverage')!=37]:
            for market in ('sse','szse'):
                coverage=by_day.get(day,{}).get('all_summary',{}).get('shares_coverage')
                if gap_only and coverage==37:continue  # The 12:55 sweep still checks source revisions.
                url=('https://query.sse.com.cn/commonQuery.do?'+urlencode({'isPagination':'true','pageHelp.pageSize':10000,'pageHelp.pageNo':1,'pageHelp.beginPage':1,'pageHelp.cacheSize':1,'pageHelp.endPage':1,'sqlId':'COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L','STAT_DATE':day}) if market=='sse' else 'https://www.szse.cn/api/report/ShowReport?'+urlencode({'SHOWTYPE':'xlsx','CATALOGID':'scsj_fund_jjgm','TABKEY':'tab1','txtStart':day,'txtEnd':day,'jjlb':'ETF'}))
                file=temp/(market+'-'+day);status=request(url,file)
                if status==200:ingest(file,market,date=day)
                else:source_failure(market,date=day,http=status,state='source_unavailable')
                time.sleep(.5)
            if day==target and (market_checked or (not sweep and not turnover_needed)):continue
            try:outcomes.extend(sync_turnover_day(day,temp,request,ingest))
            except (RuntimeError,ValueError,UnicodeError,KeyError) as exc:source_failure('market_turnover',date=day,state='validation_or_transport_failure',error_type=type(exc).__name__)
        price_codes=(funds if sweep else set()) | (set() if market_checked else missing_indices)
        for code in sorted(price_codes):
            if code==first_code:continue
            market=index_market.get(code) or ('szse' if code.startswith('15') else 'sse')
            file=temp/(market+'-'+code);status=request(quote_url(market,code),file)
            if status==200:ingest(file,market+'_prices',code=code,lookback=100)
            else:source_failure(market+'_prices',code=code,http=status,state='source_unavailable')
            time.sleep(.5)
        # Statutory accounting unit NAV. Never send IOPV as NAV or relabel it close.
        # SSE PCF is latest-only; PRE_TRADING_DAY is its NAV date. SZSE supplies
        # a bounded dated disclosure table; the private adapter validates headers.
        nav_to=cutoff.date().isoformat();nav_from=(cutoff.date()-timedelta(days=14)).isoformat()
        nav_ready={r['code'] for r in by_day.get(target,{}).get('rows',[]) if r.get('nav_date')==target and type(r.get('unit_nav')) in (int,float) and r['unit_nav']>0}
        for code in sorted(funds):
            if gap_only and code in nav_ready:continue
            sh=code.startswith('5')
            url=('https://query.sse.com.cn/commonQuery.do?'+urlencode({'isPagination':'false','FUNDID2':code,'sqlId':'COMMON_SSE_CP_JJLB_ETFJJGK_GGSGSHQD_JBXX_C'}) if sh else 'https://www.szse.cn/api/report/ShowReport?'+urlencode({'SHOWTYPE':'xlsx','CATALOGID':'1833','txtDmorjc':code,'txtKsrq':nav_from,'txtZzrq':nav_to,'TABKEY':'tab1'}))
            file=temp/('nav-'+code);status=request(url,file)
            if status==200:
                try:ingest(file,'nav_sse' if sh else 'nav_szse',code=code,**{'from':nav_from,'to':nav_to})
                except (RuntimeError,ValueError) as exc:source_failure('nav',code=code,state='disclosure_validation_failed',error_type=type(exc).__name__)
            else:source_failure('nav',code=code,http=status,state='source_unavailable')
            time.sleep(.5)
    published=json.loads(Path('observations-data.v1.json').read_text()) if Path('observations-data.v1.json').exists() else {}
    if Path('month-end.v1.json').exists():published['month_end']={'last':json.loads(Path('month-end.v1.json').read_text()).get('last')}
    # Auxiliary source failure never replaces a last-good module with fabricated empties.
    try:
        if not light and not superseded and (intraday or sweep):outcomes.extend(sync_extras(eligible[-1],local.date().isoformat(),sorted(funds),temp,request,observation,published,intraday_only=intraday))
    except (RuntimeError,ValueError,UnicodeError,KeyError) as exc:source_failure('auxiliary',state='validation_or_transport_failure',error_type=type(exc).__name__)
    daily_fresh=True;long_fresh=True;observations_fresh=True
    if not intraday and not light and not superseded:
        try:
            data=snapshot('/api/private/daily-snapshot','daily.json')
            assert data['schema_version']=='jiudianban.daily.v1' and data['mode']=='public' and data['public_allowed'] is True
            assert len(data['catalog'])==37 and len(data['daily'][-1]['rows'])==37
            latest=data['daily'][-1];assert latest['all_summary']['shares_coverage']==37
            assert {r['date'] for r in latest['rows']}=={data['latest_data_date']}
            assert {r['code'] for r in latest['rows']}==funds and {r['code'] for r in data['catalog']}==funds
            assert all(type(r.get('shares')) is int and r['shares']>=0 for r in latest['rows'])
            no_quotes(data)
            if len(eligible)>=2 and data['latest_data_date']<eligible[-2]:source_failure('etf_shares',date=target,state='incomplete_preserve_last_good')
            if not baseline['latest_data_date']<=data['latest_data_date']<=target:
                raise ValueError('snapshot share date outside window')
            # A later partial source response must preserve market data already published this window.
            latest_market={'market_brief':baseline.get('market_brief'),'market_turnover':baseline.get('market_turnover')}
            merge_market_fields(latest_market,data,index_market,target)
            data.update({k:v for k,v in latest_market.items() if v})
            atomic_json('daily-data.v1.json',data)
        except (RuntimeError,OSError,ValueError,KeyError,TypeError,IndexError,AssertionError) as error:
            data=baseline;latest=data['daily'][-1];daily_fresh=False
            source_failure('daily_snapshot',state='preserved_last_good',error_type=type(error).__name__)
        try:
            long=snapshot('/api/private/daily-snapshot?section=share_history','share-history.json')
            if long['coverage']['days']<260 or long['coverage']['to']!=data['latest_data_date'] or long['coverage']['expected_funds']!=37:
                raise ValueError('incomplete year of ETF disclosures')
            no_quotes(long)
            atomic_json('share-history.v1.json',long)
        except (RuntimeError,OSError,ValueError,KeyError,TypeError):
            long=json.loads(Path('share-history.v1.json').read_bytes())
            if long['coverage']['days']<260 or long['coverage']['expected_funds']!=37:raise RuntimeError('No valid previous long share history')
            long_fresh=False;source_failure('share_history',state='preserved_last_good')
    else:
        data=json.loads(Path('daily-data.v1.json').read_text());latest=data['daily'][-1]
        long=json.loads(Path('share-history.v1.json').read_text())
    try:
        observations=({k:v for k,v in published.items() if k!='month_end'} if superseded or light
                      else snapshot('/api/private/observation-snapshot','observations.json'))
        if observations.get('mode')!='public' or observations.get('public_allowed') is not True:raise ValueError('not a public observation projection')
        no_quotes(observations)
    except (RuntimeError,OSError,ValueError,KeyError,TypeError):
        if published.get('mode')!='public' or published.get('public_allowed') is not True:raise RuntimeError('No valid previous observation projection')
        observations={k:v for k,v in published.items() if k!='month_end'}
        observations_fresh=False;source_failure('observations',state='preserved_last_good')
    no_quotes(observations);no_quotes(long)
    observations['etf_analysis']=long
    atomic_json('observations-data.v1.json',observations)
    if not intraday and not light and not superseded and sweep:
        try:
            monthly=snapshot('/api/private/observation-snapshot?section=month_end','month-end.json')
            old=json.loads(Path('month-end.v1.json').read_bytes()) if Path('month-end.v1.json').exists() else {'rows':[]}
            periods=[r['period'] for r in monthly['rows']]
            old_periods={r['period'] for r in old['rows']}
            if (monthly.get('frequency')!='monthly' or not periods or periods!=sorted(set(periods))
                    or monthly.get('first')!=periods[0] or monthly.get('last')!=periods[-1]
                    or not old_periods.issubset(periods)):
                raise ValueError('monthly coverage regression')
            atomic_json('month-end.v1.json',monthly)
        except (RuntimeError,OSError,ValueError,KeyError,TypeError):source_failure('month_end',state='preserved_last_good')
    observed_day=data['latest_data_date'];expected_core={f['code'] for f in catalog if f['core']}
    core_rows=[r for r in latest['rows'] if r['code'] in expected_core]
    prev=calendar[calendar.index(observed_day)-1] if observed_day in calendar and calendar.index(observed_day)>0 else None
    def actual_amount(x):return type(x) in (int,float) and math.isfinite(x)
    delta_count=sum(r.get('previous_date')==prev and prev is not None and r.get('continuous') is True and type(r.get('previous_shares')) is int and r['shares']-r['previous_shares']==r.get('delta_shares') for r in core_rows)
    nav_count=sum(r.get('nav_date')==observed_day and r.get('nav_source_id')==('official_sse_nav' if r['code'].startswith('5') else 'official_szse_nav') and actual_amount(r.get('unit_nav')) and r['unit_nav']>0 and actual_amount(r.get('nav_estimated_share_change_yuan')) for r in core_rows)
    def verified_upload(r,states):
        return r.get('http')==200 and r.get('state') in states and r.get('source_sha256')==r.get('sha256') and bool(r.get('sha256'))
    source_proofs={m:any(r.get('market')==m and r.get('date')==observed_day and r.get('verified_date')==observed_day and r.get('coverage')==n and verified_upload(r,('stored','already_stored')) for r in outcomes) for m,n in [('sse',21),('szse',16)]}
    nav_proofs={r['code'] for r in outcomes if r.get('market') in ('nav_sse','nav_szse') and verified_upload(r,('stored_nav','already_stored_nav')) and observed_day in (r.get('verified_from'),r.get('verified_to'))}
    natural=bool(not intraday and event=='schedule' and attempt==1 and scheduled_first(api_proof,run_id) and not superseded and daily_fresh and long_fresh and observations_fresh and observed_day==target and all(source_proofs.values()) and len(expected_core)==34 and delta_count==34 and nav_count==34 and expected_core.issubset(nav_proofs))
    hashes={f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files}
    receipt={'proof_version':2,'run_id':run_id,'run_attempt':attempt,'event':event,'schedule':os.environ.get('JDB_SCHEDULE'),'run_api':api_proof,'natural_eod_candidate':natural,'executed_at':now.isoformat(),'execution_date_shanghai':local.date().isoformat(),'source_calendar_latest':calendar[-1],'latest_completed_market_date':target,'scheduled_cutoff_shanghai':cutoff.isoformat(),'collection_mode':'minute' if intraday else 'superseded_window' if superseded else 'complete_recheck' if light else 'full_daily','share_date':observed_day,'same_date_fund_coverage':latest['all_summary']['shares_coverage'],'core_delta_coverage':delta_count,'core_nav_coverage':nav_count,'verified_market_uploads':source_proofs,'same_day_core_nav_uploads':len(expected_core&nav_proofs),'public_daily_sha256':hashes['daily-data.v1.json'],'expected_public_hashes':hashes,'publication_verified_at':None,'source_outcomes':outcomes}
    if not intraday:
        prior=[r for r in prior if (r.get('run_id'),r.get('run_attempt'))!=(run_id,attempt)]
        prior.append(receipt)
    ledger['runs']=prior[-64:]
    valid=[r for r in ledger['runs'] if r.get('proof_version')==2 and r.get('natural_eod_candidate') and r.get('publication_verified_at') and scheduled_first(r.get('completed_run_api'),r['run_id']) and r['completed_run_api']['status']=='completed' and r['completed_run_api']['conclusion']=='success']
    source_days=sorted({r['share_date'] for r in valid})
    required=[d for d in calendar if d<=max(source_days,default='')][-3:]
    matched=[];previous_execution=''
    for day in required:
        candidates=sorted((r for r in valid if r['share_date']==day and r['execution_date_shanghai']>previous_execution),key=lambda r:r['execution_date_shanghai'])
        if not candidates:break
        item=candidates[0];previous_execution=item['execution_date_shanghai'];matched.append({'share_date':day,'execution_date_shanghai':previous_execution,'run_id':item['run_id']})
    ledger['acceptance']={'state':'PASS' if len(matched)==3 else 'OBSERVING','required_consecutive_market_dates':3,'verified_market_dates':source_days,'distinct_execution_dates':sorted({r['execution_date_shanghai'] for r in valid}),'matched_natural_runs':matched,'basis':'Dated first-attempt exchange and NAV receipts, successful completed-run API and canonical files; three ascending market/execution pairs.'}
    atomic_json('natural-run.v1.json',ledger)
    Path('run-receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
    print('Validated',data['latest_data_date'],'37 same-date shares; NAV coverage',receipt['core_nav_coverage'],'natural acceptance',ledger['acceptance']['state'])
