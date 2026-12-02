"""Actual postal snapshot HTTP stress test, isolated from live data.
All 1,901 DBNs and 174 ZIPs from the supplied postal report, NOT an
admissions catalog or live collision database. No fabricated traffic metrics.
"""
import argparse, collections, concurrent.futures, json, os, socket, statistics, subprocess, sys, tempfile, time
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def seed(path):
    from ifms import school_postal, store
    from contextlib import closing
    idx,report=school_postal.load(ROOT/'source-data/lcgms.csv')
    with closing(store.init(path)) as c:
        for dbn,vals in idx.items():
            if len(vals)!=1:raise ValueError('Ambiguous postal snapshot')
            z,addr,b=next(iter(vals))
            c.execute('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(dbn,'POSTAL TEST RECORD',store.BOROUGHS[dbn[2]],z,dbn[:2],'',addr,None,None,None,None,''))
        store.setmeta(c,mode='demo',release_id='postal-test-only',school_count=len(idx));c.commit()
    return idx

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path);p.add_argument('--seed',type=Path,help=argparse.SUPPRESS);a=p.parse_args()
    if a.seed:seed(a.seed);return
    from ifms.school_postal import load
    idx,_=load(ROOT/'source-data/lcgms.csv'); byzip=collections.defaultdict(set)
    for dbn,vals in idx.items():byzip[next(iter(vals))[0]].add(dbn)
    with tempfile.TemporaryDirectory(prefix='ifms-postal-test-') as tmp:
        env={k:v for k,v in os.environ.items() if not k.startswith('IFMS_') and k!='SOCRATA_APP_TOKEN'};env.update(IFMS_DATA_DIR=tmp,IFMS_REQUIRE_LIVE='0',IFMS_AUTO_REFRESH='0')
        subprocess.run([sys.executable,__file__,'--seed',str(Path(tmp)/'release.sqlite')],cwd=ROOT,env=env,check=True)
        with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        server=subprocess.Popen([sys.executable,'-m','uvicorn','ifms.app:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=f'http://127.0.0.1:{port}',trust_env=False,timeout=20) as c:
                for _ in range(60):
                    if server.poll() is not None:raise RuntimeError('server exited')
                    try:
                        if c.get('/api/v1/ready').status_code==200:break
                    except httpx.HTTPError:pass
                    time.sleep(.25)
                else:raise RuntimeError('server not ready')
                def query(z):
                    begin=time.perf_counter();seen=set();page=1
                    while True:
                        r=c.get('/api/v1/schools',params={'zip':z,'page':page,'limit':100});r.raise_for_status();d=r.json()
                        if d['total']!=len(byzip[z]) or any(row['zip']!=z for row in d['items']):raise ValueError('ZIP mismatch '+z)
                        seen.update(row['id'] for row in d['items'])
                        if len(seen)==len(byzip[z]):break
                        if not d['items']:raise ValueError('Incomplete ZIP '+z)
                        page+=1
                    if seen!=byzip[z]:raise ValueError('DBN mismatch '+z)
                    return 1000*(time.perf_counter()-begin)
                zips=sorted(byzip);seq=[query(z) for z in zips];batch=(zips*3)[:500]
                with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:parallel=list(pool.map(query,batch))
                assert c.get('/api/v1/schools',params={'zip':'abcde'}).status_code==422
                empty=next(f'{i:05d}' for i in range(100000) if f'{i:05d}' not in byzip);assert c.get('/api/v1/schools',params={'zip':empty}).json()['total']==0
                result={'passed':True,'source':'actual operator-uploaded postal snapshot (postal-only isolated test database, not live elementary roster)','dbns':len(idx),'distinct_zips':len(zips),'sequential_zip_queries':len(seq),'concurrent_zip_queries':len(parallel),'workers':16,'median_sequential_ms':round(statistics.median(seq),2),'p95_sequential_ms':round(sorted(seq)[(95*len(seq)+99)//100-1],2),'median_concurrent_ms':round(statistics.median(parallel),2),'p95_concurrent_ms':round(sorted(parallel)[(95*len(parallel)+99)//100-1],2),'limitation':'Local HTTP ZIP searches only; no traffic, proximity, full browser or production load claim.'}
                print(json.dumps(result,indent=2))
                if a.output:a.output.write_text(json.dumps(result,indent=2)+'\n')
        finally:
            server.terminate()
            try:server.wait(timeout=10)
            except subprocess.TimeoutExpired:server.kill();server.wait()
if __name__=='__main__':main()
