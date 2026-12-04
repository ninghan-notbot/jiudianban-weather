"""Scope approved public dates to the verified session and actual Shanghai clock."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from collection_windows import SHANGHAI
from public_receipts import clock, day


DATE_FIELDS = frozenset('''
    date from to latest_data_date previous_for_first previous_date nav_date base_date source_date
    latest_complete_date change_observation_base_date prior_trading_date previous_observation_date change_base_date
'''.split())
DATE_LISTS = {'dates','baseline_dates'}
CLOCK_FIELDS = frozenset('generated_at source_snapshot_at source_generated_at nav_observed_at observed_at as_of'.split())


@dataclass(frozen=True)
class Bounds:
    target: str
    closed: str
    wall_session: str
    now: datetime

    def check(self, data, projection):
        if projection=='monthly':
            last_month=(self.now.astimezone(SHANGHAI).date().replace(day=1)-timedelta(days=1)).isoformat()[:7]
        else:
            last_month=None

        def fail(path):
            raise ValueError('Date outside the public projection window at '+path)

        def visit(value,path,cap,key=None):
            if value is None:
                return
            if isinstance(value,dict):
                for field,member in value.items():
                    section_cap=cap
                    if not path and projection=='daily' and field in ('market_turnover','market_brief'):
                        section_cap=self.closed
                    if not path and projection=='observations':
                        if field in ('intraday','overview'):
                            section_cap=self.wall_session
                        elif field=='etf_analysis':
                            section_cap=self.target
                    visit(member,path+'.'+field,section_cap,field)
            elif isinstance(value,list):
                for member in value:
                    visit(member,path+'[]',cap,key)
            elif key in DATE_FIELDS or key in DATE_LISTS:
                if not day(value) or value>cap:
                    fail(path)
            elif key in CLOCK_FIELDS:
                if not clock(value) or datetime.fromisoformat(value)>self.now:
                    fail(path)
            elif key=='year' and (type(value) is not int or not 1<=value<=int(cap[:4])):
                fail(path)
            elif key in ('period','first','last'):
                if projection=='monthly':
                    if not isinstance(value,str) or not day(value+'-01') or value>last_month:
                        fail(path)
                elif key=='period':
                    if (not isinstance(value,str) or len(value) not in (4,7) or
                            not day(value+('-01-01' if len(value)==4 else '-01')) or value>cap[:len(value)]):
                        fail(path)

        visit(data,'',self.closed if projection=='observations' else self.target)
