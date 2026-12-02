"""Public aggregate evidence: coverage, district summaries and exploratory OLS.
No student predictions, causal attribution or funding allocation recommendations.
"""
from collections import defaultdict
from statistics import median, quantiles
import math,csv,io
from .store import EDUCATION,meta,safeurl
from .ranking import academic_period,valid_value

POLICY_KEYS=('ela_proficiency','math_proficiency','attendance_rate','teacher_safety','class_size','survey_safety','enrollment','school_incidents','cafeteria_inspections','cafeteria_violations','economic_need','growth_ela','instruction_support','family_trust','cafeteria_clear','chronic_absenteeism','incident_rate','infrastructure_requests')

def evidence_rows(c,period=None):
    m=meta(c); allowed=('available','demo') if m.get('mode')=='demo' else ('available',)
    schools={r['id']:dict(r) for r in c.execute('SELECT id,name,borough,district,zip FROM schools')};values={};duplicates=set(); periods=set()
    for r in c.execute('SELECT * FROM education'):
        p=academic_period(r['period']);k=r['metric'];v=r['value'];sid=r['school_id']
        if not p or k not in POLICY_KEYS or sid not in schools:continue
        token=(sid,k,p);periods.add(p)
        if token in values or token in duplicates:values.pop(token,None);duplicates.add(token);continue
        if r['status'] not in allowed or v is None or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 or not safeurl(r['source_url']) or (EDUCATION[k][1]=='%' and v>100) or (k=='class_size' and v<=0):duplicates.add(token);continue
        if m.get('mode')!='demo' and k in ('growth_ela','cafeteria_clear','incident_rate'):
            from .family import reviewed_record
            try:reviewed_record(k,v,r['status'],r['source_url'],r['notes'])
            except ValueError:duplicates.add(token);continue
        values[token]=dict(r)
    if period is not None and period not in periods:raise ValueError('Reporting period not in education release')
    if period is None:
        period=max((p for p in periods if any((sid,'attendance_rate',p) in values for sid in schools)),default=max(periods,default=None))
    return m,schools,values,sorted(periods,reverse=True),period

def regression(schools,values,period,mode='live'):
    # Predeclared outcome + covariates; no fishing for a statistically significant model.
    import numpy as np
    keys=('ela_proficiency','attendance_rate','economic_need'); complete=[]
    from .education_sources import SOURCE
    for sid,s in schools.items():
        if all((sid,k,period) in values and (mode=='demo' or values[sid,k,period].get('source_url')==SOURCE) for k in keys):
            complete.append((s['borough'],*(values[sid,k,period]['value'] for k in keys)))
    result={'n':len(complete),'eligible':len(schools),'period':period,'method':'OLS, borough fixed effects, HC3 heteroskedasticity-robust standard errors; 95% normal-approximation intervals','outcome':'ELA proficiency (percentage points)','limitations':'School-level complete-case associations, not causal effects. No individual predictions; unmeasured confounding, selection and spatial dependence remain. HC3 does not correct spatial correlation.'}
    if len(complete)<30:return dict(result,available=False,reason='Need at least 30 schools with ELA, attendance and Economic Need Index in the same academic year.')
    groups=sorted({x[0] for x in complete});y=np.asarray([r[1] for r in complete],dtype=float)
    # Coefficients for 10-percentage-point change; fixed-effects baseline is first borough.
    X=np.asarray([[1,r[2]/10,r[3]/10,*[int(r[0]==g) for g in groups[1:]]] for r in complete],dtype=float)
    n,k=X.shape
    if n-k<20 or np.linalg.matrix_rank(X)!=k or np.linalg.cond(X)>1e6 or float(np.var(y))<=1e-12:return dict(result,available=False,reason='Insufficient variation or rank-deficient model.')
    beta=np.linalg.lstsq(X,y,rcond=None)[0];resid=y-X@beta;inv=np.linalg.inv(X.T@X);hat=np.sum((X@inv)*X,axis=1)
    if np.any(1-hat<1e-6):return dict(result,available=False,reason='High-leverage observations prevent reliable HC3 estimation.')
    cov=inv@(X.T@((resid/(1-hat))[:,None]**2*X))@inv
    se=np.sqrt(np.maximum(0,np.diag(cov)));r2=1-float(resid@resid)/float(((y-y.mean())@(y-y.mean())))
    if not all(np.isfinite(z).all() for z in (beta,se)) or not math.isfinite(r2):return dict(result,available=False,reason='Numerically unstable estimate.')
    estimates=[]
    for i,name in [(1,'Attendance +10 percentage points'),(2,'Economic Need Index +10 percentage points')]:
        b=float(beta[i]);s=float(se[i]);estimates.append({'term':name,'estimate':round(b,3),'standard_error':round(s,3),'ci_low':round(b-1.959964*s,3),'ci_high':round(b+1.959964*s,3)})
    return dict(result,available=True,r_squared=round(r2,4),borough_reference=groups[0],terms=estimates)

def policy_report(c,period=None):
    m,schools,values,periods,p=evidence_rows(c,period)
    metrics=[];groups=defaultdict(list)
    for sid,s in schools.items():groups[s['borough']].append(sid)
    for k in POLICY_KEYS:
        vals=[values[sid,k,p]['value'] for sid in schools if (sid,k,p) in values]
        per=[]
        for b,ids in sorted(groups.items()):
            subset=[values[sid,k,p]['value'] for sid in ids if (sid,k,p) in values]
            per.append({'borough':b,'schools':len(ids),'available':len(subset),'median':round(median(subset),2) if subset else None})
        q1,q3=(quantiles(vals,n=4,method='inclusive')[0],quantiles(vals,n=4,method='inclusive')[2]) if len(vals)>=2 else ((vals[0],vals[0]) if vals else (None,None))
        metrics.append({'q1':round(q1,2) if q1 is not None else None,'q3':round(q3,2) if q3 is not None else None,'metric':k,'label':EDUCATION[k][0],'unit':EDUCATION[k][1],'available':len(vals),'schools':len(schools),'coverage_pct':round(100*len(vals)/len(schools),2) if schools else 0,'median':round(median(vals),2) if vals else None,'boroughs':per})
    core=sum(all((sid,k,p) in values for k in ('ela_proficiency','math_proficiency','attendance_rate')) for sid in schools)
    from .ranking import complete_traffic_years
    years=complete_traffic_years(m)
    counts=defaultdict(set)
    for sid,year in c.execute("SELECT entity,year FROM traffic WHERE scope='school' AND radius=500"):
        if year in years:counts[sid].add(year)
    four=sum(bool(years) and set(years)==counts[sid] and all((sid,k,p) in values for k in ('ela_proficiency','math_proficiency','attendance_rate')) for sid in schools)
    from .family import FULL,ESSENTIAL,SCHOOL_CORE
    from .store import coords
    usable={r['id'] for r in c.execute('SELECT id,lat,lon FROM schools') if coords(r['lat'],r['lon'])[0] is not None}
    four=sum(sid in usable and bool(years) and set(years)==counts[sid] and all((sid,k,p) in values for k in ('ela_proficiency','math_proficiency','attendance_rate')) for sid in schools)
    family_models={name:sum(all((sid,k,p) in values if k!='traffic' else (sid in usable and bool(years) and set(years)==counts[sid]) for k in weights) for sid in schools) for name,weights in [('family_full',FULL),('family_essential',ESSENTIAL),('school_core',SCHOOL_CORE)]}
    return {'family_models':family_models,'four_indicator_complete':four,'traffic_years':years,'release_id':m.get('release_id'),'mode':m.get('mode'),'period':p,'periods':periods,'schools':len(schools),'education_core_complete':core,'metrics':metrics,'regression':regression(schools,values,p,m.get('mode')),'note':'Unweighted medians of reporting schools, not student-weighted citywide rates. Missing values are not zero. Economic need is context for resource planning, never a ranking penalty.'}

def education_csv(c,period=None):
    m,schools,values,periods,p=evidence_rows(c,period);out=io.StringIO();w=csv.writer(out);w.writerow(['release_id','mode','school_id','school_name','borough','period','metric','unit','value','status','source_url','notes'])
    def cell(s):return "'"+s if isinstance(s,str) and s.lstrip().startswith(('=','+','-','@')) else s
    for sid,school in sorted(schools.items()):
        for k in POLICY_KEYS:
            r=values.get((sid,k,p));row=[m['release_id'],m['mode'],sid,school['name'],school['borough'],p,k,EDUCATION[k][1],r['value'] if r else None,'available' if r else 'not_comparable',r['source_url'] if r else None,r['notes'] if r else None];w.writerow([cell(s) for s in row])
    return out.getvalue()
