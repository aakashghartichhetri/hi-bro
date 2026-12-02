"""Only synthetic records. Never used as a live-data fallback."""
from .store import *
from random import Random
from datetime import date

def create(c):
    rng=Random(1729)
    schools=[('D001','Harbor Learning School','Manhattan','10002','1','K–5','Example location',40.715,-73.985),('D002','Maple Grove School','Brooklyn','11215','15','K–5','Example location',40.669,-73.983),('D003','Sunrise Community School','Queens','11373','24','K–8','Example location',40.738,-73.876),('D004','Riverbend Elementary','Bronx','10463','10','K–5','Example location',40.880,-73.908),('D005','Cedar Hill School','Staten Island','10301','31','K–5','Example location',40.632,-74.092),('D006','Orchard Discovery School','Manhattan','10002','1','K–5','Example location',40.720,-73.992),('D007','Willow Arts School','Brooklyn','11225','17','K–8','Example location',40.659,-73.953),('D008','Pinecrest School','Queens','11375','28','K–5','Example location',40.720,-73.845)]
    c.executemany('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',[(*s,None,None,'A fictional school for exploring the application. All values are illustrative.') for s in schools])
    years=list(range(2023,2026))
    for scope,entities,radii in [('zip',sorted({s[3] for s in schools}),[0]),('school',[s[0] for s in schools],[250,500])]:
        for entity in entities:
            for year in years:
                for radius in radii:
                    total=rng.randint(12,35) if radius==250 else rng.randint(45,90) if radius==500 else rng.randint(200,700)
                    ped=total//5; injured=ped*2//3; known=injured*9//10; child=known//5; youth=known//3
                    c.execute('INSERT INTO traffic VALUES (?,?,?,?,?,?,?,?,?,?)',(scope,entity,year,radius,total,ped,injured,known,child,youth))
    for year in years:
        totals=c.execute("SELECT sum(crashes),sum(ped_crashes),sum(ped_injured),sum(known_age),sum(child_injured),sum(youth_injured) FROM traffic WHERE scope='zip' AND year=?",(year,)).fetchone()
        c.execute('INSERT INTO traffic VALUES (?,?,?,?,?,?,?,?,?,?)',('city','NYC',year,0,*totals))
    for s in schools:
        for metric, (label,unit,source) in EDUCATION.items():
            v=rng.randint(0,1) if unit=='documented availability' else rng.randint(250,600) if metric=='enrollment' else round(rng.uniform(18,26),1) if metric=='class_size' else rng.randint(65,97) if unit=='%' else rng.randint(1,8)
            c.execute('INSERT INTO education VALUES (?,?,?,?,?,?,?)',(s[0],metric,'2024–2025',v,'demo',DIRECTORY,'Synthetic example only.'))
    setmeta(c,mode='demo',created_at=now(),release_id='demo-v1',years=years,coverage='Fictional sample; not real school or collision information.',school_count=len(schools),directory_period='Illustrative',traffic_available=True)
    for s in SOURCES: c.execute('INSERT INTO provenance VALUES (?,?)',(s['id'],json.dumps({'state':'demo','note':'No official data were loaded.'})))
