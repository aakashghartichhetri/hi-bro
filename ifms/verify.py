"""Local release audit; optional independent comparison to current publisher totals.
Run as python -m ifms.verify [--require-live] [--cross-check] [--output report.json].
Cross-check detects upstream revisions too; a mismatch requires review, not automatic correction.
"""
import argparse, json, os, time
from contextlib import closing
from pathlib import Path
from decimal import Decimal, InvalidOperation
import httpx
from .store import reader, DB, meta, now
from .analytics import evidence
from .ingest import soda
from .reconciliation import policy_ok


def cross_check(report):
    checks=[]
    headers={'User-Agent':'iFindMySchool/2.0 release verification'}
    with httpx.Client(timeout=30,headers=headers) as client:
        for p in report['release'].get('traffic_coverage',[]):
            y=p['year']; where=f"crash_date >= '{y}-01-01T00:00:00' AND crash_date < '{p['end_exclusive']}T00:00:00'"
            for dataset,condition,expected in [('h9gi-nx95',where,p['crashes']),('f55k-p6yu',where+" AND upper(person_type) = 'PEDESTRIAN'",p['pedestrian_person_rows'])]:
                try:
                    actual=int(soda(client,dataset,**{'$select':'count(*) as n','$where':condition})[0]['n'])
                    checks.append({'dataset':dataset,'year':y,'release_count':expected,'current_source_count':actual,'passed':expected==actual})
                except Exception as exc:
                    checks.append({'dataset':dataset,'year':y,'passed':False,'error_type':type(exc).__name__})
    return checks

def injury_cross_check(report):
    """Requery source aggregates independently from the streamed records.
    A publisher revision is a failed check, not a reason to adjust local counts.
    """
    checks=[]
    def integer(v):
        if type(v) not in (int,str,float): raise ValueError('Invalid publisher aggregate')
        try: n=Decimal(str(v))
        except InvalidOperation as exc: raise ValueError('Invalid publisher aggregate') from exc
        if not n.is_finite() or n<0 or n!=n.to_integral_value(): raise ValueError('Invalid publisher aggregate')
        return int(n)
    with httpx.Client(timeout=90,headers={'User-Agent':'iFindMySchool/3.7 injury verification'}) as client:
        for row in report['release'].get('traffic_coverage',[]):
            y=row['year']; where=f"crash_date >= '{y}-01-01T00:00:00' AND crash_date < '{row['end_exclusive']}T00:00:00'"
            item={'year':y,'passed':False}
            try:
                crash=soda(client,'h9gi-nx95',**{'$select':'count(*) as n,sum(number_of_pedestrians_injured) as injuries','$where':where})
                if len(crash)!=1: raise ValueError('Unexpected crash aggregate')
                groups=soda(client,'f55k-p6yu',**{'$select':'person_injury,count(*) as n','$where':where+" AND upper(person_type) = 'PEDESTRIAN'",'$group':'person_injury','$limit':1000})
                p=sum(integer(r['n']) for r in groups if str(r.get('person_injury') or '').strip().lower()=='injured')
                c=integer(crash[0]['injuries']); n=integer(crash[0]['n']); total=sum(integer(r['n']) for r in groups)
                item.update(crash_injuries=c,person_injuries=p,release_injuries=row['injured_pedestrians'],crashes=n,pedestrian_rows=total)
                item['passed']=n==row['crashes'] and total==row['pedestrian_person_rows'] and p==c==row['injured_pedestrians']==row['crash_table_reported_pedestrian_injuries']
            except Exception as exc: item['error_type']=type(exc).__name__
            checks.append(item)
    return checks

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--require-live',action='store_true');p.add_argument('--cross-check',action='store_true');p.add_argument('--output',type=Path);a=p.parse_args()
    if not DB.exists(): print('No release database. Run ingestion first.'); return 1
    with closing(reader()) as c: report=evidence(c)
    m=report['release']; gates={'internal_checks':report['checks_passed'],'live_required':not a.require_live or (m['mode']=='live' and bool(m.get('traffic_available')))}
    if a.require_live:
        coverage=m.get('traffic_coverage',[])
        gates['yearly_source_manifests']=bool(coverage) and sorted(x['year'] for x in coverage)==sorted(m.get('years',[])) and all(x.get('unmatched_pedestrian_rows')==0 and all(isinstance(x.get(k),str) and len(x[k])==64 and all(ch in '0123456789abcdef' for ch in x[k]) for k in ('crash_projection_sha256','pedestrian_projection_sha256')) for x in coverage)
        gates.update(report['catalog_quality']['gates'])
        gates['injury_source_reconciliation']=policy_ok(m)
    if a.cross_check:
        report['publisher_cross_checks']=cross_check(report) if m['mode']=='live' and m.get('traffic_available') else []
        gates['publisher_cross_check']=bool(report['publisher_cross_checks']) and all(r['passed'] for r in report['publisher_cross_checks'])
        if m.get('reconciliation_policy') and m.get('traffic_available'):
            report['publisher_injury_cross_checks']=injury_cross_check(report)
            gates['publisher_injury_cross_check']=bool(report['publisher_injury_cross_checks']) and all(r['passed'] for r in report['publisher_injury_cross_checks'])
    report['verification_gates']=gates;report['verified_at']=now(); report['verification_passed']=all(gates.values())
    raw=json.dumps(report,indent=2,ensure_ascii=False);print(raw)
    if a.output: a.output.write_text(raw+'\n',encoding='utf-8')
    return 0 if report['verification_passed'] else 1
if __name__=='__main__': raise SystemExit(main())
