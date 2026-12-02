"""Read-only catalog preflight. On failure, capture the source inputs locally."""
import argparse,json,sys,tempfile,logging,zipfile,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from ifms import ingest,store
from contextlib import closing

def run(output, *, capture_on_failure=True):
    output=Path(output)
    headers={'User-Agent':'iFindMySchool/3.5 catalog validation'}
    report={'passed':False}; captured={}
    with tempfile.TemporaryDirectory() as td,closing(store.init(Path(td)/'candidate.sqlite')) as c,httpx.Client(timeout=90,follow_redirects=True,headers=headers) as client:
        try:
            n,label=ingest.load_directory(c,client,capture=captured.__setitem__);report.update(passed=True,school_count=n,directory=label,by_borough=dict(c.execute('SELECT borough,count(*) FROM schools GROUP BY borough')))
        except Exception as exc:
            report['error']=str(exc)
            logging.exception('Catalog preflight failed; live database untouched')
        report['provenance']={r[0]:json.loads(r[1]) for r in c.execute('SELECT source,details FROM provenance')}
    if 'catalog-coverage.json' in captured:report['coverage']=json.loads(captured['catalog-coverage.json'])
    postal=report['provenance'].get('school_postal',{})
    if postal:report['postal_join_summary']={k:postal[k] for k in ('postal_dbn_matches','zip_filled','building_matches','building_unconfirmed','reason_counts') if k in postal}
    output.parent.mkdir(parents=True,exist_ok=True)
    if not report['passed'] and capture_on_failure and captured:
        # Local troubleshooting bundle. Never include the original LCGMS
        # report, credentials, person records or the live database.
        target=output.parent/'catalog-join-evidence.zip'
        report['diagnostic_bundle']=str(target)
        report['diagnostic_note']='Local public school source snapshots and rejection reasons only. Review the bundle before sharing; admissions files may contain public contact fields.'
        with tempfile.NamedTemporaryFile(dir=target.parent,suffix='.tmp',delete=False) as f: tmp=Path(f.name)
        try:
            with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED) as z:
                for name,data in captured.items():z.writestr(name,data)
                z.writestr('catalog-preflight.json',json.dumps(report,indent=2))
            os.replace(tmp,target)
        finally:tmp.unlink(missing_ok=True)
    output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps({k:v for k,v in report.items() if k!='provenance'},indent=2));return 0 if report['passed'] else 1
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,default=Path('catalog-preflight.json'));p.add_argument('--no-capture',action='store_true',help='Do not save source inputs on failure');a=p.parse_args();raise SystemExit(run(a.output,capture_on_failure=not a.no_capture))
