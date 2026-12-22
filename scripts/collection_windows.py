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

DISPATCH_CLAIM_MINUTES = 30
DISPATCH_SEND_MINUTES = 5


def _instant(value):
    stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('naive timestamp')
    return stamp


def automatic_run(info, trigger='schedule', proof=None):
    """The single authority for a collector run that counts as automatically started.

    A GitHub ``schedule`` event qualifies by itself. A ``workflow_dispatch`` qualifies only
    with the Worker's Cloudflare dispatch proof for this exact run: a Worker nonce, a daily
    window, the planned Shanghai slot that GitHub's own creation time maps back to, a send
    time just after that slot and a run created within the claim interval of the send.
    Hand-started runs, including ones that copy a window name, never qualify.
    """
    if not isinstance(info, dict):
        return False
    event = info.get('event')
    if event == 'schedule':
        return trigger in (None, 'schedule') and proof is None
    if event != 'workflow_dispatch' or trigger != 'cloudflare' or not isinstance(proof, dict):
        return False
    try:
        window = proof['window']
        nonce = proof['nonce']
        if (window not in DAILY or not isinstance(nonce, str) or len(nonce) != 32 or
                any(ch not in '0123456789abcdef' for ch in nonce) or
                str(proof['run_id']) != str(info.get('id'))):
            return False
        planned = _instant(proof['planned_shanghai']).astimezone(SHANGHAI)
        dispatched = _instant(proof['dispatched_at'])
        created = _instant(info['created_at'])
        return (planned == scheduled_cutoff(info['created_at'], window) and
                planned <= dispatched <= planned + timedelta(minutes=DISPATCH_SEND_MINUTES) and
                dispatched - timedelta(minutes=1) <= created <= dispatched + timedelta(minutes=DISPATCH_CLAIM_MINUTES))
    except (KeyError, TypeError, ValueError):
        return False


def automatic_row(info, row):
    """Apply automatic_run to a run object and its published receipt row."""
    if not isinstance(row, dict):
        return False
    return (row.get('event') == (info or {}).get('event') and
            automatic_run(info, row.get('trigger', 'schedule'), row.get('dispatch_proof')))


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

def daily_target(calendar, cutoff, started, baseline_day, cron, intraday):
    """Keep the original slot date and recover a delayed daytime event after the evening window opens."""
    eligible = closed_sessions(calendar, cutoff)
    target = eligible[-1]
    latest_closed = closed_sessions(calendar, started)[-1]
    evening_open = DAILY['10 12 * * 1-5']
    late_daytime = (
        cron in DAILY and cron not in SATURDAY and DAILY[cron] < evening_open
        and cutoff.date() == started.date()
        and (started.hour, started.minute) >= evening_open
        and latest_closed == started.date().isoformat()
        and target < latest_closed and baseline_day <= latest_closed
    )
    if late_daytime:
        return closed_sessions(calendar, started), False, True
    superseded = not intraday and (target < baseline_day or target < latest_closed)
    return eligible, superseded, False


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

def shares_complete_projection(block, target, catalog):
    if block.get('date') != target:
        return False
    funds = {f['code'] for f in catalog}
    core = {f['code'] for f in catalog if f['core']}
    rows = block.get('rows', [])
    if not (len(rows) == 37 == len(funds) and len(core) == 34 and {r.get('code') for r in rows} == funds):
        return False
    if not all(r.get('date') == target and type(r.get('shares')) is int and r['shares'] >= 0 for r in rows):
        return False
    return all(r.get('continuous') is True and r.get('delta_shares') is not None
               for r in rows if r['code'] in core)


def light_window(cron, target, daily):
    if cron not in SATURDAY:
        return False
    if not shares_complete_projection(daily['daily'][-1], target, daily['catalog']):
        return False
    market = daily.get('market_turnover') or {}
    indices = (daily.get('market_brief') or {}).get('indices') or []
    required = {'000001','000300','000905','000852','000510','399001','399006'}
    if not market.get('complete') or market.get('date') != target or {r.get('code') for r in indices if r.get('date') == target} != required:
        return False
    return True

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
    day=turnover.get('date','')
    if (turnover.get('complete') and old_turnover.get('date','')<=day<=target
            and turnover.get('latest_complete_date',day)==day):
        rows=turnover.get('markets') or []
        if len(rows)==2 and {r.get('market') for r in rows}=={'SSE','SZSE'} and all(r.get('date')==turnover['date'] for r in rows):
            history=turnover.get('history',[])
            if all(r.get('date','')<=day for r in history):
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


def exchange_sessions(fetch, *clocks):
    """Read complete official SZSE months covering the scheduled and actual clocks."""
    from calendar import monthrange

    first = min(clock.date() for clock in clocks) - timedelta(days=40)
    last = max(clock.date() for clock in clocks)
    month = first.replace(day=1)
    sessions = []
    while month <= last:
        size = monthrange(month.year, month.month)[1]
        expected = {(month + timedelta(days=i)).isoformat() for i in range(size)}
        url = ('https://www.szse.cn/api/report/exchange/onepersistenthour/monthList?month='
               + month.strftime('%Y-%m'))
        flags = {}
        for row in fetch(url)['data']:
            day, flag = row['jyrq'], row['jybz']
            if day not in expected or day in flags or flag not in ('0', '1'):
                raise ValueError('Invalid SZSE monthly calendar row')
            flags[day] = flag
        if flags.keys() != expected or '1' not in flags.values():
            raise ValueError('Incomplete SZSE monthly calendar')
        sessions.extend(day for day, flag in flags.items() if flag == '1' and first.isoformat() <= day <= last.isoformat())
        month += timedelta(days=size)
    return sorted(sessions)


def target_fault(outcome, target, relevant_nav):
    """Recognize only failed source calls applicable to this archive session."""
    state = outcome.get('state')
    if outcome.get('kind') in ('daily_snapshot', 'share_history', 'publication_validation'):
        return outcome.get('date') == target and state == 'preserved_last_good'
    if state not in {'source_unavailable', 'private_transport_unavailable', 'private_ingest_unavailable',
                     'private_validation_failed', 'disclosure_validation_failed'}:
        return False
    if outcome.get('market') in ('sse', 'szse'):
        return outcome.get('date') == target
    if outcome.get('market') in ('nav_sse', 'nav_szse') and outcome.get('code') in relevant_nav:
        return outcome.get('target_date') == target
    return False
