"""Versioned shape of the four public projections.

Based on the approved v1 public Worker contracts and released archives. Lists
have an explicit item contract. Empty-list and null placeholders in the
public contract cannot carry private series.
"""
from decimal import Decimal
import math


def fields(*, text='', counts='', numbers='', flags='', nullable_text='', nullable_counts='', nullable_numbers=''):
    groups = (
        (text, str), (counts, int), (numbers, float), (flags, bool),
        (nullable_text, (str, None)), (nullable_counts, (int, None)), (nullable_numbers, (float, None)),
    )
    return {key: schema for names, schema in groups for key in names.split()}


def valid(value, schema, path):
    if isinstance(schema, dict):
        if type(value) is dict and value.keys() <= schema.keys():
            for key, member in value.items():
                valid(member, schema[key], path+'.'+key)
            return
    elif isinstance(schema, list):
        if type(value) is list and (schema or not value):
            for member in value:
                valid(member, schema[0], path+'[]')
            return
    elif isinstance(schema, tuple):
        if value is None and None in schema:
            return
        if value is not None and len(schema) == 2 and schema[1] is None:
            valid(value, schema[0], path)
            return
    elif schema is float:
        if type(value) is int or type(value) is float and math.isfinite(value) or (
            type(value) is Decimal and value.is_finite()
        ):
            return
    elif schema is str:
        if type(value) is str and len(value) <= 512 and (not value or value.isprintable()):
            return
    elif schema is None:
        if value is None:
            return
    elif type(value) is schema:
        return
    raise ValueError('Outside the approved public projection at '+path)


COVERAGE = fields(text='from to', counts='days expected_funds core_funds basket_count')
SOURCE = fields(text='id name url')
BALANCES = 'financing_balance_yuan securities_lending_balance_yuan total_balance_yuan'
TURNOVER_ROW = fields(text='market date source_id', numbers='turnover_yuan precision_yuan')
TURNOVER_REPORT = {
    **fields(text='date', numbers='total_turnover_yuan total_precision_yuan', flags='complete'),
    'markets': [TURNOVER_ROW],
}
MARKET = {
    'market': {**fields(text='availability'), 'catalog': [], 'history': []},
    'market_brief': ({
        **fields(text='frequency assessment express_permission method'),
        'indices': [fields(text='code name date source_id', numbers='point', nullable_numbers='change_pct')],
    }, None),
    'market_turnover': ({
        **TURNOVER_REPORT,
        **fields(text='market_scope frequency latest_complete_date assessment express_permission method'),
        'history': [TURNOVER_REPORT],
        'sources': [{**SOURCE, **fields(text='navigation unit')}],
    }, None),
}
SHARES = {
    **fields(counts='expected shares_coverage delta_coverage', nullable_counts='shares delta_shares'),
    'missing_shares': [str], 'missing_delta': [str],
}
SUMMARY = {
    **SHARES,
    **fields(text='quality valuation_basis', counts='rising falling unchanged nav_coverage nav_estimate_coverage',
             nullable_text='nav_date', nullable_numbers='nav_estimated_share_change_yuan'),
}
BASKET = {**fields(text='name'), 'codes': [str]}
DAILY = {
    **MARKET,
    **fields(text='schema_version mode timezone frequency share_scope generated_at latest_data_date '
                  'quarter_note method nav_method valuation_basis',
             nullable_text='source_snapshot_at nav_observed_at nav_state', flags='public_allowed'),
    'coverage': COVERAGE,
    'calendar': {**fields(text='basis', nullable_text='previous_for_first'), 'dates': [str]},
    'catalog': [fields(text='code name basket exchange', flags='core')],
    'baskets': [BASKET],
    'share_index': {
        **fields(text='pool unit method', counts='base_value expected_funds', nullable_text='base_date'),
        'points': [fields(text='date', counts='coverage', nullable_counts='total_shares', nullable_numbers='index')],
    },
    'daily': [{
        **fields(text='date', nullable_text='previous_date'),
        'rows': [{
            **fields(text='code date share_scope quality nav_quality valuation_basis',
                     flags='continuous line_break_before', nullable_counts='shares previous_shares delta_shares',
                     nullable_text='previous_date share_source_id nav_date nav_observed_at nav_source_id nav_source_sha256',
                     nullable_numbers='unit_nav nav_estimated_share_change_yuan'),
            'issues': [str],
        }],
        'core_summary': SUMMARY, 'all_summary': SUMMARY, 'baskets': [{**BASKET, **SUMMARY}],
    }],
    'cost_simulation': None,
    'sources': [{**SOURCE, **fields(text='permission scope'), 'fields': [str]}],
    'modules': fields(text='daily_shares share_index market_quotes legacy_research cost_simulation nav_estimate'),
    'permissions': fields(text='basis express_market_permission fund_disclosures nav_disclosures trading_information_publication',
                          flags='historical_quote_sequences_exported limited_eod_index_facts_exported'),
}

PERIOD = fields(text='period from to end_status', counts='days coverage expected', flags='period_start_available',
                nullable_counts='last_shares end_shares delta_shares')
LONG = {
    **fields(text='source_date source_generated_at'),
    'coverage': COVERAGE,
    'daily_stats': [{**fields(text='date'), **SHARES}],
    'window_flows': [{
        **fields(text='key label from to', counts='days', flags='complete', nullable_counts='delta_shares'),
        'baskets': [fields(text='name', counts='delta_shares')], 'funds': [fields(text='code', counts='delta_shares')],
    }],
    'fund_comparisons': [{
        **fields(text='code name', nullable_text='base_date'),
        'rows': [fields(text='date', flags='line_break_before', nullable_numbers='shares_index')],
    }],
    'baskets': [{
        **BASKET, **fields(text='key'), 'comparisons': [], 'month': [PERIOD], 'year': [PERIOD],
        'totals': [fields(text='date', counts='coverage expected', flags='line_break_before', nullable_counts='shares')],
    }],
}

DAILY_MARGIN = fields(
    text='date source_id market_scope observed_at', counts='indebted_investors', numbers=BALANCES,
    nullable_text='change_observation_base_date prior_trading_date',
    nullable_numbers='financing_per_indebted_investor_yuan balance_per_indebted_investor_yuan '
                     'financing_change_20d_pct securities_change_20d_pct financing_change_1d_pct securities_change_1d_pct',
)
EXCHANGE_MARGIN = fields(text='market source_id source_url date_basis observed_at', nullable_text='date',
                         numbers=BALANCES+' financing_buy_yuan precision_yuan')
OBSERVATIONS = {
    **fields(text='schema_version mode timezone', flags='public_allowed', nullable_text='source_generated_at'),
    'intraday': {
        **fields(text='quality scope', nullable_text='date observed_at as_of latest_time core_activity',
                 counts='expected_funds coverage complete_funds regular_minutes reference_baseline_required signal_coverage'),
        'baseline_dates': [str], 'signals': [fields(text='code level')], 'points': [], 'funds': [],
    },
    'overview': fields(text='scope', nullable_text='date time', counts='expected price_coverage',
                       nullable_counts='rising falling unchanged'),
    'daily_volume': fields(text='scope', nullable_text='date core_activity', nullable_counts='baseline_days'),
    'market_forecast': {**fields(text='scope quality'), 'actual_yuan': None, 'forecast_yuan': None},
    'margin': {
        **fields(text='scope source_id source_url', nullable_text='date'),
        'daily': [DAILY_MARGIN],
        'changes': [{
            **DAILY_MARGIN,
            **fields(text='change_status', flags='line_break_before', nullable_text='previous_observation_date change_base_date',
                     nullable_counts='investors', nullable_numbers='financing_balance securities_balance financing_change_yuan '
                                      'securities_change_yuan financing_change_pct securities_change_pct'),
        }],
        'year_end_samples': [fields(
            text='date scope coverage source_id', counts='year reporting_precision_yuan', numbers=BALANCES,
            nullable_counts='indebted_investors',
            nullable_numbers='balance_per_indebted_investor_yuan financing_per_indebted_investor_yuan '
                             'financing_yoy_pct securities_yoy_pct total_yoy_pct',
        )],
        'exchange': {
            **fields(text='scope', nullable_text='date', flags='complete'),
            'markets': [EXCHANGE_MARGIN], 'history': [EXCHANGE_MARGIN],
            'combined': (fields(numbers=BALANCES+' financing_buy_yuan'), None),
        },
    },
    'futures': fields(text='quality official_url source', flags='public_allowed'),
    'etf_analysis': (LONG, None),
    'sources': [SOURCE],
}
MONTHLY = {
    **fields(text='first last frequency scope source_id source_url'),
    'rows': [fields(text='period quality', counts=BALANCES, nullable_counts='component_residual_yuan')],
}
