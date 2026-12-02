"""Verify the shipped real snapshot and actual HTTP responses without publisher downloads.
This is an offline snapshot audit, not full production acceptance.
"""
if not __debug__:raise SystemExit('Run without Python optimization.')
import argparse,json,os,socket,subprocess,sys,tempfile,time
from pathlib import Path
import httpx
from seed_live import seed,digest
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--browser',action='store_true');p.add_argument('--output',type=Path);a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='ifms-bundled-audit-') as d:
        tmp=Path(d);result=seed(tmp);rid=result['release_id'];before=digest(tmp/'release.sqlite')
        env={k:v for k,v in os.environ.items() if (not k.startswith('IFMS_') and k!='SOCRATA_APP_TOKEN') or k=='IFMS_CHROMIUM'}
        env.update(IFMS_DATA_DIR=d,IFMS_REQUIRE_LIVE='1',IFMS_AUTO_REFRESH='0',IFMS_DIRECTORY_ONLY='0')
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        base=f'http://127.0.0.1:{port}';report={'passed':False,'release_id':rid,'scope':'bundled_live_snapshot','publisher_checked':False,'native_browser_requested':a.browser,'checks':[]}
        server=subprocess.Popen([sys.executable,'-m','uvicorn','ifms.app:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=base,trust_env=False,timeout=5) as c:
                for _ in range(60):
                    if server.poll() is not None:raise RuntimeError('Server exited before readiness')
                    try:
                        ready=c.get('/api/v1/ready');
                        if ready.status_code==200:break
                    except httpx.HTTPError:pass
                    time.sleep(.25)
                else:raise RuntimeError('Server not ready')
                assert ready.json()['live_only'] and not ready.json()['auto_refresh']
                assert c.get('/api/v1/evidence').json()['release']['release_id']==rid
            checks=[('http',['scripts/smoke.py','--concurrent','100']),('zip',['scripts/zip_acceptance.py','--output',str(tmp/'zip.json')]),('ranking',['scripts/ranking_acceptance.py','--zip','11374','--grade','5','--min-results','2','--output',str(tmp/'rank.json')]),('education',['scripts/education_acceptance.py','--output',str(tmp/'edu.json')]),('decision',['scripts/decision_acceptance.py','--output',str(tmp/'decision.json')])]
            if a.browser:checks.append(('native_browser',['scripts/browser_check.py']))
            for name,args in checks:
                proc=subprocess.run([sys.executable,*args,'--base',base,'--require-live'],cwd=ROOT,env=env)
                report['checks'].append({'name':name,'passed':proc.returncode==0})
                if proc.returncode:raise RuntimeError(name+' failed')
            for filename in ('zip','rank','edu','decision'):
                r=json.loads((tmp/(filename+'.json')).read_text());assert r['passed'] and r['release_id']==rid;report[filename]=r
            assert digest(tmp/'release.sqlite')==before
            report['passed']=True
        except Exception as e:report['error']=str(e)
        finally:
            server.terminate()
            try:server.wait(timeout=10)
            except subprocess.TimeoutExpired:server.kill();server.wait()
        print(json.dumps(report,indent=2))
        if a.output:a.output.write_text(json.dumps(report,indent=2)+'\n')
        return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
