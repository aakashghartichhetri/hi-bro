"""Transparent descriptive analytics, reproducibility checks, and release audit."""
import csv, io, hashlib, json
from datetime import datetime, timezone
from .store import meta, traffic_dict
from .quality import catalog_quality
from .reconciliation import policy_ok

METHOD = 'traffic-descriptive-v2'

def age_bounds(row):
    """Identification bounds: assign all unknown ages to neither/all elementary ages."""
    total, known, children = (row[k] for k in ('ped_injured','known_age','child_injured'))
    return {'unknown_age':total-known,'minimum_pct':round(100*children/total,2) if total else None,
            'maximum_pct':round(100*(children+total-known)/total,2) if total else None,
            'meaning':'Bounds under extreme assignments of unknown ages; not a confidence interval or injury probability.'}

def annual(rows, complete_years):
    output=[]; previous=None
    for row in rows:
        d=traffic_dict(row); d['age_sensitivity']=age_bounds(d); d['complete_calendar_period']=d['year'] in complete_years
        d['year_over_year_crash_change_pct']=None
        if previous and d['complete_calendar_period'] and previous['complete_calendar_period'] and d['year']==previous['year']+1 and previous['crashes']:
            d['year_over_year_crash_change_pct']=round(100*(d['crashes']-previous['crashes'])/previous['crashes'],2)
        output.append(d); previous=d
    return output

def evidence(c):
    m=meta(c); years=m.get('years',[]); coverage=m.get('traffic_coverage',[])
    complete={y for y in years if y<datetime.now(timezone.utc).year}
    if m['mode']=='live': complete={r['year'] for r in coverage if r['end_exclusive']==f"{r['year']+1}-01-01"}
    rows=annual(c.execute("SELECT * FROM traffic WHERE scope='city' ORDER BY year"),complete)
    checks=[]
    def check(label, passed, detail): checks.append({'check':label,'passed':bool(passed),'detail':detail})
    check('Database integrity',c.execute('PRAGMA quick_check').fetchone()[0]=='ok','SQLite quick_check')
    n=c.execute('SELECT count(*) FROM schools').fetchone()[0]
    check('Catalog count matches manifest',n==m.get('school_count'),f'{n} schools')
    bad=c.execute('SELECT count(*) FROM traffic WHERE min(crashes,ped_crashes,ped_injured,known_age,child_injured,youth_injured)<0 OR ped_crashes>crashes OR child_injured>youth_injured OR youth_injured>known_age OR known_age>ped_injured').fetchone()[0]
    bad+=c.execute("SELECT count(*) FROM traffic WHERE (scope NOT IN ('city','zip','school')) OR (scope='school' AND radius NOT IN (250,500)) OR (scope<>'school' AND radius<>0) OR (scope='city' AND entity<>'NYC')").fetchone()[0]
    check('Metric invariants',bad==0,f'{bad} invalid aggregate rows')
    bad=c.execute("SELECT count(*) FROM traffic a JOIN traffic b ON a.scope=b.scope AND a.entity=b.entity AND a.year=b.year WHERE a.scope='school' AND a.radius=250 AND b.radius=500 AND (a.crashes>b.crashes OR a.ped_crashes>b.ped_crashes OR a.ped_injured>b.ped_injured OR a.known_age>b.known_age OR a.child_injured>b.child_injured OR a.youth_injured>b.youth_injured)").fetchone()[0]
    check('Nested radius consistency',bad==0,f'{bad} contradictory 250 m / 500 m pairs')
    bad=c.execute("SELECT count(*) FROM traffic t LEFT JOIN schools s ON t.entity=s.id WHERE t.scope='school' AND s.id IS NULL").fetchone()[0]
    check('School references',bad==0,f'{bad} orphaned school aggregates')
    for r in rows:
        z=c.execute("SELECT coalesce(sum(crashes),0) FROM traffic WHERE scope='zip' AND year=?",(r['year'],)).fetchone()[0]
        source=next((x for x in coverage if x['year']==r['year']),None)
        expected=source['missing_zip_crashes'] if source else 0
        check(f"{r['year']} ZIP reconciliation",r['crashes']-z==expected,f"City {r['crashes']}; ZIP total {z}; missing ZIP {expected}")
    check('Reporting-year reconciliation',[r['year'] for r in rows]==years,'Citywide years match release manifest')
    if m.get('reconciliation_policy') and m.get('traffic_available'):
        check('Published traffic reconciliation policy',policy_ok(m),'Only exactly reconciled periods are published; exclusions are declared.')
        check('All scope years are published',not any(r[0] not in years for r in c.execute('SELECT DISTINCT year FROM traffic')),'No withheld period has aggregate rows.')
        by_year={r['year']:r for r in coverage}
        check('Published city totals match source manifest',all(r['year'] in by_year and r['crashes']==by_year[r['year']]['crashes'] and r['ped_injured']==by_year[r['year']]['injured_pedestrians'] and r['known_age']==by_year[r['year']]['age_known'] for r in rows),'City totals agree with the reconciled source manifest.')
    # Check all six counts against their applicable citywide denominator.
    bad=c.execute("SELECT count(*) FROM traffic a LEFT JOIN traffic b ON b.scope='city' AND b.year=a.year WHERE a.scope<>'city' AND (b.year IS NULL OR a.crashes>b.crashes OR a.ped_crashes>b.ped_crashes OR a.ped_injured>b.ped_injured OR a.known_age>b.known_age OR a.child_injured>b.child_injured OR a.youth_injured>b.youth_injured)").fetchone()[0]
    check('Scope counts within city totals',bad==0,f'{bad} inconsistent rows')
    # Hash canonical aggregate contents independent of SQLite page layout or retrieval timestamp.
    sha=hashlib.sha256()
    for table,order in [('schools','id'),('traffic','scope,entity,year,radius'),('education','school_id,metric,period')]:
        for r in c.execute(f'SELECT * FROM {table} ORDER BY {order}'):
            sha.update((table+' '+json.dumps(dict(r),sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode())
    sensitivity=[]
    for y in years:
        vals=c.execute("SELECT a.crashes,b.crashes FROM traffic a JOIN traffic b ON a.entity=b.entity AND a.year=b.year WHERE a.scope='school' AND b.scope='school' AND a.radius=250 AND b.radius=500 AND a.year=?",(y,)).fetchall()
        if vals:
            ratios=sorted(a/b*100 for a,b in vals if b)
            med=(ratios[(len(ratios)-1)//2]+ratios[len(ratios)//2])/2 if ratios else None
            sensitivity.append({'year':y,'schools_with_both_radii':len(vals),'schools_with_nonzero_500m':len(ratios),'median_inner_share_pct':round(med,2) if med is not None else None})
    reviews=[]
    directory=c.execute("SELECT count(*),sum(lat IS NOT NULL AND lon IS NOT NULL),sum(zip IS NOT NULL) FROM schools").fetchone()
    reviews.append({'topic':'School coordinate coverage','detail':f'{directory[1] or 0} of {directory[0]} directory schools have usable coordinates.'})
    reviews.append({'topic':'School ZIP coverage','detail':f'{directory[2] or 0} of {directory[0]} directory schools have a reported ZIP.'})
    for item in m.get('withheld_traffic_periods',[]):
        attempts=item.get('attempts',[]); delta=attempts[-1].get('person_minus_crash_injury_count') if attempts else None
        reviews.append({'topic':f"{item.get('year','Unknown')} traffic period withheld",'detail':f"Publisher injury totals differed after retry (person minus crash: {delta}). All metrics for this period are unavailable, not zero."})
    for r in coverage:
        delta=r.get('person_minus_crash_injury_count')
        reviews.append({'topic':f"{r['year']} injury-source reconciliation",'detail':f'Person-table nonfatal injuries minus crash-table pedestrian injuries: {delta if delta is not None else "not recorded"}. Differences require review; counts may be revised.'})
        reviews.append({'topic':f"{r['year']} geographic missingness",'detail':f"{r['missing_zip_crashes']} crashes missing ZIP; {r['missing_coordinate_crashes']} missing usable coordinates."})
    return {'methodology_version':METHOD,'release':m,'catalog_quality':catalog_quality(c),'review_notes':reviews,'aggregate_sha256':sha.hexdigest(),'checks':checks,'checks_passed':all(x['passed'] for x in checks),'city':rows,'radius_sensitivity':sensitivity,'limitations':['Observed reported events, not exposure-adjusted risk.','Unknown age bounds describe missingness, not sampling error.','School buffers overlap; never sum them to estimate citywide events.','Calendar period completion does not prove reporting completeness.','Demo data are synthetic; live data can be revised by publishers.']}

def csv_export(c, year):
    out=io.StringIO(); fields=['release_id','mode','methodology_version','scope','entity','year','radius','crashes','ped_crashes','ped_injured','known_age','child_injured','youth_injured','pedestrian_crash_share','child_injury_share','age_coverage','unknown_age','minimum_pct','maximum_pct']; w=csv.DictWriter(out,fieldnames=fields,extrasaction='ignore');w.writeheader();m=meta(c)
    for r in c.execute('SELECT * FROM traffic WHERE year=? ORDER BY scope,entity,radius',(year,)):
        d=traffic_dict(r); w.writerow({**d,**age_bounds(d),'release_id':m['release_id'],'mode':m['mode'],'methodology_version':METHOD})
    return out.getvalue()
