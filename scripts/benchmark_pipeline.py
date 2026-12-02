"""Deterministic, synthetic full-size-ish pipeline benchmark; no internet, no live files."""
import argparse,random,time,tempfile,sys,json
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ifms import ingest,store
from ifms.analytics import evidence
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--crashes',type=int,default=100000);p.add_argument('--schools',type=int,default=800);p.add_argument('--output',type=Path);a=p.parse_args()
if a.crashes<100 or not 5<=a.schools<=4995:p.error('Use >=100 crashes and 5–4995 schools')
rng=random.Random(830);start=time.perf_counter();N=a.crashes;S=a.schools
with tempfile.TemporaryDirectory() as td,closing(store.init(Path(td)/'benchmark.sqlite')) as c:
    for i in range(S):
        b='MXKQR'[i%5];ident=f'01{b}{i//5:03}';lat=40.55+rng.random()*.30;lon=-74.15+rng.random()*.40
        c.execute('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(ident,f'Synthetic school {i}',store.BOROUGHS[b],str(10001+i%150),'01','K-5','',lat,lon,None,None,''))
    def stream(client,dataset,where,key,columns):
        if dataset=='h9gi-nx95':
            for i in range(N):
                lat=40.55+rng.random()*.30;lon=-74.15+rng.random()*.40
                yield {'collision_id':f'{i:012x}','zip_code':str(10001+i%150) if i%7 else None,'latitude':lat if i%11 else None,'longitude':lon if i%11 else None,'number_of_pedestrians_injured':int(i%10==0)}
        else:
            for i in range(0,N,10):yield {'unique_id':f'p{i:012x}','collision_id':f'{i:012x}','person_age':None if i%30==0 else 7 if i%20==0 else 40,'person_injury':'Injured'}
    original=ingest.stream;ingest.stream=stream
    try:coverage=ingest.rollup(c,None,2025,'2026-01-01')
    finally:ingest.stream=original
    store.setmeta(c,mode='demo',school_count=S,years=[2025],traffic_coverage=[coverage],traffic_available=True,release_id='benchmark-synthetic')
    r=evidence(c);assert r['checks_passed'] and r['catalog_quality']['actual_school_radius_rows']==2*S and coverage['person_minus_crash_injury_count']==0
    elapsed=time.perf_counter()-start;out={'synthetic':True,'crash_rows':N,'pedestrian_rows':coverage['pedestrian_person_rows'],'school_count':S,'aggregate_rows':c.execute('SELECT count(*) FROM traffic').fetchone()[0],'elapsed_seconds':round(elapsed,3),'checks_passed':r['checks_passed'],'note':'Single year, deterministic in-memory source generators. Does not measure publisher HTTP, live data, or hosted throughput.'}
    print(json.dumps(out,indent=2));
    if a.output:a.output.write_text(json.dumps(out,indent=2)+'\n')
