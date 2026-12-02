"""School evidence passports and decision reports. No predictive accuracy claims.
All calculations use one read transaction; provenance is evidence, not certification.
"""
from collections import defaultdict
from statistics import median, quantiles
import csv, hashlib, io, json, re
from .store import meta, coords, safeurl, zipcode, EDUCATION, traffic_dict
from .ranking import METRICS, academic_period, complete_traffic_years, rank, valid_value
from .family import FULL, reviewed_record, FIT, fit_records
from .education_sources import SOURCE

VERSION='decision-evidence-v1'
ZONE_GUIDE='https://portal.311.nyc.gov/article/?kanumber=KA-02991'
ADMISSIONS='https://www.myschools.nyc/'
ZONE_HISTORY='https://data.cityofnewyork.us/d/cmjf-yawu'


def academic_records(c, release, ids=None):
    """Retain suppressed/missing/ambiguous records rather than collapsing them to zero."""
    rows={}; allowed={'available','demo'} if release.get('mode')=='demo' else {'available'}
    for r in c.execute('SELECT * FROM education ORDER BY school_id, metric, period'):
        sid,k,p=r['school_id'],r['metric'],academic_period(r['period'])
        if (ids is not None and sid not in ids) or k not in METRICS or k=='traffic' or not p:continue
        token=(sid,k,p)
        if token in rows:
            rows[token]={'value':None,'status':'ambiguous_period','notes':'Multiple records normalize to the same academic year.','source_url':None}
            continue
        v=dict(r);status=v['status']
        if status not in allowed: v['value']=None
        elif not valid_value(k,v['value']) or not safeurl(v['source_url']):v.update(value=None,status='invalid_record')
        elif release.get('mode')!='demo' and k in ('growth_ela','cafeteria_clear'):
            try:reviewed_record(k,v['value'],status,v['source_url'],v['notes'])
            except ValueError:v.update(value=None,status='requires_review')
        v['source_url']=safeurl(v.get('source_url'));rows[token]=v
    return rows


def denominator(notes):
    for pattern,kind in [(r'\bPublished denominator: (\d+)\.', 'publisher denominator'),(r'\bdenominator=(\d+)\b','matched cohort'),(r'\bvisits=(\d+)\b','inspection visits')]:
        m=re.search(pattern,notes or '')
        if m:return {'value':int(m[1]),'kind':kind}
    return None


def passport(c, school, period=None, release=None, records=None):
    release=release if release is not None else meta(c);sid=school['id']
    records=records if records is not None else academic_records(c,release,{sid})
    periods=sorted({p for s,k,p in records if s==sid and k in FULL},reverse=True)
    if period is not None:
        period=academic_period(period)
        if period is None:raise ValueError('Use a consecutive academic year, e.g. 2024–2025.')
    else:period=periods[0] if periods else None
    years=complete_traffic_years(release)
    traffic={r['year']:dict(r) for r in c.execute("SELECT * FROM traffic WHERE scope='school' AND entity=? AND radius=500 ORDER BY year",(sid,))}
    valid_point=coords(school.get('lat'),school.get('lon'))[0] is not None
    available=bool(years) and valid_point and all(y in traffic and 0<=traffic[y]['ped_crashes']<=traffic[y]['crashes'] and traffic[y]['child_injured']>=0 for y in years)
    entries=[]
    for k,w in FULL.items():
        label,unit,higher=METRICS[k]
        row=records.get((sid,k,period),{})
        if k=='traffic':row={'value':sum(traffic[y]['ped_crashes'] for y in years) if available else None,'status':'demo' if available and release.get('mode')=='demo' else 'available' if available else 'not_available','source_url':'https://data.cityofnewyork.us/d/h9gi-nx95','notes':'Reconciled complete reporting years; within 500 meters, not exposure-adjusted risk. Requires mapped campus and every selected year.'}
        notes=row.get('notes','No record for this reporting period.')
        entries.append({'key':k,'label':label,'unit':unit,'default_weight':w,'higher_is_preferred':higher,'value':row.get('value'),'status':row.get('status','not_available'),'period':years if k=='traffic' else period,'source_url':row.get('source_url'),'notes':notes,'denominator':denominator(notes)})
    n=sum(r['value'] is not None for r in entries)
    manifest=None
    if period:
        year=int(period[-4:]);row=c.execute('SELECT details FROM provenance WHERE source=?',(f'school_quality_{year}',)).fetchone() or c.execute("SELECT details FROM provenance WHERE source='school_quality'").fetchone()
        if row:
            details=json.loads(row[0])
            if details.get('report_year')==year:manifest={k:details.get(k) for k in ('report_year','source_url','retrieved_at','input','source_sha256','state')}
    result={'method':VERSION,'release_id':release.get('release_id'),'mode':release.get('mode'),'created_at':release.get('created_at'),'education_synced_at':release.get('education_synced_at'),'academic_source_manifest':manifest,'school':school,'education_period':period,'available_periods':periods,'traffic_years':years,'indicators':entries,'available_count':n,'indicator_count':len(entries),'coverage_pct':100*n/len(entries),'postal_available':zipcode(school.get('zip')) is not None,'coordinates_available':valid_point,'admissions_url':ADMISSIONS,'zone_guide_url':ZONE_GUIDE,'historical_zone_source':ZONE_HISTORY,'note':'Coverage is a count of usable records, not a measure of score accuracy, data freshness or school quality. Academic periods are schoolwide; traffic uses separate complete calendar years. Source links and hashes do not prove publisher correctness. Verify current campus and admissions independently.'}
    # Fingerprint evidence, not the entire database or an attestation.
    result['evidence_sha256']=hashlib.sha256(json.dumps(result,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
    return result


def sqr_signature(row):
    """Exact publisher variable, label and school type; not proof of invariance."""
    if row.get('source_url')!=SOURCE or row.get('value') is None:return None
    m=re.match(r'^SQR EMS schoolwide aggregate; publisher variable (.+?); proportion converted to percent; reported school type: (.+?)\.',row.get('notes',''))
    if not m or m[2]=='not specified':return None
    return m.groups()


def adjacent(p,q):return int(q[:4])-int(p[:4])==1


def history(c,school,release=None,records=None):
    release=release or meta(c);sid=school['id'];records=records if records is not None else academic_records(c,release,{sid})
    periods=sorted({p for s,k,p in records if s==sid})
    if periods:periods=[f'{y}–{y+1}' for y in range(int(periods[0][:4]),int(periods[-1][:4])+1)]
    series=[]
    for k in FULL:
        if k=='traffic':continue
        points=[]
        for p in periods:
            row=records.get((sid,k,p),{});points.append({'period':p,'value':row.get('value'),'status':row.get('status','not_available'),'source_url':row.get('source_url'),'denominator':denominator(row.get('notes'))})
        # Only attendance changes are summarized; academic testing standards and survey constructs may change.
        change=None
        if k=='attendance_rate' and len(periods)>=2:
            a,b=periods[-2:];x,y=records.get((sid,k,a),{}),records.get((sid,k,b),{})
            sig=sqr_signature(x)
            if adjacent(a,b) and sig is not None and sig==sqr_signature(y):change={'from':a,'to':b,'difference_pp':round(y['value']-x['value'],6),'definition_match':'same publisher variable, label and school type; measurement invariance not independently established'}
        series.append({'key':k,'label':METRICS[k][0],'unit':METRICS[k][1],'points':points,'observed_change':change})
    traffic=[traffic_dict(r) for r in c.execute("SELECT * FROM traffic WHERE scope='school' AND entity=? AND radius=500 ORDER BY year",(sid,))] if coords(school.get('lat'),school.get('lon'))[0] is not None else []
    complete={r['year'] for r in release.get('traffic_coverage',[]) if r.get('end_exclusive')==f"{r['year']+1}-01-01"} if release.get('mode')!='demo' else set(release.get('years',[]))
    for r in traffic:r['complete_calendar_year']=r['year'] in complete
    return {'release_id':release.get('release_id'),'mode':release.get('mode'),'school_id':sid,'periods':periods,'series':series,'traffic':traffic,'withheld_years':[x['year'] for x in release.get('withheld_traffic_periods',[])],'note':'Historical schoolwide values are descriptive snapshots, not matched-student growth. Test/survey definitions and enrolled populations may change. Missing years remain missing; no interpolation or extrapolation. Attendance difference is descriptive, with only an exact publisher-definition check.'}


def tradeoffs(items):
    """Pareto dominance over positively weighted comparable raw indicators only."""
    scored=[s for s in items if s['ranking']['score'] is not None]
    rows=[]
    for s in items:
        r=s['ranking'];dominated=[]
        if s in scored:
            own={x['key']:x for x in r['components'] if x['weight']>0}
            for other in scored:
                if s['id']==other['id']:continue
                vals={x['key']:x['value'] for x in other['ranking']['components']}
                delta=[(vals[k]-v['value'])*(1 if v['higher_is_preferred'] else -1) for k,v in own.items()]
                if delta and all(x>=0 for x in delta) and any(x>0 for x in delta):dominated.append(other['id'])
        rows.append({'school_id':s['id'],'comparable':s in scored,'dominated_by':dominated,'non_dominated':not dominated if s in scored else None})
    return rows


def decision_report(c, schools, priorities=None):
    release=meta(c);items,ranking=rank(c,[dict(s) for s in schools],release,'family_match',priorities)
    records=academic_records(c,release,{s['id'] for s in schools})
    passports=[passport(c,s,ranking.get('education_period'),release,records) for s in schools]
    return {'method':VERSION,'release_id':release['release_id'],'mode':release['mode'],'ranking':ranking,'items':items,'tradeoffs':tradeoffs(items),'passports':passports,'note':'Scores and trade-offs apply only to this shortlist. Non-dominated means no other comparable selected school is at least as preferred on every positively weighted indicator and strictly better on one. Unranked schools are not assessed. This is not an admissions, safety, or individual outcome prediction.'}


def report_csv(report):
    out=io.StringIO();w=csv.writer(out);w.writerow(['release_id','mode','school_id','school_name','comparison_mode','rank','relative_score','indicator','value','unit','period','status','applied_weight','source_url','denominator','notes','passport_sha256'])
    def cell(x):return "'"+x if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) else x
    for p in report['passports']:
        s=p['school'];r=next(x['ranking'] for x in report['items'] if x['id']==s['id']);weights={x['key']:x['weight'] for x in r['components']}
        entries=list(p['indicators'])
        for comp in r['components']:
            if comp['key'] not in {x['key'] for x in entries}:
                entries.append({**comp,'status':('demo' if report['mode']=='demo' else 'available') if comp['value'] is not None else 'not_available','denominator':denominator(comp.get('notes'))})
        for e in entries:
            vals=[report['release_id'],report['mode'],s['id'],s['name'],r['mode'],r['rank'],r['score'],e['key'],e['value'],e['unit'],','.join(map(str,e['period'])) if isinstance(e['period'],list) else e['period'],e['status'],weights.get(e['key'],0),e.get('source_url'),(e['denominator'] or {}).get('value'),e.get('notes',''),p['evidence_sha256']]
            w.writerow([cell(v) for v in vals])
    return out.getvalue()


def attendance_changes(c):
    release=meta(c);schools={r['id']:dict(r) for r in c.execute('SELECT id,name,borough FROM schools')};records=academic_records(c,release,set(schools));periods=sorted({p for sid,k,p in records if k=='attendance_rate'});pairs=[]
    for a,b in zip(periods,periods[1:]):
        if not adjacent(a,b):continue
        groups=defaultdict(list);n=0
        for sid,s in schools.items():
            x,y=records.get((sid,'attendance_rate',a),{}),records.get((sid,'attendance_rate',b),{});sig=sqr_signature(x)
            if sig is not None and sig==sqr_signature(y):
                d=round(y['value']-x['value'],6);groups[s['borough']].append(d);groups['NYC'].append(d);n+=1
        def summarize(key,vals):
            q=quantiles(vals,n=4,method='inclusive') if len(vals)>=2 else [vals[0]]*3 if vals else [None]*3
            return {'area':key,'matched':len(vals),'median_pp':round(median(vals),3) if vals else None,'q1_pp':round(q[0],3) if vals else None,'q3_pp':round(q[2],3) if vals else None,'higher':sum(x>0 for x in vals),'lower':sum(x<0 for x in vals),'unchanged':sum(x==0 for x in vals)}
        pairs.append({'from':a,'to':b,'matched':n,'eligible_current_catalog':len(schools),'areas':[summarize(k,groups[k]) for k in ['NYC',*sorted({s['borough'] for s in schools.values()})]]})
    return {'release_id':release['release_id'],'mode':release['mode'],'pairs':pairs,'panel':panel_attendance(c),'note':'Matched current-catalog DBNs with available SQR attendance and exactly matching publisher variable, display label and school type. Descriptive unweighted changes, not student-weighted rates, causal estimates or improvement in the same students. Changes in enrollment, measurement and selection remain possible.'}


def panel_attendance(c):
    """Exploratory balanced-panel two-way fixed effects (school/year), clustered by school.
    Exact SQR definition fingerprints are necessary, not sufficient, for invariance.
    No causal or funding recommendation. Use only when data support identification.
    """
    import numpy as np
    from .policy import evidence_rows
    release,schools,values,periods,_=evidence_rows(c)
    periods=sorted(periods)
    result={'available':False,'method':'Two-way school and academic-year fixed effects, school-clustered CR1 standard errors, approximate 95% normal intervals','outcome':'Attendance percentage points','predictor':'Economic Need Index +10 percentage points','limitations':'Exploratory school-level association, not causal. Balanced complete-case current-roster panel; suppressed ENI records excluded. Exact publisher variable/label/type is checked but measurement invariance is not independently established. School clustering does not correct spatial dependence or common shocks beyond year effects.'}
    windows=[periods[i:i+3] for i in range(len(periods)-2) if adjacent(periods[i],periods[i+1]) and adjacent(periods[i+1],periods[i+2])]
    candidates=[]
    for window in reversed(windows):
        rows=[];defs=defaultdict(set)
        for sid in sorted(schools):
            seq=[[values.get((sid,k,p),{}) for p in window] for k in ('attendance_rate','economic_need')]
            signatures=[[sqr_signature(r) for r in series] for series in seq]
            if any(None in s or len(set(s))!=1 for s in signatures):continue
            for i,sg in enumerate(signatures):defs[i].add(sg[0][0])
            rows.append(([r['value'] for r in seq[0]],[r['value']/10 for r in seq[1]]))
        if len(rows)>=30 and all(len(s)==1 for s in defs.values()):candidates.append((window,rows));break
    if not candidates:return dict(result,reason='Need at least 30 schools with three consecutive years of usable, definition-matched SQR attendance and Economic Need Index.')
    window,rows=candidates[0];y=np.asarray([a for a,b in rows],dtype=float);x=np.asarray([b for a,b in rows],dtype=float);g,t=x.shape;n=g*t;k=g+t  # G+T-1 fixed-effect parameters plus one slope.
    def demean(a):return a-a.mean(axis=1,keepdims=True)-a.mean(axis=0,keepdims=True)+a.mean()
    xd,yd=demean(x),demean(y);xx=float(np.sum(xd*xd));result.update(periods=window,schools=g,observations=n,eligible_current_catalog=len(schools))
    if n<=k or xx<=1e-9 or float(np.sum(yd*yd))<=1e-9:return dict(result,reason='Insufficient within-school, year-adjusted variation.')
    b=float(np.sum(xd*yd)/xx);resid=yd-b*xd;clusters=np.sum(xd*resid,axis=1);var=float(np.sum(clusters**2)/xx**2)*g/(g-1)*(n-1)/(n-k);se=var**.5
    if not all(np.isfinite(v) for v in (b,se)):return dict(result,reason='Numerically unstable estimate.')
    # Degenerate exactly fitted fixtures should not claim inferential certainty.
    if se<=1e-10:return dict(result,reason='Degenerate residual variation; inferential interval withheld.')
    return dict(result,available=True,estimate=round(b,4),standard_error=round(se,4),ci_low=round(b-1.959964*se,4),ci_high=round(b+1.959964*se,4),within_r_squared=round(1-float(np.sum(resid**2))/float(np.sum(yd**2)),4))


MAP_LAYERS=('ela_proficiency','math_proficiency','attendance_rate','teacher_safety','class_size','traffic')

def map_evidence(c,metric,borough=''):
    """One common period citywide; display only actual campus points, not inferred surfaces."""
    if metric not in MAP_LAYERS:raise ValueError('Unsupported map evidence layer.')
    release=meta(c);label,unit,_=METRICS[metric]
    schools=[dict(r) for r in c.execute('SELECT id,name,borough,zip,lat,lon FROM schools ORDER BY id') if coords(r['lat'],r['lon'])[0] is not None];ids={s['id'] for s in schools}
    data={};period=None
    if metric=='traffic':
        period=complete_traffic_years(release);by=defaultdict(dict)
        for r in c.execute("SELECT entity,year,ped_crashes,crashes,child_injured FROM traffic WHERE scope='school' AND radius=500"):
            if r['entity'] in ids and r['year'] in period:by[r['entity']][r['year']]=r
        for sid,t in by.items():
            if period and all(y in t and 0<=t[y]['ped_crashes']<=t[y]['crashes'] and t[y]['child_injured']>=0 for y in period):data[sid]={'value':sum(t[y]['ped_crashes'] for y in period),'source_url':'https://data.cityofnewyork.us/d/h9gi-nx95','status':'demo' if release['mode']=='demo' else 'available'}
    else:
        recs=academic_records(c,release)
        period=max((p for sid,k,p in recs if k==metric and recs[sid,k,p].get('value') is not None),default=None)
        data={sid:{'value':row.get('value'),'source_url':row.get('source_url'),'status':row['status']} for (sid,k,p),row in recs.items() if k==metric and p==period}
    # A citywide scale stays stable when the borough filter changes.
    vals=[data[sid]['value'] for sid in ids if sid in data and data[sid]['value'] is not None]
    items=[{**s,**data.get(s['id'],{'value':None,'source_url':None,'status':'not_available'})} for s in schools if not borough or s['borough']==borough]
    return {'release':release,'metric':metric,'label':label,'unit':unit,'period':period,'items':items,'mapped_count':len(items),'available_count':sum(x['value'] is not None for x in items),'scale_min':min(vals) if vals else None,'scale_max':max(vals) if vals else None,'note':'Color encodes observed values on a shared citywide numeric scale, not a quality or risk rating. Gray means unavailable. Education uses one common academic period, traffic uses reconciled complete years within 500 m. Only mapped campuses are included; no interpolation, zoning or route analysis.'}
