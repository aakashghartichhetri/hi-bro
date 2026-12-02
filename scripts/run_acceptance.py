"""Isolated disposable local acceptance runner; never writes to the live database."""

if not __debug__:
    raise SystemExit('Acceptance checks require Python assertions; unset PYTHONOPTIMIZE and do not use python -O.')

import argparse,os,sys,tempfile,subprocess,time,socket
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--browser',action='store_true');p.add_argument('--concurrent',type=int,default=100);a=p.parse_args()
with tempfile.TemporaryDirectory() as tmp:
    env={k:v for k,v in os.environ.items() if (not k.startswith('IFMS_') and k!='SOCRATA_APP_TOKEN') or k=='IFMS_CHROMIUM'}
    env.update(IFMS_DATA_DIR=tmp,IFMS_REQUIRE_LIVE='0',IFMS_AUTO_REFRESH='0')
    subprocess.run([sys.executable,'-m','ifms.ingest','--demo'],cwd=ROOT,env=env,check=True)
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    server=subprocess.Popen([sys.executable,'-m','uvicorn','ifms.app:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(trust_env=False,timeout=2) as client:
            for _ in range(60):
                if server.poll() is not None:raise RuntimeError('Server exited before readiness')
                try:
                    if client.get(base+'/api/v1/ready').status_code==200:break
                except httpx.HTTPError:pass
                time.sleep(.25)
            else:raise RuntimeError('Server not ready')
        with httpx.Client(base_url=base,timeout=10,trust_env=False) as c:
            for metric in ('ped_crashes','ped_injured','child_injured'):
                response=c.get('/api/v1/issues/traffic',params={'metric':metric});response.raise_for_status();issues=response.json()
                assert issues['mode']=='demo' and issues['items'] and issues['metric']==metric
                assert issues['items']==sorted(issues['items'],key=lambda x:(-x[metric],x['entity']))
            assert c.get('/api/v1/issues/traffic?year=2099').status_code==422
            print('Community issue explorer HTTP acceptance passed.',flush=True)
        subprocess.run([sys.executable,'scripts/smoke.py','--base',base,'--concurrent',str(a.concurrent)],cwd=ROOT,env=env,check=True)
        subprocess.run([sys.executable,'scripts/zip_acceptance.py','--base',base,'--output',str(Path(tmp)/'zip-evidence.json')],cwd=ROOT,env=env,check=True)
        subprocess.run([sys.executable,'scripts/ranking_acceptance.py','--base',base,'--zip','10002','--grade','5'],cwd=ROOT,env=env,check=True)
        subprocess.run([sys.executable,'scripts/education_acceptance.py','--base',base],cwd=ROOT,env=env,check=True)
        subprocess.run([sys.executable,'scripts/decision_acceptance.py','--base',base],cwd=ROOT,env=env,check=True)
        if a.browser:subprocess.run([sys.executable,'scripts/browser_check.py','--base',base],cwd=ROOT,env=env,check=True)
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait()
