#!/usr/bin/env python3
"""Read-only publisher count diagnostic for iFMS v3.6. No database access."""
import argparse
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from collections import Counter
import json
import os
import time
import httpx

BASE = 'https://data.cityofnewyork.us/resource/'

def integer(value):
    # Aggregate counts and sums must be nonnegative integers.
    if isinstance(value, bool) or not str(value).isascii() or not str(value).isdigit():
        raise ValueError('Invalid nonnegative integer returned by publisher')
    return int(value)

def query(client, dataset, params):
    for attempt in range(4):
        try:
            response = client.get(BASE + dataset + '.json', params=params)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
                raise ValueError('Unexpected publisher response')
            return data
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 3:
                raise
            time.sleep(2**attempt)

def audit_year(client, year, end):
    where = f"crash_date >= '{year}-01-01T00:00:00' AND crash_date < '{end}T00:00:00'"
    crashes = query(client, 'h9gi-nx95', {'$select': 'count(*) as n,sum(number_of_pedestrians_injured) as injuries', '$where': where})
    if len(crashes) != 1:
        raise ValueError('Expected exactly one crash aggregate')
    n = integer(crashes[0]['n'])
    if not n:
        raise ValueError('Empty crash period')
    injuries = integer(crashes[0]['injuries'])
    people_where = where + " AND upper(person_type) = 'PEDESTRIAN'"
    groups = query(client, 'f55k-p6yu', {'$select': 'person_injury,count(*) as n', '$where': people_where, '$group': 'person_injury', '$limit': 1000})
    # Match the actual v3.6 injury predicate: strip whitespace and lowercase.
    status = Counter()
    for group in groups:
        label = str(group.get('person_injury') or '').strip().lower() or '(missing)'
        status[label] += integer(group['n'])
    total = sum(status.values())
    direct = query(client, 'f55k-p6yu', {'$select': 'count(*) as n', '$where': people_where})
    if len(direct) != 1 or not total or integer(direct[0]['n']) != total:
        raise ValueError('Pedestrian group counts are incomplete or changed during audit')
    difference = status['injured'] - injuries
    return {'year':year,'end_exclusive':str(end),'crashes':n,'pedestrian_person_rows':total,
            'crash_table_reported_pedestrian_injuries':injuries,'person_table_injured_pedestrians':status['injured'],
            'person_minus_crash_injury_count':difference,'person_injury_status_counts':dict(sorted(status.items())),
            'passed':difference == 0}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--start-year', type=int, default=2022)
    p.add_argument('--end-exclusive', type=date.fromisoformat, default=datetime.now(ZoneInfo("America/New_York")).date())
    p.add_argument('--output', type=Path, default=Path('traffic-reconciliation.json'))
    a = p.parse_args()
    if not 2012 <= a.start_year <= a.end_exclusive.year or a.end_exclusive <= date(a.start_year,1,1):
        p.error('Invalid reporting interval')
    report = {'started_at':datetime.now(timezone.utc).isoformat(), 'checks':[], 'limitations':'Current publisher aggregate counts; not the rejected candidate snapshot, not row-level validation. No local database accessed.'}
    headers = {'User-Agent':'iFindMySchool reconciliation diagnostic'}
    if os.getenv('SOCRATA_APP_TOKEN'):
        headers['X-App-Token'] = os.environ['SOCRATA_APP_TOKEN']
    with httpx.Client(timeout=90,headers=headers,follow_redirects=False) as client:
        for year in range(a.start_year,a.end_exclusive.year+1):
            end = min(date(year+1,1,1),a.end_exclusive)
            if end <= date(year,1,1):
                continue
            try:
                check = audit_year(client,year,end)
                print(f"{year}: crash injuries={check['crash_table_reported_pedestrian_injuries']:,}, person injuries={check['person_table_injured_pedestrians']:,}, difference={check['person_minus_crash_injury_count']:+,}",flush=True)
            except Exception as exc:
                # Do not write request URLs, app tokens or raw records into evidence.
                check = {'year':year,'end_exclusive':str(end),'passed':False,'error_type':type(exc).__name__}
                if isinstance(exc,httpx.HTTPStatusError): check['http_status']=exc.response.status_code
                elif isinstance(exc,ValueError): check['message']=str(exc)
                print(f"{year}: query failed ({check['error_type']})",flush=True)
            report['checks'].append(check)
    report['passed'] = bool(report['checks']) and all(x['passed'] for x in report['checks'])
    report['finished_at'] = datetime.now(timezone.utc).isoformat()
    a.output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(f"{'PASS' if report['passed'] else 'FAIL'}: {a.output}")
    return 0 if report['passed'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
