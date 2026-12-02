"""Publication gates independent of the HTTP UI and test fixtures."""
import os
from .store import meta, coords, zipcode, BOROUGHS

def catalog_quality(c):
    m=meta(c)
    schools=list(c.execute('SELECT id,zip,lat,lon,borough FROM schools'))
    n=len(schools)
    zip_count=sum(zipcode(r[1]) is not None for r in schools)
    mapped={r[0] for r in schools if coords(r[2],r[3])[0] is not None}
    point_count=len(mapped)
    minimum=int(os.getenv('IFMS_MIN_SCHOOLS','500'))
    boroughs={r[4] for r in schools}; nborough=len(boroughs & set(BOROUGHS.values()))
    expected=point_count*len(m.get('years',[]))*2
    actual=c.execute("SELECT count(*) FROM traffic t JOIN schools s ON t.entity=s.id WHERE scope='school' AND radius IN (250,500) AND s.lat IS NOT NULL AND s.lon IS NOT NULL").fetchone()[0]
    years=set(m.get('years',[])); expected_keys={(sid,y,r) for sid in mapped for y in years for r in (250,500)}
    actual_keys=set(tuple(r) for r in c.execute("SELECT entity,year,radius FROM traffic WHERE scope='school'"))
    return {'schools':n,'zip_count':zip_count,'point_count':point_count,'borough_count':nborough,'minimum_catalog_size':minimum,'expected_school_radius_rows':expected,'actual_school_radius_rows':actual,'gates':{'catalog_size':n>=minimum,'all_boroughs':boroughs==set(BOROUGHS.values()),'zip_coverage':bool(n and zip_count/n>=.90),'coordinate_coverage':bool(n and point_count/n>=.90),'school_radius_coverage':expected==actual and expected>0 and expected_keys==actual_keys}}
