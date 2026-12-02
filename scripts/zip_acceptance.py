"""Exhaustive ZIP/API consistency and optional independent publisher grouped counts.
Reference school addresses are review checks, never ingested into the database.
"""

if not __debug__:
    raise SystemExit('Acceptance checks require Python assertions; unset PYTHONOPTIMIZE and do not use python -O.')

import argparse,csv,io,json,sys
from collections import defaultdict,Counter
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ifms.store import zipcode
from ifms.ingest import soda
METRICS=('crashes','ped_crashes','ped_injured','known_age','child_injured','youth_injured')

def audit(c,require_live=False,publisher=False):
    checks=[]
    def get(path,**params):
        r=c.get(path,params=params);r.raise_for_status();return r
    def check(name,ok,**detail):checks.append({'check':name,'passed':bool(ok),**detail})
    ready=get('/api/v1/ready').json();e=get('/api/v1/evidence').json();m=e['release'];rid=m['release_id']
    check('mode',ready['mode']==('live' if require_live else 'demo') and m['mode']==ready['mode'])
    check('aggregate audit',e['checks_passed'])
    def read(path,**params):
        r=get(path,**params).json()
        if 'release' in r and r['release']['release_id']!=rid:raise ValueError('Release changed during audit; rerun against a stable snapshot')
        return r
    def schools(**params):
        rows=[];page=1
        while True:
            r=read('/api/v1/schools',page=page,limit=100,**params);rows.extend(r['items'])
            if len(rows)>=r['total']:break
            if not r['items']:raise ValueError('Incomplete pagination')
            page+=1
        if len(rows)!=r['total'] or len({x['id'] for x in rows})!=len(rows):raise ValueError('Duplicate or missing school records')
        return rows
    catalog=schools();byzip=defaultdict(set);byid={s['id']:s for s in catalog}
    for s in catalog:
        if s['zip']:byzip[s['zip']].add(s['id'])
    check('catalog count',len(catalog)==m['school_count'],schools=len(catalog))
    exports=defaultdict(dict)
    for year in m['years']:
        for r in csv.DictReader(io.StringIO(get('/api/v1/evidence.csv',year=year).text)):
            if r['release_id']!=rid:raise ValueError('Release changed during export')
            if r['scope']=='zip':
                if year in exports[r['entity']]:raise ValueError('Duplicate ZIP year in export')
                exports[r['entity']][year]=tuple(int(r[k]) for k in METRICS)
    all_zips=sorted(set(byzip)|set(exports));issues=[]
    for z in all_zips:
        got={s['id'] for s in schools(zip=z)}
        r=read('/api/v1/areas/'+z+'/metrics')['items'];actual={x['year']:tuple(x[k] for k in METRICS) for x in r}
        if got!=byzip[z] or actual!=exports[z] or len(actual)!=len(r):issues.append(z)
    check('every ZIP filter and aggregate export',not issues,zips=len(all_zips),school_zips=sum(bool(v) for v in byzip.values()),mismatches=issues)
    empty=next((f'{i:05d}' for i in range(100000) if f'{i:05d}' not in all_zips),'00000')
    check('empty ZIP not fabricated',not schools(zip=empty) and not read('/api/v1/areas/'+empty+'/metrics')['items'],zip=empty)
    for invalid in ['abcde','1234','１２３４５']:
        check('invalid ZIP '+invalid,c.get('/api/v1/schools',params={'zip':invalid}).status_code==422 and c.get('/api/v1/areas/'+invalid+'/metrics').status_code==422)
    if require_live:
        for ref in json.loads((ROOT/'docs/ZIP-REFERENCE.json').read_text()):
            row=byid.get(ref['dbn']);check('published school ZIP '+ref['dbn'],bool(row and row['zip']==ref['zip'] and row['borough']==ref['borough']),expected=ref['zip'],actual=row['zip'] if row else None,source=ref['url'])
    if publisher:
        if not require_live:raise ValueError('Publisher checks require live mode')
        with httpx.Client(timeout=90) as src:
            for coverage in m.get('traffic_coverage',[]):
                y=coverage['year'];where=f"crash_date >= '{y}-01-01T00:00:00' AND crash_date < '{coverage['end_exclusive']}T00:00:00'"
                rows=soda(src,'h9gi-nx95',**{'$select':'zip_code,count(*) as n','$where':where,'$group':'zip_code','$limit':50000})
                totals=Counter();missing=0
                for r in rows:
                    z=zipcode(r.get('zip_code'));n=int(r['n'])
                    if z:totals[z]+=n
                    else:missing+=n
                expected={z:vals[y][0] for z,vals in exports.items() if y in vals}
                check('publisher grouped ZIP counts '+str(y),dict(totals)==expected and missing==coverage['missing_zip_crashes'] and sum(totals.values())+missing==coverage['crashes'],groups=len(rows),mismatches=sorted(z for z in set(totals)|set(expected) if totals[z]!=expected.get(z,0)),missing_zip=missing)
    return {'release_id':rid,'mode':m['mode'],'publisher_checked':publisher,'checks':checks,'passed':all(x['passed'] for x in checks)}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',default='http://127.0.0.1:8000');p.add_argument('--require-live',action='store_true');p.add_argument('--publisher',action='store_true');p.add_argument('--output',type=Path,default=Path('zip-evidence.json'));a=p.parse_args()
    try:
        with httpx.Client(base_url=a.base.rstrip('/'),timeout=30,trust_env=False) as c:report=audit(c,a.require_live,a.publisher)
    except Exception as exc:report={'passed':False,'error':str(exc)}
    raw=json.dumps(report,indent=2,ensure_ascii=False);a.output.write_text(raw+'\n');print(raw);return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
