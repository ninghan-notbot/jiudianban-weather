"""Shanghai collection windows. Trading dates always come from a dated exchange calendar."""
from datetime import datetime, timedelta, timezone

SHANGHAI = timezone(timedelta(hours=8))
DAILY = {
    '10 12 * * 1-5': (20, 10),
    '5 14 * * 1-5': (22, 5),
    '5 15 * * 1-5': (23, 5),
    '35 0 * * 1-5': (8, 35),
    '45 0 * * 1-5': (8, 45),  # Previously queued jobs during rollout.
    '55 4 * * 1-5': (12, 55),
    '35 0 * * 6': (8, 35),
    '55 4 * * 6': (12, 55),
}
SATURDAY = {'35 0 * * 6', '55 4 * * 6'}
MINUTE = {'40,55 1 * * 1-5', '10,25,40,55 2,5,6 * * 1-5', '10,25 3 * * 1-5', '3 7 * * 1-5'}

def collection_mode(event, cron):
    if event != 'schedule' or cron in DAILY:
        return 'daily'
    if cron in MINUTE:
        return 'minute'
    raise ValueError('Unrecognized scheduled window: ' + str(cron))

def scheduled_cutoff(created_at, cron):
    """Recover the scheduled weekday even when a runner starts after midnight."""
    local = datetime.fromisoformat(created_at.replace('Z', '+00:00')).astimezone(SHANGHAI)
    hour, minute = DAILY[cron]
    slot = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if slot > local:
        slot -= timedelta(days=1)
    allowed_days = {5} if cron in SATURDAY else range(5)
    while slot.weekday() not in allowed_days:
        slot -= timedelta(days=1)
    return slot

def closed_sessions(calendar, cutoff):
    day = cutoff.date().isoformat()
    return [d for d in calendar if d < day or (d == day and (cutoff.hour,cutoff.minute) >= (15,15))]

def complete_projection(block, target, catalog):
    if block.get('date') != target:
        return False
    funds = {f['code'] for f in catalog}
    core = {f['code'] for f in catalog if f['core']}
    rows = block.get('rows',[])
    if len(rows) != 37 or len(funds) != 37 or {r['code'] for r in rows} != funds or len(core) != 34:
        return False
    if not all(r.get('date') == target and type(r.get('shares')) is int and r['shares']>=0 for r in rows):
        return False
    return all(r.get('nav_date') == target and r.get('continuous') is True
               and r.get('nav_estimated_share_change_yuan') is not None for r in rows if r['code'] in core)

def light_window(cron, target, daily, prior):
    if cron not in DAILY or cron == '55 4 * * 1-5':
        return False
    if not complete_projection(daily['daily'][-1], target, daily['catalog']):
        return False
    market = daily.get('market_turnover') or {}
    indices = (daily.get('market_brief') or {}).get('indices') or []
    required = {'000001','000300','000905','000852','000510','399001','399006'}
    if not market.get('complete') or market.get('date') != target or {r.get('code') for r in indices if r.get('date') == target} != required:
        return False
    # Weekend catch-up does not repeat complete sources or earn a new natural proof.
    if cron in SATURDAY:
        return all(row.get('nav_date') == target and type(row.get('unit_nav')) in (int,float)
                   and row['unit_nav'] > 0 for row in daily['daily'][-1]['rows'])
    # A manual run cannot suppress the first verifiable natural full collection.
    return any(r.get('share_date') == target and r.get('natural_eod_candidate')
               and r.get('publication_verified_at') and r.get('completed_run_api',{}).get('conclusion')=='success' for r in prior)

def market_gaps(daily, target, index_codes):
    market = daily.get('market_turnover') or {}
    turnover_needed = not (market.get('complete') and market.get('date','') >= target)
    indices = (daily.get('market_brief') or {}).get('indices',[])
    dated = {r['code'] for r in indices if r.get('date','') >= target and type(r.get('point')) in (int,float) and r['point']>0}
    return turnover_needed, set(index_codes)-dated

def merge_market_fields(current, incoming, index_codes, target):
    """Allow only the two existing public sections; preserve last-good dated observations."""
    turnover=incoming.get('market_turnover') or {}
    old_turnover=current.get('market_turnover') or {}
    if turnover.get('complete') and old_turnover.get('date','')<=turnover.get('date','')<=target:
        rows=turnover.get('markets') or []
        if len(rows)==2 and {r.get('market') for r in rows}=={'SSE','SZSE'} and all(r.get('date')==turnover['date'] for r in rows):
            history=turnover.get('history',[])
            if all(r.get('date','')<=target for r in history):
                current['market_turnover']=turnover
    old_brief=current.get('market_brief') or {}
    brief=incoming.get('market_brief') or {}
    combined={r['code']:r for r in old_brief.get('indices',[]) if r.get('code') in index_codes}
    for r in brief.get('indices',[]):
        code=r.get('code')
        if code in index_codes and combined.get(code,{}).get('date','')<=r.get('date','')<=target and type(r.get('point')) in (float,int) and r['point']>0:
            combined[code]=r
    if combined and brief:
        current['market_brief']={**brief,'indices':list(combined.values())}
