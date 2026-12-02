"""Bounded official public-file transport. Financial parsing and calculation run in the private Worker."""
from urllib.parse import urlencode,urljoin
import re

def sync_intraday(day,codes,output,request,post_observation):
    result=[]
    for code in [*codes,'000001','399001']:
        sh=code.startswith('5') or code=='000001'
        url=('https://yunhq.sse.com.cn:32042/v1/sh1/line/'+code+'?begin=0&end=-1&select=time,price,volume,amount' if sh else 'https://www.szse.cn/api/market/ssjjhq/getTimeData?marketId=1&code='+code)
        file=output/('interval-'+code+'.json');status=request(url,file)
        if status==200:result.append(post_observation(file,'minute',date=day,code=code))
        else:result.append({'kind':'minute','date':day,'code':code,'http':status,'state':'source_unavailable'})
    return result

def sync_reports(day,output,request,post_observation):
    result=[]
    page='https://www.csdata.cn/cmsmc/cgfb/rzrqsj/rzrqscmrsjtj/index.html';local=output/'margin-index.html'
    index_status=request(page,local)
    if index_status==200:
        for raw,stamp in re.findall(r'href="([^"]+\.xlsx)"[^>]*title="融资融券市场每日数据统计(\d{8})"',local.read_text(encoding='utf-8',errors='replace')):
            url=urljoin(page,raw)
            if not re.fullmatch(r'https://www\.csdata\.cn/cmsmc/articleFileDir/\d{4}-\d\d/\d\d/[a-fA-F0-9]+\.xlsx',url):continue
            date=stamp[:4]+'-'+stamp[4:6]+'-'+stamp[6:]
            if date>day:continue
            file=output/('margin-'+date+'.xlsx')
            status=request(url,file)
            if status==200:result.append(post_observation(file,'margin',date=date))
            else:result.append({'kind':'margin','date':date,'http':status,'state':'workbook_unavailable'})
            break
    if not result:result.append({'kind':'margin','date':day,'http':index_status,'state':'no_official_dated_report' if index_status==200 else 'index_unavailable'})
    for code in ['IF','IH','IC','IM','TS','TF','T','TL']:
        stamp=day.replace('-','');url='http://www.cffex.com.cn/sj/ccpm/'+stamp[:6]+'/'+stamp[6:]+'/'+code+'.xml';file=output/('cffex-'+code+'.xml')
        status=request(url,file)
        if status==200:result.append(post_observation(file,'futures',date=day,code=code))
        else:result.append({'kind':'futures','date':day,'code':code,'http':status,'state':'source_unavailable'})
    return result

def sync_exchange_margin(day,output,request,post_observation):
    """Only paired official totals; uploader passes source_url as X-Source-URL, never query data."""
    import base64,json
    stamp=day.replace('-','');results=[]
    shurl='https://www.sse.com.cn/market/dealingdata/overview/margin/a/rzrqjygk'+stamp+'.xls';sh=output/('sse-margin-'+stamp+'.xls')
    status=request(shurl,sh)
    if status==200:results.append(post_observation(sh,'sse_margin',date=day,source_url=shurl))
    else:results.append({'kind':'sse_margin','date':day,'http':status,'state':'source_unavailable'})
    base='https://www.szse.cn/api/report/ShowReport';params={'CATALOGID':'1837_xxpl','txtDate':day,'TABKEY':'tab1'}
    jsp=output/('szse-margin-'+stamp+'.json');book=output/('szse-margin-'+stamp+'.xlsx')
    status=request(base+'/data?'+urlencode({'SHOWTYPE':'JSON',**params}),jsp)
    if status!=200:return results+[{'kind':'szse_margin','date':day,'http':status,'state':'source_unavailable'}]
    try:
        tabs=json.loads(jsp.read_bytes())
        if len(tabs)!=1 or tabs[0]['metadata']['subname']!=day or not tabs[0].get('data'):return results+[{'kind':'szse_margin','date':day,'state':'no_dated_rows'}]
    except (ValueError,KeyError,TypeError):return results+[{'kind':'szse_margin','date':day,'state':'unexpected_source_format'}]
    status=request(base+'?'+urlencode({'SHOWTYPE':'xlsx',**params}),book)
    if status!=200:return results+[{'kind':'szse_margin','date':day,'http':status,'state':'workbook_unavailable'}]
    packet=output/('szse-margin-'+stamp+'.packet.json');packet.write_text(json.dumps({'dated_json':jsp.read_text(),'xlsx_base64':base64.b64encode(book.read_bytes()).decode('ascii')},ensure_ascii=False,separators=(',',':')))
    results.append(post_observation(packet,'szse_margin',date=day))
    return results

import datetime as dt
from html.parser import HTMLParser
import re
from urllib.parse import urljoin

class MonthlyReportLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.reports=[]
    def handle_starttag(self,tag,attrs):
        if tag!='a':
            return
        values=dict(attrs)
        title=re.fullmatch(r'融资融券业务月度数据（截至(\d{4})年(\d{1,2})月）',values.get('title',''))
        url=urljoin('https://www.csdata.cn/',values.get('href',''))
        if title and 1<=int(title[2])<=12 and re.fullmatch(r'https://www\.csdata\.cn/cmsmc/articleFileDir/\d{4}-\d\d/\d\d/[a-f0-9]{32}\.xls',url):
            self.reports.append((f'{int(title[1]):04d}-{int(title[2]):02d}',url))

def sync_monthly(day,published_last,output,request,post_observation):
    """Use public cached last period, do not redownload an already-published month."""
    latest_candidate=(dt.date.fromisoformat(day).replace(day=1)-dt.timedelta(days=1)).strftime('%Y-%m')
    if published_last and published_last>=latest_candidate:
        return {'kind':'margin_months','state':'already_current','period':published_last}
    page='https://www.csdata.cn/cmsmc/cgfb/rzrqsj/ydtj/index.html'
    local=output/'margin-month-index.html'
    status=request(page,local)
    if status!=200:return {'kind':'margin_months','state':'index_unavailable','http':status}
    parser=MonthlyReportLinks();parser.feed(local.read_text(encoding='utf-8'))
    if not parser.reports:return {'kind':'margin_months','state':'no_official_month_title'}
    period,url=max(parser.reports)
    if period>latest_candidate or published_last and period<=published_last:
        return {'kind':'margin_months','state':'no_new_completed_month','period':period}
    file=output/('margin-month-end-'+period+'.xls')
    status=request(url,file)
    if status!=200:return {'kind':'margin_months','state':'workbook_unavailable','http':status}
    nextmonth=(dt.date.fromisoformat(period+'-01')+dt.timedelta(days=32)).replace(day=1)
    return post_observation(file,'margin_months',date=(nextmonth-dt.timedelta(days=1)).isoformat(),source_url=url)

def sync_extras(day,today,catalog_codes,output,request,post_observation,published_observations,intraday_only=False):
    """Actual exchange date + Shanghai wall date. Return at most one receipt per fixed source/instrument."""
    from pathlib import Path
    from urllib.parse import urlsplit
    def iso(value):
        return dt.date.fromisoformat(str(value)).isoformat()
    day,today=iso(day),iso(today)
    if day>today:raise ValueError('observation day exceeds Shanghai date')
    codes=sorted(set(catalog_codes))
    if len(codes)!=37 or any(not re.fullmatch(r'(?:5|15)\d{4,5}',str(code)) or len(str(code))!=6 for code in codes):
        raise ValueError('the project requires its fixed 37-code catalog')
    output=Path(output);output.mkdir(exist_ok=True,parents=True)
    blocked={};allowed={'yunhq.sse.com.cn','www.sse.com.cn','www.szse.cn','www.csdata.cn','www.cffex.com.cn'}
    def source(url,dest):
        host=urlsplit(url).hostname
        if host not in allowed:raise ValueError('unexpected source host')
        if host in blocked:return blocked[host]
        try:status=int(request(url,dest))
        except (OSError,TimeoutError,ValueError):status=0
        if status in (401,403,429):blocked[host]=status
        return status
    def submit(file,kind,**params):
        base={'kind':kind,'date':params['date'],**({'code':params['code']} if 'code' in params else {})}
        try:answer=post_observation(file,kind,**params)
        except (OSError,TimeoutError,ValueError) as error:
            return {**base,'state':'private_ingest_unavailable','error_type':type(error).__name__}
        if isinstance(answer,dict):
            # Source receipts only. Uploaded data, private responses, URLs and auth never enter the public log.
            keys=('state','http','status','coverage','complete','source_sha256','observed_at','reported_period','changes')
            result={**base,**{k:answer[k] for k in keys if k in answer and isinstance(answer[k],(str,int,float,bool))}}
            if 'state' not in result:result['state']='ingest_receipt_not_classified'
            return result
        return {**base,'state':'ingest_receipt_not_classified','http':answer if isinstance(answer,int) else 0}
    def isolated(kind,call):
        try:return call()
        except (OSError,ValueError,KeyError,IndexError,TypeError) as error:
            return [{'kind':kind,'date':day,'state':'source_format_or_transport_unavailable','error_type':type(error).__name__}]
    date=today if intraday_only else day
    outcomes=isolated('minute',lambda:sync_intraday(date,codes,output,source,submit))
    if intraday_only:return outcomes
    outcomes.extend(isolated('reports',lambda:sync_reports(day,output,source,submit)))
    outcomes.extend(isolated('exchange_margin',lambda:sync_exchange_margin(day,output,source,submit)))
    published=published_observations or {}
    month=published.get('month_end') or (published.get('margin') or {}).get('month_end') or {}
    last=month.get('last') if isinstance(month,dict) else None
    if last and not re.fullmatch(r'\d{4}-(?:0[1-9]|1[0-2])',str(last)):last=None
    outcomes.extend(isolated('margin_months',lambda:[sync_monthly(today,last,output,source,submit)]))
    if len(outcomes)>51:raise RuntimeError('unexpected source breadth')
    return outcomes
