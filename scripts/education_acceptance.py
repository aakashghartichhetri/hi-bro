"""Audit common-period education coverage and public exports from a running release."""

if not __debug__:
    raise SystemExit('Acceptance checks require Python assertions; unset PYTHONOPTIMIZE and do not use python -O.')

import argparse,csv,io,json,math,sys
from pathlib import Path
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',default='http://127.0.0.1:8000');p.add_argument('--require-live',action='store_true');p.add_argument('--output',type=Path);p.add_argument('--publisher',action='store_true',help='Independently refetch SQR values in the published reporting period');p.add_argument('--require-ten',action='store_true',help='Require at least 80% of schools to have all ten indicators; reviewed optional evidence still requires independent human review');a=p.parse_args()
with httpx.Client(base_url=a.base.rstrip('/'),timeout=60,trust_env=False) as h:
    def get(path,**params):r=h.get('/api/v1'+path,params=params);r.raise_for_status();return r.json()
    report=get('/policy');assert report['mode']==('live' if a.require_live else 'demo');assert report['period'];rid=report['release_id'];total=report['schools'];assert total>=2
    raw=h.get('/api/v1/policy.csv',params={'period':report['period']});raw.raise_for_status();rows=list(csv.DictReader(io.StringIO(raw.text)));ids={r['school_id'] for r in rows};assert len(ids)==total
    assert len({(r['school_id'],r['metric']) for r in rows})==len(rows)==total*len(report['metrics'])
    assert all(r['release_id']==rid and (r['status']=='available')==bool(r['value']) for r in rows)
    for m in report['metrics']:
        subset=[r for r in rows if r['metric']==m['metric'] and r['status']=='available'];assert len(subset)==m['available'];assert all(r['source_url'] for r in subset)
    assert report['four_indicator_complete']>=math.ceil(.8*total),'Less than 80% of schools have all four core indicators; do not claim full coverage.'
    if a.require_ten:assert report.get('family_models',{}).get('family_full',0)>=math.ceil(.8*total),'Ten-indicator coverage below 80%; do not advertise full coverage.'
    z='11374' if a.require_live else '10002';r=get('/schools',zip=z,grade='5',sort='core',limit=100);assert r['release']['release_id']==rid;assert r['total']>=2 and r['ranking']['ranked']>=2,'ZIP lacks two schools with comparable core indicators'
    for s in r['items']:
        score=s['ranking']['score'];components=s['ranking']['components'];assert len(components)==4
        if score is not None:assert all(c['value'] is not None and c.get('source_url') for c in components)
    publisher=None
    if a.publisher:
        assert a.require_live,'Publisher verification only applies to live data'
        from ifms.education_sources import fetch_rows,parse_rows,compare_publication,CORE
        sources=get('/sources');year=int(report['period'][-4:]);details=sources.get('education_year_manifests',{}).get(str(year)) or next(x['details'] for x in sources['items'] if x['id']=='school_quality')
        assert details.get('report_year')==year,'No matching SQR source manifest for selected period'
        defs={k:(v['code'],v['label']) for k,v in details['selected'].items()};assert set(CORE)<=set(defs)
        with httpx.Client(timeout=90,follow_redirects=False) as src:
            fresh=fetch_rows(src,year,details['report_type'],defs)
        records,_=parse_rows(fresh,year,details['report_type'],defs,ids);publisher=compare_publication(rows,records)
        if not publisher['passed']:
            result={'passed':False,'release_id':rid,'publisher':publisher};print(json.dumps(result,indent=2))
            if a.output:a.output.write_text(json.dumps(result,indent=2)+'\n')
            raise SystemExit(1)
    assert get('/policy')['release_id']==rid
    output={'passed':True,'mode':report['mode'],'release_id':rid,'period':report['period'],'schools':total,'four_indicator_complete':report['four_indicator_complete'],'coverage_pct':round(100*report['four_indicator_complete']/total,2),'zip':z,'zip_comparable':r['ranking']['ranked'],'family_model_coverage':report.get('family_models'),'regression_available':report['regression']['available'],'publisher':publisher,'limitation':'Checks release consistency, coverage and optionally SQR publisher values. Reviewed non-SQR and class-size metrics require separate review.'}
    print(json.dumps(output,indent=2))
    if a.output:a.output.write_text(json.dumps(output,indent=2)+'\n')
