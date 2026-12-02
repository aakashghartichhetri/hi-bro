"""Public read-only API and same-origin web application."""
import asyncio, os, logging, threading, re, json
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Literal
from datetime import datetime,timezone
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from .performance import ReleaseCache, generation
from .store import *
from .ingest import refresh
from .analytics import evidence, csv_export
from .ranking import rank, SORTS
from .readiness import live_readiness
import sqlite3

STATIC=Path(__file__).parent/'static'; log=logging.getLogger('ifms')
INTERVAL=max(1,int(os.getenv('IFMS_REFRESH_HOURS','24')))*3600

def auto_worker(stop):
    while not stop.is_set():
        stale=True
        if DB.exists():
            try:
                with closing(reader()) as c:
                    m=meta(c); stale=m['mode']!='live' or (not m.get('traffic_available') and os.getenv('IFMS_DIRECTORY_ONLY','0')!='1') or (datetime.now(timezone.utc)-datetime.fromisoformat(m['created_at'])).total_seconds()>=INTERVAL
                    if not stale and m.get('mode')=='live' and m.get('traffic_available') and live_readiness(c)['status']!='ready': stale=True
            except Exception: log.exception('Could not inspect release')
        if stale: refresh('live',os.getenv('IFMS_DIRECTORY_ONLY','0')=='1')
        stop.wait(min(INTERVAL,3600))
@asynccontextmanager
async def lifespan(app):
    stop=threading.Event()
    if os.getenv('IFMS_AUTO_REFRESH','0')=='1': threading.Thread(target=auto_worker,args=(stop,),daemon=True,name='ifms-refresh').start()
    yield
    stop.set()
app=FastAPI(title='iFindMySchool',version='8.7.0',description='NYC elementary school discovery and documented area indicators. Not a school safety rating.',lifespan=lifespan)
SEARCH_CACHE=ReleaseCache()
READINESS_CACHE=ReleaseCache(max_entries=8,max_bytes=128*1024)
app.add_middleware(GZipMiddleware,minimum_size=1200,compresslevel=4)
app.mount('/static',StaticFiles(directory=STATIC),name='static')
@app.middleware('http')
async def headers(request,call_next):
    res=await call_next(request); res.headers['X-Content-Type-Options']='nosniff'; res.headers['Referrer-Policy']='strict-origin-when-cross-origin'; res.headers['X-Frame-Options']='DENY'
    res.headers['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
    if request.url.path.startswith('/api/'): res.headers['Cache-Control']='no-store'
    elif request.url.path.startswith('/static/') and res.status_code in (200,304): res.headers['Cache-Control']='public, max-age=3600'
    else: res.headers['Cache-Control']='no-cache'
    if not request.url.path.startswith('/docs') and request.url.path!='/redoc': res.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://tile.openstreetmap.org; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    return res

def checked_readiness(c, snapshot):
    key=(snapshot,os.getenv('IFMS_MIN_SCHOOLS','500'))
    current=snapshot is not None and generation(DB)==snapshot
    cached=READINESS_CACHE.get(key) if current else None
    if cached is not None:return json.loads(cached)
    result=live_readiness(c)
    if current and generation(DB)==snapshot:READINESS_CACHE.put(key,json.dumps(result).encode())
    return result

def db():
    if not DB.exists(): raise HTTPException(503,'No data release yet. The live importer must complete before school data can be shown.')
    snapshot=generation(DB);c=None
    try:
        c=reader();c.execute('BEGIN')
        if os.getenv('IFMS_REQUIRE_LIVE','0')=='1':
            result=checked_readiness(c,snapshot)
            if result['status']!='ready':raise HTTPException(503,'Live data not ready. Visit Data status or contact the operator.')
        return c
    except HTTPException:
        if c is not None:c.close()
        raise
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError):
        if c is not None:c.close()
        log.exception('Could not open or validate the release')
        raise HTTPException(503,'Data release unavailable or requires review.') from None
def school(c,id):
    r=c.execute('SELECT * FROM schools WHERE id=?',(id,)).fetchone()
    if not r: raise HTTPException(404,'School not found in this release.')
    return dict(r)
def education(c,id):
    rows=[dict(r) for r in c.execute('SELECT metric,period,value,status,source_url,notes FROM education WHERE school_id=? ORDER BY period DESC,metric',(id,))]
    for r in rows:
        r['label'],r['unit'],_=EDUCATION[r['metric']]
    found={r['metric'] for r in rows}
    for key,(label,unit,source) in EDUCATION.items():
        if key not in found: rows.append({'metric':key,'label':label,'unit':unit,'period':None,'value':None,'status':'not_available','source_url':next(s['url'] for s in SOURCES if s['id']==source),'notes':'A reviewed source record has not been imported for this school.'})
    return rows

def profile(c,id,radius,view='full'):
    s=school(c,id); t=[traffic_dict(r) for r in c.execute('SELECT * FROM traffic WHERE scope=? AND entity=? AND radius=? ORDER BY year',('school',id,radius))]
    z=[traffic_dict(r) for r in c.execute('SELECT * FROM traffic WHERE scope=? AND entity=? ORDER BY year',('zip',s['zip']))] if s['zip'] else []
    from .profile_view import current_records
    release=meta(c); records=education(c,id)
    result={'school':s,'nearby':t,'zip_traffic':z,'education_summary':current_records(records,release['mode']),'radius':radius,'release':release}
    if view=='full':result['education']=records
    return result
@app.get('/api/v1/health')
def health(): return {'status':'ok','service':'ifms-api','release_exists':DB.exists()}
@app.get('/api/v1/ready')
def ready():
    if not DB.exists(): return JSONResponse({'status':'waiting_for_data'},503)
    snapshot=generation(DB)
    try:
        with closing(reader()) as c:
            c.execute('BEGIN')
            result=checked_readiness(c,snapshot) if os.getenv('IFMS_REQUIRE_LIVE','0')=='1' else {'status':'ready','mode':meta(c)['mode']}
        return JSONResponse({**result,'live_only':os.getenv('IFMS_REQUIRE_LIVE','0')=='1','auto_refresh':os.getenv('IFMS_AUTO_REFRESH','0')=='1'},200 if result['status']=='ready' else 503)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError):
        log.exception('Release readiness check failed')
        return JSONResponse({'status':'release_needs_review'},503)
@app.get('/api/v1/status')
def data_status():
    release=None;reason=None
    if DB.exists():
        try:
            with closing(db()) as c:release=meta(c)
        except HTTPException as exc:reason=exc.detail
    return {'release':release,'readiness_note':reason,'refresh':status(),'auto_refresh':os.getenv('IFMS_AUTO_REFRESH','0')=='1','refresh_hours':INTERVAL//3600}
@app.get('/api/v1/schools')
def schools(q:str=Query('',max_length=120),borough:str=Query('',max_length=30),district:str=Query('',max_length=2),zip:str=Query('',max_length=5),page:int=Query(1,ge=1,le=10000),limit:int=Query(24,ge=1,le=100),grade:str=Query('',max_length=4),sort:str=Query('name',max_length=24),priorities:str=Query('',max_length=24),fit:str=Query('',max_length=120)):
    from .ingest import grade_tokens
    if zip and not re.fullmatch(r'[0-9]{5}',zip): raise HTTPException(422,'Use a five-digit ZIP code.')
    if sort not in SORTS: raise HTTPException(422,'Unsupported ranking preference.')
    weights=None
    if priorities:
        if sort!='family_match':raise HTTPException(422,'Custom priorities require family_match mode.')
        from .family import parse_priorities
        try:weights=parse_priorities(priorities)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    if re.fullmatch(r'[0-9]{5}',q.strip()) and not zip: zip,q=q.strip(),''
    where=['1=1']; args=[]
    if q.strip():
        term='%'+q.strip().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        where.append("(name LIKE ? ESCAPE '\\' OR id LIKE ? ESCAPE '\\' OR zip LIKE ? ESCAPE '\\' OR address LIKE ? ESCAPE '\\')"); args.extend([term]*4)
    for name,v in [('borough',borough),('district',district),('zip',zip)]:
        if v: where.append(name+'=?'); args.append(v)
    snapshot=generation(DB)
    cache_key=(snapshot,q,borough,district,zip,page,limit,grade,sort,priorities,fit,os.getenv('IFMS_REQUIRE_LIVE','0'))
    with closing(db()) as c:
        cached=SEARCH_CACHE.get(cache_key) if snapshot is not None and generation(DB)==snapshot and os.getenv('IFMS_DISABLE_CACHE','0')!='1' else None
        if cached is not None:return Response(cached,media_type='application/json',headers={'X-IFMS-Cache':'HIT'})
        sql='SELECT * FROM schools WHERE '+' AND '.join(where)+' ORDER BY name COLLATE NOCASE,id'
        rows=[dict(r) for r in c.execute(sql,args)]
        if grade:
            if grade not in ('K','1','2','3','4','5'): raise HTTPException(422,'Grade must be K–5')
            g=0 if grade=='K' else int(grade); rows=[r for r in rows if g in grade_tokens(r['grades'])]
        release=meta(c)
        from .family import FIT,fit_records
        wanted=list(dict.fromkeys(fit.split(','))) if fit else []
        if any(k not in FIT for k in wanted):raise HTTPException(422,'Unsupported family-fit preference.')
        fit_period,fit_values=fit_records(c,release.get('mode'));before_fit=len(rows)
        if wanted:rows=[r for r in rows if all((r['id'],k) in fit_values and fit_values[r['id'],k]['value']==1 for k in wanted)]
        if sort!='name' or wanted:
            for r in rows:r['fit']=[{'key':k,'label':label,'value':fit_values.get((r['id'],k),{}).get('value'),'period':fit_period,'source_url':fit_values.get((r['id'],k),{}).get('source_url')} for k,label in FIT.items()]
        rows,ranking=rank(c,rows,release,sort,weights)
        result={'fit_filter':{'requested':wanted,'period':fit_period,'before':before_fit,'unknown_or_not_confirmed_excluded':before_fit-len(rows)},'items':rows[(page-1)*limit:page*limit],'total':len(rows),'page':page,'limit':limit,'release':release,'ranking':ranking}
        response=JSONResponse(result,headers={'X-IFMS-Cache':'MISS'})
        if snapshot is not None and generation(DB)==snapshot and os.getenv('IFMS_DISABLE_CACHE','0')!='1':SEARCH_CACHE.put(cache_key,response.body)
        return response
@app.get('/api/v1/overview')
def overview():
    with closing(db()) as c:
        release=meta(c)
        # Use the same ZIP and coordinate checks as the publication gates.
        from collections import defaultdict
        by=defaultdict(lambda:{'schools':0,'postal':0,'mapped':0})
        for r in c.execute("SELECT borough,zip,lat,lon FROM schools"):
            item=by[r['borough']];item['schools']+=1;item['postal']+=int(zipcode(r['zip']) is not None);item['mapped']+=int(coords(r['lat'],r['lon'])[0] is not None)
        rows=[{'borough':k,**v} for k,v in sorted(by.items())]
        city=[traffic_dict(r) for r in c.execute("SELECT * FROM traffic WHERE scope='city' ORDER BY year")]
        return {'release':release,'boroughs':rows,'city':city,'school_count':sum(r['schools'] for r in rows),'mapped':sum(r['mapped'] for r in rows),'postal':sum(r['postal'] for r in rows)}
@app.get('/api/v1/schools/{id}')
def school_detail(id:str,radius:int=Query(500),view:Literal['full','compact']='full'):
    if radius not in (250,500): raise HTTPException(422,'Radius must be 250 or 500 meters.')
    with closing(db()) as c: return profile(c,id,radius,view)
@app.get('/api/v1/compare')
def compare(ids:str=Query(...,max_length=50),radius:int=500,view:Literal['full','compact']='full'):
    keys=list(dict.fromkeys(ids.split(',')))
    if not 2<=len(keys)<=4 or radius not in (250,500): raise HTTPException(422,'Choose two to four schools and a supported radius.')
    with closing(db()) as c:
        items=[profile(c,id,radius,view) for id in keys]
        if view=='compact':
            for item in items:
                item.pop('zip_traffic',None);item.pop('release',None)
        return {'items':items,'release':meta(c)}
@app.get('/api/v1/map/schools')
def map_schools(borough:str=Query('',max_length=30)):
    with closing(db()) as c:
        sql='SELECT id,name,borough,zip,lat,lon FROM schools WHERE lat IS NOT NULL AND lon IS NOT NULL'; args=[]
        if borough: sql+=' AND borough=?'; args.append(borough)
        return {'items':[dict(r) for r in c.execute(sql+' ORDER BY id',args) if coords(r['lat'],r['lon'])[0] is not None],'release':meta(c)}
@app.get('/api/v1/map/evidence')
def map_layer(metric:str=Query('attendance_rate',max_length=30),borough:str=Query('',max_length=30)):
    from .decision import map_evidence
    with closing(db()) as c:
        try:return map_evidence(c,metric,borough)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc
@app.get('/api/v1/areas/{zip_code}/metrics')
def area(zip_code:str):
    if not re.fullmatch(r'[0-9]{5}',zip_code): raise HTTPException(422,'Use a five-digit ZIP code.')
    with closing(db()) as c: return {'zip':zip_code,'items':[traffic_dict(r) for r in c.execute("SELECT * FROM traffic WHERE scope='zip' AND entity=? ORDER BY year",(zip_code,))],'release':meta(c)}
@app.get('/api/v1/research')
def research(year:int|None=None):
    with closing(db()) as c:
        m=meta(c); years=m.get('years',[]); complete=[x['year'] for x in m.get('traffic_coverage',[]) if x['end_exclusive']==f"{x['year']+1}-01-01"] if m['mode']=='live' else [y for y in years if y<datetime.now().year]; chosen=year or (max(complete) if complete else None)
        if year is not None and year not in years: raise HTTPException(422,'Year not available in release.')
        top=[traffic_dict(r) for r in c.execute("SELECT * FROM traffic WHERE scope='zip' AND year=? ORDER BY crashes DESC,entity LIMIT 12",(chosen,))]
        city=[traffic_dict(r) for r in c.execute("SELECT * FROM traffic WHERE scope='city' ORDER BY year")]
        return {'release':m,'year':chosen,'zip_counts':top,'city':city,'method':'Descriptive reported counts; rankings are not safety ratings or exposure-adjusted risk. No causal claims.'}
@app.get('/api/v1/issues/traffic')
def traffic_issues(year:int|None=None,metric:Literal['ped_crashes','ped_injured','child_injured']='ped_crashes'):
    """Descriptive ZIP issue counts. Only complete, reconciled calendar years."""
    with closing(db()) as c:
        m=meta(c)
        if m['mode']=='demo':
            years=sorted(set(m.get('years',[])))
        else:
            years=sorted({x['year'] for x in m.get('traffic_coverage',[]) if x.get('end_exclusive')==f"{x['year']+1}-01-01" and x['year'] in m.get('years',[])})
        if year is not None and year not in years:
            raise HTTPException(422,'Choose a complete reconciled calendar year.')
        chosen=year if year is not None else (years[-1] if years else None)
        rows=[traffic_dict(r) for r in c.execute("SELECT * FROM traffic WHERE scope='zip' AND radius=0 AND year=?",(chosen,)) if zipcode(r['entity']) is not None]
        items=sorted(rows,key=lambda r:(-r[metric],r['entity']))[:12]
        return {'mode':m['mode'],'release_id':m['release_id'],'years':years,'year':chosen,'metric':metric,'zip_count':len(rows),'items':items,'source_url':'https://data.cityofnewyork.us/d/h9gi-nx95','person_source_url':'https://data.cityofnewyork.us/d/f55k-p6yu','note':'Up to 12 ZIP areas with the largest selected reported count; ties ordered by ZIP. Missing ZIP records are not zero. Age 5–11 counts exclude unknown ages. Counts are not adjusted for exposure, not a safety ranking, and not a causal or funding recommendation.'}

@app.get('/api/v1/sources')
def sources():
    details={}
    if DB.exists():
        try:
            with closing(db()) as c: details={r['source']:json.loads(r['details']) for r in c.execute('SELECT * FROM provenance')}
        except HTTPException:pass  # Static source descriptions remain available.
    return {'items':[{**s,'details':details.get(s['id'],{'state':'not_loaded'})} for s in SOURCES], 'education_year_manifests':{k.removeprefix('school_quality_'):v for k,v in details.items() if re.fullmatch(r'school_quality_[0-9]{4}',k)}}
@app.get('/api/v1/team')
def team():
    with closing(db()) as c:
        r=c.execute("SELECT details FROM provenance WHERE source='team'").fetchone()
        return {'details':json.loads(r[0]) if r else {'state':'not_loaded','note':'Run scripts/prepare_team.py to audit historical snapshots; they remain separate from publisher totals.'}}
@app.get('/api/v1/policy')
def policy(period:str|None=Query(None,max_length=9)):
    from .policy import policy_report
    with closing(db()) as c:
        try:return policy_report(c,period)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc
@app.get('/api/v1/policy.csv')
def policy_csv(period:str|None=Query(None,max_length=9)):
    from .policy import education_csv
    with closing(db()) as c:
        try:data=education_csv(c,period)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc
        return Response(data,media_type='text/csv',headers={'Content-Disposition':'attachment; filename="ifms-education-evidence.csv"'})
@app.get('/api/v1/evidence')
def evidence_report():
    with closing(db()) as c: return evidence(c)
@app.get('/api/v1/evidence.csv')
def evidence_download(year:int):
    with closing(db()) as c:
        if year not in meta(c).get('years',[]): raise HTTPException(422,'Year not available in release.')
        return Response(csv_export(c,year),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="ifms-aggregates-{year}.csv"'})
@app.get('/api/v1/schools/{id}/passport')
def evidence_passport(id:str,period:str|None=Query(None,max_length=12)):
    from .decision import passport
    with closing(db()) as c:
        try:return passport(c,school(c,id),period)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc
@app.get('/api/v1/schools/{id}/history')
def school_history(id:str):
    from .decision import history
    with closing(db()) as c:return history(c,school(c,id))

def shortlist_report(c, ids, priorities):
    from .decision import decision_report
    from .family import parse_priorities
    keys=list(dict.fromkeys(ids.split(',')))
    if not 2<=len(keys)<=4:raise HTTPException(422,'Choose two to four distinct schools.')
    try:weights=parse_priorities(priorities) if priorities else None
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    return decision_report(c,[school(c,id) for id in keys],weights)
@app.get('/api/v1/decision')
def decision(ids:str=Query(...,max_length=50),priorities:str=Query('',max_length=24)):
    with closing(db()) as c:return shortlist_report(c,ids,priorities)
@app.get('/api/v1/decision.csv')
def decision_csv(ids:str=Query(...,max_length=50),priorities:str=Query('',max_length=24)):
    from .decision import report_csv
    with closing(db()) as c:return Response(report_csv(shortlist_report(c,ids,priorities)),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="ifms-family-evidence.csv"'})
@app.get('/api/v1/history')
def history_report():
    from .decision import attendance_changes
    with closing(db()) as c:return attendance_changes(c)

@app.get('/{route:path}',include_in_schema=False)
def site(route:str):
    if route.startswith(('api/','static/')): raise HTTPException(404,'Not found')
    return FileResponse(STATIC/'index.html')
