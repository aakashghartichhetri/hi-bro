"""Check a running demo or live application via actual HTTP. Prints measured latency, not a load-test SLA."""

if not __debug__:
    raise SystemExit('Acceptance checks require Python assertions; unset PYTHONOPTIMIZE and do not use python -O.')

import argparse, time, statistics, csv, io
from concurrent.futures import ThreadPoolExecutor
import httpx
p=argparse.ArgumentParser();p.add_argument('--base',default='http://127.0.0.1:8000');p.add_argument('--require-live',action='store_true');p.add_argument('--requests',type=int,default=50);p.add_argument('--concurrent',type=int,default=0,help='Additional parallel search requests (8 workers, max 1000)');a=p.parse_args()
if not 0<=a.concurrent<=1000: p.error('--concurrent must be between 0 and 1000')
with httpx.Client(base_url=a.base.rstrip('/'),timeout=30,trust_env=False) as c:
    def get(path):
        r=c.get(path);r.raise_for_status();return r
    assert get('/api/v1/health').json()['status']=='ok'
    ready=get('/api/v1/ready').json();report=get('/api/v1/evidence').json();release=report['release'];assert report['checks_passed']
    if a.require_live: assert ready['mode']=='live' and release['traffic_available'], 'Real data required; directory-only/demo not accepted'
    else: assert ready['mode']=='demo','Use --require-live for a real release'
    catalog=get('/api/v1/schools?limit=4').json();assert catalog['total']==release['school_count'] and len(catalog['items'])>=2
    ids=[s['id'] for s in catalog['items']];s=catalog['items'][0];assert get('/api/v1/schools?q='+s['id']).json()['total']>=1
    profile=get('/api/v1/schools/'+ids[0]).json();assert profile['school']['id']==ids[0]
    assert len(get('/api/v1/compare?ids='+','.join(ids)).json()['items'])==len(ids)
    get('/api/v1/map/schools');get('/api/v1/sources');get('/api/v1/research');get('/api/v1/status')
    for route in ['/','/schools','/schools/'+ids[0],'/map','/compare','/research','/methodology','/status','/about','/static/app.js','/static/styles.css']:assert get(route).content
    for route in ['/api/v1/schools?limit=101','/api/v1/schools/'+ids[0]+'?radius=99','/api/v1/compare?ids='+ids[0]]: assert c.get(route).status_code==422
    assert c.get('/api/v1/persons').status_code==404
    for year in release['years']:
        rows=list(csv.DictReader(io.StringIO(get(f'/api/v1/evidence.csv?year={year}').text))); assert rows and all(r['release_id']==release['release_id'] and r['mode']==release['mode'] for r in rows)
    times=[]
    for i in range(max(1,a.requests)):
        start=time.perf_counter(); get('/api/v1/schools?q='+s['id']);times.append((time.perf_counter()-start)*1000)
    print(f"HTTP smoke passed · {release['mode']} · {catalog['total']} schools · {len(report['checks'])} audit checks")
    print(f'Sequential search latency: n={len(times)}, median={statistics.median(times):.2f} ms, p95={sorted(times)[max(0, (95*len(times)+99)//100-1)]:.2f} ms (local run only; not a production SLA).')

    if a.concurrent:
        def search(_):
            begin=time.perf_counter()
            result=get('/api/v1/schools?q='+s['id']).json()
            assert any(x['id']==s['id'] for x in result['items'])
            return (time.perf_counter()-begin)*1000
        begin=time.perf_counter()
        with ThreadPoolExecutor(max_workers=8) as pool:
            latencies=list(pool.map(search,range(a.concurrent)))
        elapsed=time.perf_counter()-begin
        print(f'Concurrent search passed: {len(latencies)} requests, 8 workers, {elapsed:.2f}s total, median={statistics.median(latencies):.2f} ms, p95={sorted(latencies)[(95*len(latencies)+99)//100-1]:.2f} ms (local run only).')
