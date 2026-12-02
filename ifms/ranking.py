"""Transparent, cohort-relative comparisons. No predictive or safety ratings.

Each score uses a common metric definition and reporting window. Missing data
never becomes zero or a per-school reweighting. Scores are relative to the
whole filtered cohort (not the visible page), not to NYC or a probability.
"""
from collections import defaultdict, Counter
import math
import re
from .store import coords, safeurl
from . import family

METRICS = {
    'ela_proficiency': ('ELA proficiency', '%', True),
    'math_proficiency': ('Math proficiency', '%', True),
    'survey_safety': ('Positive safety survey responses', '%', True),
    'class_size': ('Average class size', 'students per class', False),
    'attendance_rate': ('Average student attendance', '%', True),
    'teacher_safety': ('Teacher safety survey favorable responses', '%', True),
    'traffic': ('Pedestrian-involved collisions within 500 m', 'reported collisions', False),
}
METRICS.update(family.EXTRA)
WEIGHTS = {
    'family_full':family.FULL,
    'family_essential':family.ESSENTIAL,
    'school_core':family.SCHOOL_CORE,
    'school_evidence':family.SCHOOL_EVIDENCE,
    'wellbeing':{'teacher_safety':60,'cafeteria_clear':20,'traffic':20},
    'family_trust':{'family_trust':100},
    'instruction':{'instruction_support':100},
    'growth':{'growth_ela':100},
    'whole_child': {'ela_proficiency':20,'math_proficiency':20,'teacher_safety':15,'attendance_rate':10,'class_size':10,'traffic':25},
    'core': {'ela_proficiency':25,'math_proficiency':25,'attendance_rate':25,'traffic':25},
    'attendance': {'attendance_rate':100},
    'teacher_climate': {'teacher_safety':100},
    'balanced': {'ela_proficiency': 20, 'math_proficiency': 20, 'survey_safety': 25, 'class_size': 15, 'traffic': 20},
    'learning': {'ela_proficiency': 50, 'math_proficiency': 50},
    'climate': {'survey_safety': 100},
    'class_size': {'class_size': 100},
    'traffic': {'traffic': 100},
}
LABELS = {'whole_child':'Six-indicator family match','core':'Four-indicator family match','attendance':'Student attendance','teacher_climate':'Teacher safety survey','balanced':'Balanced evidence match','learning':'Learning indicators','climate':'School climate survey','class_size':'Smaller class size','traffic':'Nearby traffic context','name':'School name'}
LABELS.update({'family_full':'Ten-indicator family match','family_essential':'Eight-indicator family match','school_core':'Four school indicators (no traffic)','school_evidence':'Learning & teaching evidence','wellbeing':'School, cafeteria & neighborhood context','family_trust':'Parent–teacher trust survey','instruction':'Instructional leadership survey','growth':'Matched-cohort ELA progress'})
SORTS = ('auto', 'family_match', *WEIGHTS, 'name')


def academic_period(value):
    """Accept explicit consecutive academic years; do not infer a year from text."""
    m = re.fullmatch(r'(\d{4})\s*[-–—/]\s*(\d{2}|\d{4})', str(value).strip())
    if not m:
        return None
    start = int(m[1]); end = int(m[2])
    if len(m[2]) == 2:
        end += start // 100 * 100
        if end < start:
            end += 100
    return f'{start}–{end}' if 1900 <= start < 2100 and end == start+1 else None


def valid_value(key, value):
    return isinstance(value,(int,float)) and math.isfinite(value) and value>=0 and (METRICS[key][1]!='%' or value<=100) and (key!='class_size' or value>0)


def complete_traffic_years(release):
    if release.get('mode') == 'demo':
        return sorted(set(release.get('years',[])))[-3:]
    return sorted({x['year'] for x in release.get('traffic_coverage',[]) if x.get('end_exclusive')==f"{x['year']+1}-01-01" and x['year'] in release.get('years',[])})[-3:]


def midranks(values, higher):
    """Midrank percentile with equal values assigned identical scores."""
    counts = Counter(values.values()); n = len(values); below = 0; points = {}
    for value in sorted(counts, reverse=not higher):
        count=counts[value]; points[value]=100*(below+count/2)/n; below+=count
    return {key:points[value] for key,value in values.items()}


def rank(c, rows, release, requested, priorities=None):
    if requested=='name':
        return rows, {'requested':'name','mode':'name','label':LABELS['name'],'ranked':0,'total':len(rows)}
    ids={r['id'] for r in rows}; years=complete_traffic_years(release)
    # One read for each table, not N requests. A bounded number of rows in a release.
    edu=defaultdict(dict); provenance={}; duplicates=set(); periods=set()
    for r in c.execute("SELECT school_id,metric,period,value,status,source_url,notes FROM education"):
        sid,key=r['school_id'],r['metric']; period=academic_period(r['period'])
        if sid not in ids or key not in METRICS or key=='traffic' or not period: continue
        token=(sid,key,period)
        # Duplicate aliases are ambiguous, even when one is suppressed.
        if token in edu or token in duplicates:
            edu.pop(token,None);duplicates.add(token);continue
        if r['status'] not in (('demo','available') if release.get('mode')=='demo' else ('available',)) or not valid_value(key,r['value']) or not safeurl(r['source_url']):
            duplicates.add(token);continue
        if release.get('mode')!='demo' and key in ('growth_ela','cafeteria_clear'):
            try:family.reviewed_record(key,r['value'],r['status'],r['source_url'],r['notes'])
            except ValueError:duplicates.add(token);continue
        edu[token]=r['value'];provenance[token]={'source_url':r['source_url'],'notes':r['notes']};periods.add(period)
    traffic=defaultdict(dict)
    for r in c.execute("SELECT entity,year,ped_crashes,crashes,child_injured FROM traffic WHERE scope='school' AND radius=500"):
        if r['entity'] in ids and r['year'] in years: traffic[r['entity']][r['year']]=dict(r)
    values={}; context={}
    for s in rows:
        sid=s['id']; t=traffic[sid]
        if years and coords(s.get('lat'),s.get('lon'))[0] is not None and all(y in t and 0<=t[y]['ped_crashes']<=t[y]['crashes'] and 0<=t[y]['child_injured'] for y in years):
            values[sid]=sum(t[y]['ped_crashes'] for y in years)
            context[sid]={'ped_crashes':values[sid], 'crashes':sum(t[y]['crashes'] for y in years), 'child_injured':sum(t[y]['child_injured'] for y in years), 'years':years,'radius':500}
    def candidates(mode, require_all=False):
        keys=WEIGHTS[mode]; ek=[k for k in keys if k!='traffic']; choices=sorted(periods,reverse=True) if ek else [None]
        cohorts=[]
        for period in choices:
            result={}
            for sid in ids:
                v={k:(values.get(sid) if k=='traffic' else edu.get((sid,k,period))) for k in keys}
                if all(x is not None for x in v.values()): result[sid]=v
            cohorts.append((period,result))
        # Prefer the latest common school year with >=2 comparable schools.
        # If none exists, expose the best available coverage but don't score it.
        return next(((p,r) for p,r in cohorts if len(r)>=2 and (not require_all or len(r)==len(ids))), max(cohorts,key=lambda pr:len(pr[1]),default=(None,{})))
    mode=requested; reason=None
    new_auto=False
    if mode=='family_match':
        # Latest year first, then richest model at that year; never per-school reweight.
        options=[]
        for candidate in ('family_full','family_essential','school_core','core','whole_child','balanced'):
            for p in sorted(periods,reverse=True):
                group={sid:{k:(values.get(sid) if k=='traffic' else edu.get((sid,k,p))) for k in WEIGHTS[candidate]} for sid in ids}
                group={sid:v for sid,v in group.items() if all(x is not None for x in v.values())}
                if len(group)>=2 and len(group)>=.8*len(ids):
                    options.append((p, candidate,group));break
        if options:
            period,mode,cohort=max(options,key=lambda x:(x[0],-('family_full','family_essential','school_core','core','whole_child','balanced').index(x[1])))
            new_auto=True
            if mode!='family_full':reason='Ten-indicator evidence is incomplete. Using the displayed common model; missing indicators are not estimated.'
        else:
            mode='traffic';reason='Comparable school evidence is unavailable for enough schools. Traffic context only, not a school-quality ranking.'
    if mode=='auto':
        # In live mode, use a common newest academic period with >=80% evidence coverage.
        # Missing schools stay visible, unscored; demo retains old default for regression continuity.
        possibilities=[]
        if release.get('mode')!='demo':
            for candidate in ('whole_child','core'):
                for p in sorted(periods,reverse=True):
                    keys=WEIGHTS[candidate]; group={sid:{k:(values.get(sid) if k=='traffic' else edu.get((sid,k,p))) for k in keys} for sid in ids}
                    group={sid:v for sid,v in group.items() if all(x is not None for x in v.values())}
                    if len(group)>=2 and len(group)>=.8*len(ids):possibilities.append((p,len(keys),candidate,group));break
        if possibilities:
            period,_,mode,cohort=max(possibilities,key=lambda x:(x[0],x[1]));new_auto=True
            if len(cohort)<len(ids):reason='At least 80% have common indicators; schools without complete evidence stay visible and unranked.'
        else:
            period, cohort=candidates('balanced',require_all=True)
            if len(cohort)>=2 and len(cohort)==len(ids): mode='balanced'
            else:
                mode='traffic';reason='Comparable education indicators are not available for enough matching schools. Showing nearby traffic context only, not overall school quality.'
    if not new_auto:period,cohort=candidates(mode,require_all=requested=='auto' and mode=='balanced')
    weights=WEIGHTS[mode]; n=len(cohort)
    if priorities is not None:
        chosen=family.customize(weights,priorities)
        if chosen is None:
            cohort={};n=0;weights={k:0 for k in weights};reason='None of your selected priorities has comparable evidence in this model. Change priorities or inspect source data.'
        else:weights=chosen
    scores={}; per_metric={k:midranks({sid:v[k] for sid,v in cohort.items()},METRICS[k][2]) for k in weights} if n>=2 else {}
    if n>=2:
        scores={sid:round(sum(weights[k]*per_metric[k][sid] for k in weights)/100,2) for sid in cohort}
    # Compare plausible weight choices, holding the cohort and raw values fixed.
    ranges={}
    if scores and len(weights)>1:
        scenarios=[dict(weights),{k:1 for k in weights}]
        for favored in weights:
            if favored in weights:scenarios.append({k:(2*v if k==favored else v) for k,v in weights.items()})
        for w in scenarios:
            ss={sid:round(sum(w[k]*per_metric[k][sid] for k in w)/sum(w.values()),2) for sid in scores}
            rankmap={};
            for i,x in enumerate(sorted(ss.values(),reverse=True),1):rankmap.setdefault(x,i)
            for sid,x in ss.items():ranges.setdefault(sid,[]).append(rankmap[x])
    panel_period=period or max(periods,default=None)
    ordered=sorted(rows,key=lambda s:(s['id'] not in scores,-scores.get(s['id'],0),s['name'].casefold(),s['id']))
    ranks={};previous=None
    for i,s in enumerate(ordered,1):
        sid=s['id'];score=scores.get(sid)
        if score is not None:
            if previous!=score: position=i
            ranks[sid]=position;previous=score
        # Even when unranked, show available context and explicitly missing components.
        components=[]
        for key,weight in weights.items():
            v=values.get(sid) if key=='traffic' else edu.get((sid,key,period))
            label,unit,higher=METRICS[key]
            components.append({'key':key,'label':label,'unit':unit,'value':v,'weight':weight,'higher_is_preferred':higher,'percentile':round(per_metric[key][sid],2) if sid in scores else None,'period':years if key=='traffic' else period, **({'source_url':'https://data.cityofnewyork.us/d/h9gi-nx95','notes':'Reported count, not adjusted for exposure.'} if key=='traffic' else provenance.get((sid,key,period),{}))})
        # Keep available context visible even when ranking cannot use it; same schoolwide period on every card.
        panel=[]
        for key in ('ela_proficiency','math_proficiency','attendance_rate','teacher_safety','class_size','survey_safety','growth_ela','instruction_support','family_trust','cafeteria_clear'):
            label,unit,_=METRICS[key];token=(sid,key,panel_period)
            panel.append({'key':key,'label':label,'unit':unit,'value':edu.get(token),'period':panel_period,**provenance.get(token,{})})
        s['indicators']=panel
        s['ranking']={'mode':mode,'rank':ranks.get(sid),'score':score,'components':components,'traffic_context':context.get(sid),'weight_sensitivity':{'best_rank':min(ranges[sid]),'worst_rank':max(ranges[sid]),'scenarios':len(ranges[sid])} if sid in ranges else None,'reason':None if score is not None else ('At least two comparable schools are needed.' if n<2 else 'One or more comparable indicators are unavailable.')}
    return ordered, {'requested':requested,'mode':mode,'label':LABELS[mode],'ranked':len(scores),'total':len(ids),'comparable':n,'education_period':period,'traffic_years':years,'radius':500,'weights':weights,'fallback_reason':reason,'priorities':list(priorities) if priorities is not None else None,'category_weights':{family.CATEGORIES[g]:sum(v for k,v in weights.items() if family.KEY_GROUP.get(k)==g) for g in range(5)},'method':'cohort-midrank-v3','note':'Relative match within these search results, not an overall school grade, prediction, safety rating or admission guarantee. Reported collision counts are not adjusted for exposure. Scores change with filters and preference. Academic values describe reported schoolwide participants, not the grade searched or causal school effectiveness. Weight sensitivity is not statistical confidence.'}
