"""Family evidence model. No demographic or economic-need penalty.
Optional indicators have explicit definitions; unavailable records stay unavailable.
"""
from math import isfinite
from urllib.parse import urlsplit
import re

EXTRA = {
 'growth_ela': ('Grade 3→5 ELA progress (starting Level 2)', '%', True),
 'instruction_support': ('Teacher survey: instructional leadership', '%', True),
 'family_trust': ('Parent survey: parent–teacher trust', '%', True),
 'cafeteria_clear': ('Inspections without recorded critical violations', '%', True),
}
CATEGORIES=('Learning','Teaching & classes','Safety & health','Family & engagement','Neighborhood')
KEY_GROUP={'growth_ela':0,'ela_proficiency':0,'math_proficiency':0,'instruction_support':1,'class_size':1,'teacher_safety':2,'survey_safety':2,'cafeteria_clear':2,'attendance_rate':3,'family_trust':3,'traffic':4}
FULL={'growth_ela':15,'ela_proficiency':10,'math_proficiency':10,'instruction_support':12,'class_size':8,'teacher_safety':15,'cafeteria_clear':5,'attendance_rate':8,'family_trust':7,'traffic':10}
# Deliberately named alternatives, not per-school imputation or reweighting.
ESSENTIAL={'ela_proficiency':17,'math_proficiency':18,'instruction_support':12,'class_size':8,'teacher_safety':20,'attendance_rate':8,'family_trust':7,'traffic':10}
SCHOOL_CORE={'ela_proficiency':25,'math_proficiency':25,'teacher_safety':25,'attendance_rate':25}
SCHOOL_EVIDENCE={'growth_ela':30,'ela_proficiency':15,'math_proficiency':15,'instruction_support':24,'class_size':16}
PRESETS={'balanced':(35,20,20,15,10),'learning':(55,20,10,10,5),'wellbeing':(20,15,40,10,15),'attention':(25,40,20,10,5),'neighborhood':(20,15,25,10,30)}
DEFINITIONS={
 'growth_ela':'Matched students starting at ELA Level 2 in grade 3 who reach Level 3/4 in grade 5; elementary 3→5 cohort only. Not schoolwide growth or causal effectiveness.',
 'instruction_support':'Published favorable teacher responses on instructional leadership; a perception proxy, not direct teacher effectiveness.',
 'family_trust':'Published favorable parent responses on parent–teacher trust; respondents are not necessarily representative of all families.',
 'cafeteria_clear':'Share of recorded, reviewed inspection events without a critical citation in the specified academic year; not a health guarantee.',
}

def parse_priorities(raw):
    if not re.fullmatch(r'[0-9]{1,3}(?:,[0-9]{1,3}){4}',raw or ''):raise ValueError('Provide five comma-separated whole-number priorities (0–100).')
    w=tuple(map(int,raw.split(',')))
    if max(w)>100 or not sum(w):raise ValueError('Priorities must be 0–100 and at least one must be positive.')
    return w

def customize(weights, priorities):
    """Largest-remainder integer allocation; same complete cohort even with zero weights."""
    group_total={g:sum(v for k,v in weights.items() if KEY_GROUP.get(k)==g) for g in range(5)}
    active=sum(priorities[g] for g in range(5) if group_total[g])
    if not active:return None
    raw={k:100*priorities[KEY_GROUP[k]]*v/(active*group_total[KEY_GROUP[k]]) for k,v in weights.items()}
    out={k:int(v) for k,v in raw.items()}
    for k in sorted(raw,key=lambda k:(-(raw[k]-out[k]),k))[:100-sum(out.values())]:out[k]+=1
    return out

def reviewed_record(key,value,status,source,notes):
    """New sensitive aggregate definitions require explicit reviewed evidence.
    This is a contract check, not proof that the operator's source is authentic.
    """
    if key not in ('growth_ela','cafeteria_clear','incident_rate') or status!='available':return
    host=(urlsplit(source).hostname or '').lower()
    allowed=(host=='nysed.gov' or host.endswith('.nysed.gov') or host=='nyced.org' or host.endswith('.nyced.org') or host=='nycenet.edu' or host.endswith('.nycenet.edu') or host in ('data.cityofnewyork.us','www.schools.nyc.gov','infohub.nyced.org'))
    if key=='growth_ela':
        n=re.search(r'\bdenominator=(\d+)\b',notes);num=re.search(r'\bnumerator=(\d+)\b',notes)
        if not allowed or 'definition=ela_grade3_level2_to_grade5_level34' not in notes or not n or not num or int(n[1])<15 or int(num[1])>int(n[1]) or abs(value-100*int(num[1])/int(n[1]))>.051:
            raise ValueError('Growth requires reviewed grade 3→5 matched-cohort numerator/denominator (n≥15), official source and explicit definition.')
    elif key=='cafeteria_clear':
        n=re.search(r'\bvisits=(\d+)\b',notes);num=re.search(r'\bclear=(\d+)\b',notes)
        if host!='data.cityofnewyork.us' or 'definition=critical_free_inspections' not in notes or 'facility_crosswalk=reviewed' not in notes or not n or not num or int(n[1])<2 or int(num[1])>int(n[1]) or abs(value-100*int(num[1])/int(n[1]))>.051:
            raise ValueError('Cafeteria scoring requires reviewed facility linkage and at least two distinct inspection visits with explicit denominator.')
    else:
        n=re.search(r'\benrollment=(\d+)\b',notes);num=re.search(r'\bincidents=(\d+)\b',notes)
        if not allowed or 'definition=reported_incidents_per_100_enrolled' not in notes or not n or not num or int(n[1])<1 or abs(value-100*int(num[1])/int(n[1]))>.051:
            raise ValueError('Incident rate requires same-period reviewed incident count and enrollment denominator, official source and explicit definition.')

FIT={
 'fit_stem':'STEM enrichment', 'fit_arts':'Arts or music enrichment', 'fit_dual_language':'Dual-language program',
 'fit_after_school':'After-school program', 'fit_accessible':'Documented accessible entrance', 'fit_special_ed':'Documented special education services',
}

def fit_records(c,mode):
    """Only explicit reviewed 0/1 program facts, with a common newest period.
    Unknown is not false. A documented service is not admission or IEP eligibility.
    """
    from .ranking import academic_period
    rows={};duplicates=set();periods=set()
    for r in c.execute("SELECT * FROM education WHERE metric LIKE 'fit_%'"):
        p=academic_period(r['period']);k=r['metric'];token=(r['school_id'],k,p)
        if not p or k not in FIT:continue
        periods.add(p)
        if token in rows or token in duplicates:rows.pop(token,None);duplicates.add(token);continue
        if r['status'] not in (('available','demo') if mode=='demo' else ('available',)) or r['value'] not in (0,1):duplicates.add(token);continue
        rows[token]=dict(r)
    latest=max(periods,default=None)
    return latest,{(sid,k):r for (sid,k,p),r in rows.items() if p==latest}
