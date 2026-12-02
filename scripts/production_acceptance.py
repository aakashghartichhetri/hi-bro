"""Run all live HTTP, ZIP/publisher and browser checks against your own deployment.
Keep refresh disabled for the duration. No publication or database writes.
"""

if not __debug__:
    raise SystemExit('Acceptance checks require Python assertions; unset PYTHONOPTIMIZE and do not use python -O.')

import argparse,json,subprocess,sys
from pathlib import Path
from urllib.parse import urlsplit
import httpx
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ifms.verify import cross_check, injury_cross_check
from ifms.reconciliation import policy_ok
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',default='http://127.0.0.1:8000');p.add_argument('--output-dir',type=Path,default=Path('production-evidence'));p.add_argument('--require-education',action='store_true',help='Require education checks (the default for market acceptance)');p.add_argument('--traffic-only',action='store_true',help='Explicitly audit a restricted traffic-context pilot, not a full family recommendation launch');p.add_argument('--require-ten',action='store_true',help='Also require ten-indicator coverage');a=p.parse_args()
    if a.traffic_only and (a.require_education or a.require_ten):p.error('--traffic-only cannot be combined with education requirements')
    base=a.base.rstrip('/');u=urlsplit(base)
    if u.scheme!='https' and not (u.scheme=='http' and u.hostname in ('127.0.0.1','localhost','::1')):p.error('Use HTTPS for a remote deployment')
    out=a.output_dir.resolve();out.mkdir(parents=True,exist_ok=True);report={'base':base,'passed':False,'scope':'traffic_context_pilot' if a.traffic_only else ('ten_indicator_family_pilot' if a.require_ten else 'education_family_pilot'),'checks':[]}
    try:
        with httpx.Client(base_url=base,timeout=30,trust_env=False) as c:
            def get(path):r=c.get(path);r.raise_for_status();return r.json()
            ready=get('/api/v1/ready');e=get('/api/v1/evidence');rid=e['release']['release_id'];report['release_id']=rid
            if ready.get('live_only') is not True or ready.get('auto_refresh') is not False:raise ValueError('Production acceptance requires live-only protection and automatic refresh disabled')
            if ready.get('mode')!='live' or e['release']['mode']!='live' or not e['checks_passed'] or not all(e['catalog_quality']['gates'].values()) or not policy_ok(e['release']):raise ValueError('Live catalog/aggregate readiness failed')
            report['withheld_traffic_years']=[x['year'] for x in e['release'].get('withheld_traffic_periods',[])]
            report['publisher_counts']=cross_check(e);report['publisher_injury_counts']=injury_cross_check(e)
            if not all(report[k] and all(x['passed'] for x in report[k]) for k in ('publisher_counts','publisher_injury_counts')):raise ValueError('Publisher source reconciliation changed; refresh and retry')
            for name,args in [('http',['scripts/smoke.py','--base',base,'--require-live','--concurrent','100']),('zip_publisher',['scripts/zip_acceptance.py','--base',base,'--require-live','--publisher','--output',str(out/'zip-evidence.json')]),('ranking',['scripts/ranking_acceptance.py','--base',base,'--zip','11374','--grade','5','--require-live','--min-results','2','--output',str(out/'ranking-evidence.json')]),('decision',['scripts/decision_acceptance.py','--base',base,'--require-live','--output',str(out/'decision-evidence.json')]),('browser',['scripts/browser_check.py','--base',base,'--require-live','--screenshots',str(out/'browser')])]:
                proc=subprocess.run([sys.executable,*args],cwd=ROOT);report['checks'].append({'name':name,'passed':proc.returncode==0,'exit_code':proc.returncode})
                if proc.returncode:raise ValueError(name+' acceptance failed')
            if not a.traffic_only:
                proc=subprocess.run([sys.executable,'scripts/education_acceptance.py','--base',base,'--require-live','--publisher','--output',str(out/'education-evidence.json')]+(['--require-ten'] if a.require_ten else []),cwd=ROOT);report['checks'].append({'name':'education','passed':proc.returncode==0,'exit_code':proc.returncode})
                if proc.returncode:raise ValueError('Education acceptance failed')
                edu_report=json.loads((out/'education-evidence.json').read_text())
                if not edu_report.get('passed') or edu_report.get('release_id')!=rid:raise ValueError('Education acceptance does not match the audited release')
                family=get('/api/v1/schools?zip=11374&grade=5&sort=family_match&limit=100')['ranking']
                if family.get('ranked',0)<2 or len(family.get('weights',{}))<4 or family.get('mode')=='traffic':raise ValueError('Default family search lacks a comparable four-or-more-indicator ranking for ZIP 11374')
                report['family_search']={'zip':'11374','grade':'5','mode':family['mode'],'ranked':family['ranked'],'total':family['total'],'weights':family['weights']}
            end=get('/api/v1/evidence');zip_report=json.loads((out/'zip-evidence.json').read_text())
            ranking_report=json.loads((out/'ranking-evidence.json').read_text());decision_report=json.loads((out/'decision-evidence.json').read_text())
            if not decision_report.get('passed') or decision_report.get('release_id')!=rid:raise ValueError('Decision evidence does not match audited release')
            if not ranking_report.get('passed') or ranking_report.get('release_id')!=rid:raise ValueError('Ranking evidence does not match audited release')
            if end['release']['release_id']!=rid or end['aggregate_sha256']!=e['aggregate_sha256'] or not zip_report.get('passed') or not zip_report.get('publisher_checked') or zip_report.get('release_id')!=rid:raise ValueError('Release changed during acceptance; disable refresh and rerun')
            report['passed']=True
    except Exception as exc:report['error']=str(exc)
    (out/'production-acceptance.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
