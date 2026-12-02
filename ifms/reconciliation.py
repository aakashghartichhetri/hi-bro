"""Publication policy: retry a disagreeing year; never publish its aggregates.

A partial research release is allowed only when three or more complete,
reconciled calendar years remain. Missing periods are recorded, not zero-filled.
No tolerance, estimate or fabricated correction is applied to injury counts.
"""
import json
from datetime import date
from pathlib import Path

POLICY = 'exact-injury-reconciliation-v1'
ATTEMPTS = 2
MIN_COMPLETE_IF_WITHHELD = 3


def complete(row):
    return row['end_exclusive'] == f"{row['year']+1}-01-01"


def reconciled(row):
    p, c, d = (row.get(k) for k in ('injured_pedestrians','crash_table_reported_pedestrian_injuries','person_minus_crash_injury_count'))
    return all(type(v) is int and v >= 0 for v in (p,c)) and type(d) is int and d == p-c == 0 and row.get('unmatched_pedestrian_rows') == 0


def acquire_year(c, client, year, end, rollup, log):
    """Roll back all candidate rows for each failed attempt, not other years."""
    attempts = []
    for i in range(1, ATTEMPTS+1):
        c.execute('SAVEPOINT ifms_year')
        try:
            row = rollup(c, client, year, end)
            if row['year'] != year or row['end_exclusive'] != end:
                raise ValueError('Unexpected reporting interval in rollup')
            p, q, d = (row.get(k) for k in ('injured_pedestrians','crash_table_reported_pedestrian_injuries','person_minus_crash_injury_count'))
            if not all(type(v) is int and v >= 0 for v in (p,q)) or type(d) is not int or d != p-q or row.get('unmatched_pedestrian_rows') != 0:
                raise ValueError('Invalid injury reconciliation manifest')
            attempts.append({'attempt':i, **row})
            if reconciled(row):
                c.execute('RELEASE ifms_year')
                return row, {'year':year,'end_exclusive':end,'state':'reconciled','attempts':attempts}
            log.warning('%s attempt %s: person injuries=%s, crash injuries=%s, delta=%+d; not publishing these rows',year,i,p,q,d)
            c.execute('ROLLBACK TO ifms_year'); c.execute('RELEASE ifms_year')
        except BaseException:
            c.execute('ROLLBACK TO ifms_year'); c.execute('RELEASE ifms_year')
            raise
    return None, {'year':year,'end_exclusive':end,'state':'withheld','attempts':attempts,'reason':'Publisher injury totals disagree after bounded reacquisition; entire period withheld from analytics.'}


def policy_ok(release):
    """Fail closed for inconsistent or manipulated coverage metadata."""
    coverage = release.get('traffic_coverage', [])
    years = release.get('years', [])
    withheld = release.get('withheld_traffic_periods', [])
    if not isinstance(coverage,list) or not isinstance(years,list) or not isinstance(withheld,list): return False
    try:
        if not coverage or years != sorted({r['year'] for r in coverage}) or len(years)!=len(coverage) or not all(reconciled(r) for r in coverage): return False
        if release.get('reconciliation_policy') is None:
            return not withheld
        if release.get('reconciliation_policy') != POLICY: return False
        requested = release['requested_traffic_years']
        wyears = [r['year'] for r in withheld]
        if not requested or requested != list(range(requested[0],requested[-1]+1)) or set(requested) != set(years)|set(wyears) or set(years)&set(wyears) or len(wyears)!=len(set(wyears)): return False
        if withheld and sum(complete(r) for r in coverage)<MIN_COMPLETE_IF_WITHHELD: return False
        for item in withheld:
            attempts = item['attempts']
            if item['state']!='withheld' or len(attempts)!=ATTEMPTS: return False
            for i,a in enumerate(attempts,1):
                p,q,d = (a[k] for k in ('injured_pedestrians','crash_table_reported_pedestrian_injuries','person_minus_crash_injury_count'))
                if a['attempt']!=i or a['year']!=item['year'] or a['end_exclusive']!=item['end_exclusive'] or not all(type(v) is int and v>=0 for v in (p,q)) or type(d) is not int or d!=p-q or d==0 or a.get('unmatched_pedestrian_rows')!=0: return False
        for r in [*coverage,*withheld]:
            end=date.fromisoformat(r['end_exclusive']); y=r['year']
            if not date(y,1,1)<end<=date(y+1,1,1): return False
        return True
    except (TypeError,ValueError,KeyError,AttributeError): return False


def save_report(directory, events, state):
    path=Path(directory)/'traffic-reconciliation.json'
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps({'policy':POLICY,'state':state,'periods':events},indent=2)+'\n',encoding='utf-8')
    tmp.replace(path)
