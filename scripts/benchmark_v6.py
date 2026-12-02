"""Repeatable v6 cold/warm ranked-search benchmark on 747 synthetic schools.
No network sources, no live database, no performance SLA. Uses the same
published query path and checks every cached response against uncached output.
"""
import argparse, json, os, statistics, sys, tempfile, time
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))

def run():
    with tempfile.TemporaryDirectory(prefix='ifms-v6-benchmark-') as scratch:
        # Before importing application modules, isolate all source configuration.
        for k in list(os.environ):
            if k.startswith('IFMS_') or k=='SOCRATA_APP_TOKEN':os.environ.pop(k)
        os.environ.update(IFMS_DATA_DIR=scratch,IFMS_REQUIRE_LIVE='0',IFMS_AUTO_REFRESH='0')
        from ifms import store, app
        from fastapi.testclient import TestClient
        from random import Random
        rng=Random(42)
        with closing(store.init(store.DB)) as c:
            for i in range(747):
                ident=f'SYN{i:04d}';borough=list(store.BOROUGHS.values())[i%5]
                c.execute('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(ident,f'Synthetic elementary school {i:04d}',borough,f'{10000+i%174:05d}','01','K–5','Illustrative',40.7,-73.9,None,None,'Synthetic benchmark'))
                for key in ['growth_ela','ela_proficiency','math_proficiency','instruction_support','class_size','teacher_safety','cafeteria_clear','attendance_rate','family_trust']:
                    v=rng.randint(15,30) if key=='class_size' else rng.randint(40,99)
                    c.execute('INSERT INTO education VALUES (?,?,?,?,?,?,?)',(ident,key,'2024–2025',v,'demo','https://example.org/','Synthetic benchmark'))
                for yr in [2023,2024,2025]:
                    ped=rng.randint(0,25);c.execute('INSERT INTO traffic VALUES (?,?,?,?,?,?,?,?,?,?)',('school',ident,yr,500,ped+20,ped,ped,ped,ped//5,ped//3))
            store.setmeta(c,mode='demo',release_id='synthetic-v6-benchmark',school_count=747,years=[2023,2024,2025]);c.commit()
        path='/api/v1/schools?sort=family_match&grade=5&limit=24'
        def stats(values):return {'median_ms':round(statistics.median(values),2),'p95_ms':round(sorted(values)[(95*len(values)+99)//100-1],2)}
        with TestClient(app.app) as client:
            os.environ['IFMS_DISABLE_CACHE']='1';baseline=client.get(path);baseline.raise_for_status();assert baseline.json()['ranking']['ranked']==747
            def sample(expected):
                values=[]
                for _ in range(25):
                    start=time.perf_counter();r=client.get(path);values.append((time.perf_counter()-start)*1000);assert r.status_code==200 and r.content==baseline.content and r.headers['x-ifms-cache']==expected
                return stats(values)
            cold=sample('MISS');os.environ.pop('IFMS_DISABLE_CACHE');assert client.get(path).headers['x-ifms-cache']=='MISS';warm=sample('HIT')
            compressed=client.get(path,headers={'Accept-Encoding':'gzip'});plain=client.get(path,headers={'Accept-Encoding':'identity'});assert compressed.content==plain.content
            return {'passed':True,'schools':747,'metrics':'10 controlled synthetic metrics per school, not real academic outcomes','requests_each':25,'cache_disabled':cold,'cache_warm':warm,'median_speedup':round(cold['median_ms']/warm['median_ms'],2),'json_bytes':len(plain.content),'gzip_wire_bytes':int(compressed.headers['content-length']),'same_response':True,'limitation':'In-process ASGI test client, same query repeated; local synthetic benchmark, not hosted load capacity.'}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path);a=p.parse_args();r=run();print(json.dumps(r,indent=2));
    if a.output:a.output.write_text(json.dumps(r,indent=2)+'\n')
