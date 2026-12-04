"""Validate public projections before staging them or trusting their derived amounts."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import math

import public_projection_schema as schema


DAILY = 'daily-data.v1.json'
LONG = 'share-history.v1.json'
OBSERVATIONS = 'observations-data.v1.json'
MONTHLY = 'month-end.v1.json'
LEDGER = 'natural-run.v1.json'
DATA_FILES = (DAILY, OBSERVATIONS, LONG, MONTHLY)
AMOUNT = 'nav_estimated_share_change_yuan'
BASIS = 'official_unit_nav'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def iso_day(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def finite(value):
    if type(value) is Decimal:
        return value.is_finite()
    return type(value) in (int, float) and math.isfinite(value)


def ordered(rows, key='date'):
    indexed = {row[key]: row for row in rows}
    require(len(indexed) == len(rows) and list(indexed) == sorted(indexed), 'Duplicate or unordered archive entries')
    return indexed


def preserve_window(old, new):
    """Allow the same bounded window to roll forward without holes or replaced dates."""
    if not old:
        return
    require(bool(new) and next(reversed(new)) >= next(reversed(old)), 'Archive date regressed')
    first = next(iter(new))
    removed_prefix = sum(key < first for key in old)
    appended = sum(key > next(reversed(old)) for key in new)
    require(removed_prefix <= appended and all(key in new for key in old if key >= first),
            'Previously retained dates disappeared')


def preserve_fields(old, new, fields):
    require(all(old.get(key) is None or new.get(key) is not None for key in fields), 'Known dated fact disappeared')


def group_check(summary, rows):
    count = len(rows)
    shares = {code: row['shares'] for code, row in rows.items() if row['shares'] is not None}
    deltas = {code: row['delta_shares'] for code, row in rows.items() if row['delta_shares'] is not None}
    navs = {code: row['unit_nav'] for code, row in rows.items() if row.get('unit_nav') is not None}
    amounts = {code: Decimal(str(row[AMOUNT])) for code, row in rows.items() if row.get(AMOUNT) is not None}
    expected = {
        'expected': count, 'shares_coverage': len(shares), 'delta_coverage': len(deltas),
        'shares': sum(shares.values()) if len(shares) == count else None,
        'delta_shares': sum(deltas.values()) if len(deltas) == count else None,
        'nav_coverage': len(navs), 'nav_estimate_coverage': len(amounts), 'valuation_basis': BASIS,
        'nav_date': next(iter(rows.values()))['date'] if len(navs) == count else None,
    }
    require(all(summary.get(key) == value for key, value in expected.items()), 'Inconsistent dated share or NAV summary')
    require(set(summary['missing_shares']) == rows.keys() - shares.keys() and
            set(summary['missing_delta']) == rows.keys() - deltas.keys(), 'Inconsistent missing-fund summary')
    for key, sign in (('rising', 1), ('falling', -1), ('unchanged', 0)):
        require(summary[key] == sum((delta > 0) - (delta < 0) == sign for delta in deltas.values()),
                'Inconsistent dated share direction summary')
    amount = summary.get(AMOUNT)
    total = sum(amounts.values(), Decimal(0)) if len(amounts) == count else None
    require((Decimal(str(amount)) if amount is not None else None) == total, 'Inconsistent rounded NAV aggregate')


def market_fields(source, *, text=(), number=(), flags=()):
    """Select only the documented scalar fields of a public market record."""
    result = {}
    for keys, valid in ((text, lambda value: type(value) is str),
                        (number, lambda value: value is None or finite(value)),
                        (flags, lambda value: type(value) is bool)):
        for key in keys:
            if key in source:
                require(valid(source[key]), 'Invalid public market field type')
                result[key] = source[key]
    return result


def turnover_fields(source):
    item = market_fields(source, text=('date',), number=('total_turnover_yuan', 'total_precision_yuan'),
                         flags=('complete',))
    item['markets'] = [market_fields(row, text=('market','date','source_id'),
                                     number=('turnover_yuan','precision_yuan')) for row in source['markets']]
    return item


def project_market_sections(data):
    """Keep only the limited index and turnover facts in the public shape."""
    if 'market' in data:
        market = data['market']
        require(not market.get('history') and not market.get('catalog'), 'Unexpected public price history')
        data['market'] = {'catalog': [], 'history': [],
                          **market_fields(market, text=('availability',))}
    if data.get('market_brief') is not None:
        brief = data['market_brief']
        projected = market_fields(brief, text=('frequency','assessment','express_permission','method'))
        projected['indices'] = [market_fields(row, text=('code','name','date','source_id'),
                                               number=('point','change_pct')) for row in brief['indices']]
        data['market_brief'] = projected
    if data.get('market_turnover') is not None:
        turnover = data['market_turnover']
        if not turnover.get('complete'):
            data['market_turnover'] = None
            return
        projected = turnover_fields(turnover)
        projected.update(market_fields(turnover, text=('market_scope','frequency','latest_complete_date','assessment',
                                                       'express_permission','method')))
        projected['history'] = [turnover_fields(row) for row in turnover.get('history', [])]
        if 'sources' in turnover:
            projected['sources'] = [market_fields(row, text=('id','name','url','navigation','unit'))
                                    for row in turnover['sources']]
        data['market_turnover'] = projected


def market_projection(data):
    market = data.get('market') or {}
    market_keys = ('market','market_brief','market_turnover')
    schema.valid({key:data[key] for key in market_keys if key in data}, schema.MARKET, DAILY)
    require(not market.get('history') and not market.get('catalog') and data.get('cost_simulation') is None,
            'Unexpected public price history or simulation')
    indices = (data.get('market_brief') or {}).get('indices', [])
    codes = {row['code'] for row in indices}
    require(len(codes) == len(indices) and codes <= {'000001','000300','000905','000852','000510','399001','399006'}
            and all(iso_day(row['date']) and finite(row['point']) and row['point'] > 0 for row in indices),
            'Invalid public index summary')
    turnover = data.get('market_turnover') or {}
    if turnover.get('complete'):
        history = turnover.get('history', [])
        require(turnover.get('latest_complete_date', turnover['date']) == turnover['date'] and
                len(history) <= 2 and all(item['date'] <= turnover['date'] for item in history),
                'Unexpected market-turnover history')
        for item in [turnover, *history]:
            rows = item['markets']
            require(iso_day(item['date']) and len(rows) == 2 and {row['market'] for row in rows} == {'SSE','SZSE'}
                    and all(row['date'] == item['date'] and finite(row['turnover_yuan']) for row in rows),
                    'Invalid dated exchange turnover')
            precision = Decimal(str(item.get('total_precision_yuan', turnover['total_precision_yuan'])))
            total = sum(Decimal(str(row['turnover_yuan'])) for row in rows)
            require(precision > 0 and (total/precision).quantize(Decimal(1), rounding=ROUND_HALF_UP)*precision ==
                    Decimal(str(item['total_turnover_yuan'])), 'Incorrect market turnover aggregate')


def daily_archive(data, catalog=None, baseline=None, sessions=None):
    """Return the latest core NAV coverage after checking every retained daily block."""
    require(data.get('schema_version') == 'jiudianban.daily.v1' and data.get('mode') == 'public'
            and data.get('public_allowed') is True, 'Not a public daily share projection')
    schema.valid(data, schema.DAILY, DAILY)
    market_projection(data)
    funds = {fund['code']: fund for fund in data['catalog']}
    require(len(funds) == len(data['catalog']) == 37, 'Invalid public fund catalog')
    core = {code for code, fund in funds.items() if fund['core'] is True}
    baskets = {basket['name']: set(basket['codes']) for basket in data['baskets']}
    require(len(core) == 34 and len(baskets) == len(data['baskets']) == 12 and
            all(codes and codes <= funds.keys() for codes in baskets.values()), 'Invalid fund groups')
    if catalog is not None:
        require(funds.keys() == {fund['code'] for fund in catalog} and
                core == {fund['code'] for fund in catalog if fund['core']},
                'Unexpected fund catalog changes')
    blocks = ordered(data['daily'])
    days = list(blocks)
    timeline = data['calendar']['dates']
    require(days and all(iso_day(day) for day in timeline) and timeline == sorted(set(timeline)) and
            days == [day for day in timeline if days[0] <= day <= days[-1]] and
            days[-1] == data['latest_data_date'], 'Invalid public archive dates')
    cover = data['coverage']
    require((cover['from'], cover['to'], cover['days'], cover['expected_funds'], cover['core_funds'], cover['basket_count'])
            == (days[0], days[-1], len(days), 37, 34, 12), 'Inconsistent archive coverage')
    if sessions:
        start = max(timeline[0], sessions[0])
        require([day for day in timeline if start <= day <= days[-1]] ==
                [day for day in sessions if start <= day <= days[-1]], 'Archive disagrees with official sessions')
    old = ordered(baseline['daily']) if baseline is not None else {}
    preserve_window(old, blocks)
    if baseline is not None:
        require(core == {fund['code'] for fund in baseline['catalog'] if fund['core']}
                and baskets == {basket['name']: set(basket['codes']) for basket in baseline['baskets']},
                'Unexpected change to the core pool or baskets')
    prior_rows = {}
    positions = {day: i for i, day in enumerate(timeline)}
    for day, block in blocks.items():
        offset = positions[day]
        previous = timeline[offset - 1] if offset else data['calendar'].get('previous_for_first')
        require(block['previous_date'] == previous and
                (previous is None or (iso_day(previous) and previous < day)), 'Incorrect previous session')
        rows = {row['code']: row for row in block['rows']}
        require(len(block['rows']) == 37 and rows.keys() == funds.keys(), 'Unexpected fund rows or duplicates')
        historical = {row['code']: row for row in old.get(day, {}).get('rows', [])}
        for code, row in rows.items():
            shares, prior, delta = (row[key] for key in ('shares', 'previous_shares', 'delta_shares'))
            require(row['date'] == day and row['previous_date'] == previous and
                    all(value is None or type(value) is int and value >= 0 for value in (shares, prior)),
                    'Invalid dated share record')
            if shares is not None:
                require(row.get('share_source_id') == ('sse' if code.startswith('5') else 'szse'), 'Wrong share source')
            if prior_rows and prior is not None:
                require(prior == prior_rows[code]['shares'], 'Historical previous shares do not match')
            if delta is not None:
                require(type(delta) is int and shares is not None and prior is not None and shares - prior == delta and
                        row['continuous'] is True and row['line_break_before'] is False, 'Invalid dated share delta')
            else:
                require(prior is None and row.get('continuous') is False and row.get('line_break_before') is True,
                        'Missing delta lacks its explicit share-series gap')
            nav = row.get('unit_nav')
            if nav is None:
                require(row.get('nav_date') is None and row.get(AMOUNT) is None, 'Amount without dated NAV')
            else:
                require(finite(nav) and nav > 0 and row.get('nav_date') == day and row.get('valuation_basis') == BASIS
                        and row.get('nav_source_id') == ('official_sse_nav' if code.startswith('5') else 'official_szse_nav'),
                        'Invalid same-day NAV or source')
                estimate = row.get(AMOUNT)
                if delta is None:
                    require(estimate is None, 'NAV amount without a share delta')
                else:
                    computed = (Decimal(delta) * Decimal(str(nav))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                    require(finite(estimate) and Decimal(str(estimate)) == computed, 'Incorrect row NAV estimate')
            if code in historical:
                preserve_fields(historical[code], row, ('shares', 'previous_date', 'previous_shares', 'delta_shares',
                                                        'unit_nav', 'nav_date', 'nav_source_id', 'nav_source_sha256', AMOUNT))
        group_check(block['core_summary'], {code: rows[code] for code in core})
        group_check(block['all_summary'], rows)
        block_baskets = {basket['name']: basket for basket in block['baskets']}
        require(len(block['baskets']) == len(baskets) and block_baskets.keys() == baskets.keys(), 'Missing dated basket')
        for name, codes in baskets.items():
            require(set(block_baskets[name]['codes']) == codes, 'Incorrect dated basket membership')
            group_check(block_baskets[name], {code: rows[code] for code in codes})
        prior_rows = rows
    latest = blocks[days[-1]]
    require(latest['all_summary']['shares_coverage'] == 37, 'Latest archive lacks its full 37 shares')
    return latest['core_summary']['nav_estimate_coverage']


def share_history(data, daily, baseline=None):
    schema.valid(data, schema.LONG, LONG)
    coverage = data['coverage']
    stats = ordered(data['daily_stats'])
    require(len(stats) >= 260 and len(stats) == coverage['days'] and all(iso_day(day) for day in stats)
            and next(iter(stats)) == coverage['from'] and next(reversed(stats)) == coverage['to'] ==
            data['source_date'] == daily['latest_data_date'] and coverage['expected_funds'] == 37,
            'Long share history is incomplete or a different date')
    daily_by_date = {block['date']: block for block in daily['daily']}
    daily_rows = {day: {row['code']: row for row in block['rows']} for day, block in daily_by_date.items()}
    for day, block in daily_by_date.items():
        require(day in stats, 'Missing daily date in long share history')
        expected = block['core_summary']
        require(all(stats[day][field] == expected[field] for field in ('expected', 'shares_coverage', 'shares'))
                and stats[day]['delta_coverage'] >= expected['delta_coverage']
                and (expected['delta_shares'] is None or stats[day]['delta_shares'] == expected['delta_shares']),
                'Daily and long share totals disagree')
    funds = {fund['code']: fund for fund in data['fund_comparisons']}
    require(len(funds) == len(data['fund_comparisons']) == 37 and
            funds.keys() == {fund['code'] for fund in daily['catalog']}, 'Incomplete long fund series')
    old_funds = {fund['code']: fund for fund in baseline['fund_comparisons']} if baseline else {}
    old_stats = ordered(baseline['daily_stats']) if baseline else {}
    preserve_window(old_stats, stats)
    retained_dates = stats.keys() & old_stats.keys()
    for code, fund in funds.items():
        series = ordered(fund['rows'])
        require(series.keys() == {day for day in stats if fund['base_date'] and day >= fund['base_date']},
                'Long fund series has missing or unordered dates')
        comparable = [(daily_rows[day][code]['shares'], series[day].get('shares_index'))
                      for day in daily_rows.keys() & series.keys()]
        scaled = [(shares, value) for shares, value in comparable if shares is not None and finite(value)]
        anchors = [(shares, value) for shares, value in scaled if shares > 0 and value > 0]
        if anchors:
            base_shares, base_value = anchors[0]
            require(all(math.isclose(value, shares/base_shares*base_value, rel_tol=1e-12, abs_tol=1e-12)
                        for shares, value in scaled), 'Long fund index disagrees with dated shares')
        old_series = ordered(old_funds[code]['rows']) if code in old_funds else {}
        for day in retained_dates & old_series.keys():
            value = old_series[day].get('shares_index')
            if value is not None:
                require(day in series and finite(series[day].get('shares_index')), 'Known fund index value disappeared')
    if baseline:
        old_baskets = {basket['key']: basket for basket in baseline['baskets']}
        new_baskets = {basket['key']: basket for basket in data['baskets']}
        require(len(new_baskets) == len(data['baskets']) and old_baskets.keys() <= new_baskets.keys(),
                'Missing long-history basket')
        for key, old_basket in old_baskets.items():
            old_totals, new_totals = ordered(old_basket['totals']), ordered(new_baskets[key]['totals'])
            preserve_window(old_totals, new_totals)
            for day in old_totals.keys() & new_totals.keys():
                preserve_fields(old_totals[day], new_totals[day], ('shares',))


def observation_projection(data, baseline=None):
    require(data.get('schema_version') == 'jiudianban.observations.v1' and data.get('mode') == 'public' and
            data.get('public_allowed') is True, 'Not a public observation projection')
    schema.valid(data, schema.OBSERVATIONS, OBSERVATIONS)
    require((data.get('futures') or {}).get('public_allowed') is False, 'Futures detail is outside the public contract')
    signals = (data.get('intraday') or {}).get('signals', [])
    require(len(signals) <= 3 and all(item['level']=='观察到同刻放量' and
                                       len(item['code'])==6 and item['code'].isascii() and item['code'].isdigit()
                                       for item in signals), 'Unexpected public activity signals')
    if not baseline:
        return
    dated = {'intraday': ('as_of', 'core_activity'), 'overview': ('time', 'rising', 'falling', 'unchanged'),
             'daily_volume': ('core_activity', 'baseline_days'), 'margin': ()}
    for name, fields in dated.items():
        old, new = baseline.get(name) or {}, data.get(name) or {}
        old_day, new_day = old.get('date'), new.get('date')
        if iso_day(old_day):
            require(iso_day(new_day) and new_day >= old_day, 'Dated observation regressed')
            if old_day == new_day:
                preserve_fields(old, new, fields)
                for key in ('coverage', 'complete_funds', 'signal_coverage', 'price_coverage'):
                    if old.get(key) is not None:
                        require(new.get(key, -1) >= old[key], 'Dated observation coverage declined')
    old_margin, new_margin = baseline.get('margin') or {}, data.get('margin') or {}
    for field in ('daily', 'changes'):
        old = ordered(old_margin.get(field, []))
        new = ordered(new_margin.get(field, []))
        preserve_window(old, new)
        for day in old.keys() & new.keys():
            preserve_fields(old[day], new[day], ('financing_balance_yuan', 'securities_lending_balance_yuan',
                                                'total_balance_yuan', 'indebted_investors'))
    old_exchange, new_exchange = old_margin.get('exchange') or {}, new_margin.get('exchange') or {}
    if old_exchange.get('complete'):
        require(new_exchange.get('complete') and iso_day(new_exchange.get('date')) and
                new_exchange['date'] >= old_exchange['date'], 'Exchange margin observation regressed')
        old = {(row['date'], row['market']): row for row in old_exchange['history']}
        new = {(row['date'], row['market']): row for row in new_exchange['history']}
        require(len(new) == len(new_exchange['history']), 'Duplicate margin market observation')
        preserve_window(dict(sorted(old.items())), dict(sorted(new.items())))
        for key in old.keys() & new.keys():
            preserve_fields(old[key], new[key], ('financing_balance_yuan', 'securities_lending_balance_yuan',
                                                'total_balance_yuan'))


def monthly_projection(data, baseline=None):
    schema.valid(data, schema.MONTHLY, MONTHLY)
    rows = ordered(data['rows'], 'period')
    require(data['frequency'] == 'monthly' and rows and
            next(iter(rows)) == data['first'] and next(reversed(rows)) == data['last'] and
            all(iso_day(period+'-01') for period in rows), 'Invalid monthly projection')
    if baseline is not None:
        old = ordered(baseline['rows'], 'period')
        require(old.keys() <= rows.keys(), 'Monthly disclosure periods disappeared')
        for period, row in old.items():
            preserve_fields(row, rows[period], ('financing_balance_yuan', 'securities_lending_balance_yuan',
                                                'total_balance_yuan'))
