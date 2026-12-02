"""School Quality Reports public aggregate importer; exact code + label, no inferred units.
The API's metric catalogue is discovered first. Ambiguous labels are withheld.
No names, individual pupils, or demographic subgroup outcomes enter the score.
"""
import csv, hashlib, io, json, math, os, re
from collections import Counter, defaultdict
from pathlib import Path
from .store import now

URL='https://data.cityofnewyork.us/resource/dnpx-dfnc.json'
SOURCE='https://data.cityofnewyork.us/Education/School-Quality-Reports-Data/dnpx-dfnc'
GUIDE='https://infohub.nyced.org/reports/students-and-schools/school-quality/school-quality-reports-and-resources/educator-guide-to-school-quality-guide'
COLS=('dbn','school_year','report_year','report_type','school_type','metric_variable_name','metric_display_name','metric_value','number_of_students')
# Exact normalized labels only. Do not select proficiency ratings or subgroup values.
def norm(v): return re.sub(r'[^a-z0-9]+',' ',str(v or '').lower()).strip()
LABELS={
 'ela_proficiency': ['ELA Percent Proficient','ELA Percent at Level 3 or 4','ELA Percent at Levels 3 and 4','Percentage of Students at Proficiency (Level 3 or 4): ELA','Percentage of Students Scoring at Levels 3 or 4 in ELA','ELA Percent Proficient (All Students)','ELA Percent at Level 3 or 4 (All Students)','ELA - Percent at Level 3 or 4','ELA - Percent Proficient','Percentage of Students at Proficiency (Level 3 or 4) - ELA','Percent of Students at Proficiency (Level 3 or 4): ELA','Percent of Students at Proficiency (Level 3 or 4) - ELA','Percentage of Students at Proficiency: ELA','Percent Proficient, ELA','Student Proficiency, ELA - Percent at Level 3 or 4','Percentage of Students at Level 3 or 4 - ELA','Percentage of Students at Level 3 or 4: ELA','Percentage of Students at Level 3 or 4, ELA','Percent of Students at Level 3 or 4 - ELA','ELA - Percentage of Students at Level 3 or 4','ELA - Percentage of Students at Proficiency (Level 3 or 4)'],
 'math_proficiency':['Math Percent Proficient','Math Percent at Level 3 or 4','Math Percent at Levels 3 and 4','Percentage of Students at Proficiency (Level 3 or 4): Math','Percentage of Students Scoring at Levels 3 or 4 in Math','Math Percent Proficient (All Students)','Math Percent at Level 3 or 4 (All Students)','Math - Percent at Level 3 or 4','Math - Percent Proficient','Percentage of Students at Proficiency (Level 3 or 4) - Math','Percent of Students at Proficiency (Level 3 or 4): Math','Percent of Students at Proficiency (Level 3 or 4) - Math','Percentage of Students at Proficiency: Math','Percent Proficient, Math','Student Proficiency, Math - Percent at Level 3 or 4','Percentage of Students at Level 3 or 4 - Math','Percentage of Students at Level 3 or 4: Math','Percentage of Students at Level 3 or 4, Math','Percent of Students at Level 3 or 4 - Math','Math - Percentage of Students at Level 3 or 4','Math - Percentage of Students at Proficiency (Level 3 or 4)'],
 'attendance_rate':['Average Student Attendance','Average Student Attendance (EMS)','Attendance Rate (EMS)','Average Student Attendance Rate'],
 'teacher_safety':['Safety (Teachers)','Safety - Teachers','Safety Teachers','Safety - Teacher Survey','Safety (Teacher)','Safety Percent Favorable (Teachers)','Safety Percent Positive (Teachers)','Teacher Safety Percent Favorable'],
 'economic_need':['Economic Need Index','Economic Need Index (ENI)'],
 'instruction_support':['Instructional Leadership (Teachers)','Instructional Leadership - Teachers','Instructional Leadership Teachers','Instructional Leadership Percent Favorable (Teachers)','Teacher Instructional Leadership Percent Favorable'],
 'family_trust':['Parent-Teacher Trust (Parents)','Parent-Teacher Trust - Parents','Parent Teacher Trust Parents','Parent-Teacher Trust Percent Favorable (Parents)','Parent-Teacher Trust'],
 'chronic_absenteeism':['Chronic Absenteeism Rate','Percent Chronically Absent','Percentage of Students Chronically Absent'],
}
LABELS={k:{norm(x) for x in v} for k,v in LABELS.items()}
CORE=('ela_proficiency','math_proficiency','attendance_rate')
EMS={'ems','elementary middle and k 8','elementary middle and k 8 schools','elementary and middle schools','elementary middle schools','elementary middle','elementary and middle','elementary middle school','elementary middle k 8'}

def exact_int(v):
    s=str(v).strip()
    if not re.fullmatch(r'\d+(?:\.0+)?',s): raise ValueError('Expected a nonnegative integer')
    return int(s.split('.')[0])

def literal(v):
    if not isinstance(v,str) or not v or len(v)>200 or any(ord(c)<32 for c in v): raise ValueError('Invalid source catalogue token')
    return "'"+v.replace("'","''")+"'"

def get(client, params):
    from .ingest import request
    headers={}
    if os.getenv('SOCRATA_APP_TOKEN'):headers['X-App-Token']=os.environ['SOCRATA_APP_TOKEN']
    r=request(client,URL,params=params,headers=headers).json()
    if not isinstance(r,list) or any(not isinstance(x,dict) for x in r):raise ValueError('School Quality Reports response is not a row array')
    return r

def catalog(client,year):
    rows=get(client,{'$select':'report_type,metric_variable_name,metric_display_name,count(*) as n','$where':f'report_year = {year}','$group':'report_type,metric_variable_name,metric_display_name','$order':'report_type,metric_variable_name,metric_display_name','$limit':50000})
    if not rows or len(rows)>=50000:raise ValueError('Empty or truncated SQR metric catalogue')
    return rows

def choose(catalogue, mapping=None):
    types={r.get('report_type') for r in catalogue if norm(r.get('report_type')) in EMS}
    if len(types)!=1:raise ValueError('Expected one elementary/middle report type; inspect education-source-catalog.json')
    report_type=types.pop(); candidates=defaultdict(set)
    for r in catalogue:
        if r.get('report_type')!=report_type:continue
        code=r.get('metric_variable_name');label=r.get('metric_display_name')
        if not isinstance(code,str) or not isinstance(label,str):continue
        for key,aliases in LABELS.items():
            if norm(label) not in aliases:continue
            # Attendance code is independently documented; otherwise require exact label.
            if key=='attendance_rate' and code!='attendance_k8_all':continue
            candidates[key].add((code,label))
    selected={k:next(iter(v)) for k,v in candidates.items() if len(v)==1}
    if mapping:
        # Explicit operator-reviewed definitions must be exact catalogue entries.
        for key,v in mapping.items():
            if key not in LABELS or not isinstance(v,dict) or set(v)!={'code','label'}:raise ValueError('Invalid reviewed mapping')
            pair=(v['code'],v['label'])
            if not any(r.get('report_type')==report_type and (r.get('metric_variable_name'),r.get('metric_display_name'))==pair for r in catalogue):raise ValueError('Reviewed mapping not in current official catalogue')
            selected[key]=pair
    if len({v[0] for v in selected.values()})!=len(selected):raise ValueError('One publisher variable cannot represent two indicators')
    return report_type,selected,{k:sorted(v) for k,v in candidates.items() if len(v)>1}

def fetch_rows(client,year,report_type,selected):
    # Each metric has a bounded result set, grouped query counts reconciled before/after.
    rows=[]
    for key,(code,label) in selected.items():
        where=f'report_year = {year} AND report_type = {literal(report_type)} AND metric_variable_name = {literal(code)} AND metric_display_name = {literal(label)}'
        def count():
            result=get(client,{'$select':'count(*) as n','$where':where})
            if len(result)!=1:raise ValueError('Invalid SQR count response')
            return exact_int(result[0]['n'])
        before=count()
        if not 0<before<10000:raise ValueError(f'Unexpected SQR row count for {key}: {before}')
        result=get(client,{'$select':','.join(COLS),'$where':where,'$order':'dbn,school_type','$limit':10000})
        if len(result)!=before or count()!=before:raise ValueError(f'SQR publisher changed or returned incomplete rows for {key}')
        if any(r.get('report_type')!=report_type or (r.get('metric_variable_name'),r.get('metric_display_name'))!=(code,label) or exact_int(r.get('report_year'))!=year for r in result):raise ValueError(f'SQR response scope mismatch for {key}')
        rows.extend(result)
    return rows

def parse_rows(rows, year, report_type, selected, ids):
    keys={v:k for k,v in selected.items()}; seen=set(); rejected=Counter(); records={}; counts=Counter()
    for r in rows:
        pair=(r.get('metric_variable_name'),r.get('metric_display_name'))
        if pair not in keys or r.get('report_type')!=report_type:continue
        key=keys[pair]; sid=str(r.get('dbn','')).strip().upper()
        if sid not in ids:continue
        if exact_int(r.get('report_year'))!=year or exact_int(r.get('school_year'))!=year-1:raise ValueError('SQR reporting year mismatch')
        token=(sid,key)
        if token in seen:raise ValueError(f'Ambiguous duplicate SQR record {sid} / {key}')
        seen.add(token)
        raw=r.get('metric_value'); n=r.get('number_of_students'); status='available'
        if raw is None or str(raw).strip().lower() in ('','na','n/a','null','s','suppressed','-','—','<95%','>95%','over 95%','above 95%'):
            status='not_available';value=None;rejected[key]+=1
        else:
            try:value=float(raw)
            except (ValueError,TypeError):raise ValueError(f'Unexpected SQR metric format: {key}')
            # These variables are proportions. Never infer 0–1 vs 0–100 per row.
            if not math.isfinite(value) or not 0<=value<=1:raise ValueError(f'SQR proportion out of range: {key}; inspect publisher units')
            if (key in CORE and n is not None and str(n).strip() and exact_int(n)<15) or (key in ('teacher_safety','instruction_support','family_trust') and n is not None and str(n).strip() and exact_int(n)<5) or (key=='economic_need' and value>.95):
                status='suppressed';value=None;rejected[key]+=1
            else:
                value=round(value*100,6);counts[key]+=1
        notes=f'SQR EMS schoolwide aggregate; publisher variable {pair[0]} ({pair[1]}); proportion converted to percent; reported school type: {r.get("school_type") or "not specified"}.'
        if n is not None and str(n).strip() and re.fullmatch(r'\d+(?:\.0+)?',str(n)) and exact_int(n)>=15:notes+=f' Published denominator: {exact_int(n)}.'
        else:notes+=' No usable denominator supplied; do not infer a sample size.'
        records[token]=(sid,key,f'{year-1}–{year}',value,status,SOURCE,notes)
    common=sum(all((sid,k) in records and records[sid,k][4]=='available' for k in CORE) for sid in ids)
    return list(records.values()),{'catalog_schools':len(ids),'available':dict(counts),'unavailable_rows':dict(rejected),'core_complete_schools':common,'core_coverage_pct':round(100*common/len(ids),2) if ids else 0}

def local_rows(path):
    raw=Path(path).read_bytes();reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if not set(COLS)<=set(reader.fieldnames or []):raise ValueError('CSV must be the SQR long-format official export with required API fields')
    rows=list(reader);return rows,hashlib.sha256(raw).hexdigest()

def acquire(c,client,year=2025,local=None,mapping=None,diagnostics=None):
    ids={r[0] for r in c.execute('SELECT id FROM schools')};diag=Path(diagnostics) if diagnostics else None
    if local:
        allrows,source_hash=local_rows(local); subset=[r for r in allrows if exact_int(r.get('report_year'))==year]
        cat=[dict(zip(('report_type','metric_variable_name','metric_display_name'),v)) for v in sorted({(r['report_type'],r['metric_variable_name'],r['metric_display_name']) for r in subset})]
    else:cat=catalog(client,year)
    if diag:diag.mkdir(parents=True,exist_ok=True);(diag/'education-source-catalog.json').write_text(json.dumps(cat,indent=2)+'\n')
    rt,selected,ambiguous=choose(cat,mapping)
    report={'source_url':SOURCE,'guide_url':GUIDE,'report_year':year,'report_type':rt,'selected':{k:{'code':v[0],'label':v[1]} for k,v in selected.items()},'ambiguous':ambiguous,'retrieved_at':now(),'input':'operator official CSV' if local else 'publisher API'}
    if not set(CORE)<=set(selected):
        report.update(state='not_published',reason='Required core metric definitions missing or ambiguous')
        if diag:(diag/'education-sync.json').write_text(json.dumps(report,indent=2)+'\n')
        raise ValueError('SQR core metric mapping incomplete; inspect education-source-catalog.json and education-sync.json. No records published.')
    rows=subset if local else fetch_rows(client,year,rt,selected)
    records,coverage=parse_rows(rows,year,rt,selected,ids);report.update(coverage)
    report['source_sha256']=source_hash if local else hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    # A partial, valid source is still useful, but an almost empty/wrong schema must not replace data.
    if not ids or coverage['core_complete_schools']<2 or coverage['core_coverage_pct']<50:
        report.update(state='not_published',reason='Fewer than half of roster schools have all three education core values')
        if diag:(diag/'education-sync.json').write_text(json.dumps(report,indent=2)+'\n')
        raise ValueError('SQR core coverage below publication floor (50%); inspect education-sync.json')
    report['state']='validated';report['records']=len(records)
    if diag:(diag/'education-sync.json').write_text(json.dumps(report,indent=2)+'\n')
    return records,report

def compare_publication(export_rows,publisher_records):
    """Compare source-owned available SQR values in the same period, not reviewed metrics."""
    local={(r['school_id'],r['metric']):float(r['value']) for r in export_rows if r['source_url']==SOURCE and r['status']=='available'}
    fresh={(r[0],r[1]):r[3] for r in publisher_records if r[4]=='available'}
    mismatches=[{'school_id':s,'metric':k,'published':v,'publisher':fresh.get((s,k))} for (s,k),v in sorted(local.items()) if (s,k) not in fresh or abs(v-fresh[s,k])>1e-6]
    # New publisher data for an unreported local metric is also a snapshot revision.
    all_local={(r['school_id'],r['metric']):r for r in export_rows}
    for (sid,k),v in sorted(fresh.items()):
        r=all_local.get((sid,k))
        if r and r['status']!='available':mismatches.append({'school_id':sid,'metric':k,'published':None,'publisher':v})
    verified_by_metric=Counter(k for (s,k) in local if (s,k) in fresh and abs(local[s,k]-fresh[s,k])<=1e-6)
    return {'passed':bool(local) and not mismatches and all(verified_by_metric[k]>0 for k in CORE),'checked':len(local),'by_metric':dict(verified_by_metric),'mismatch_count':len(mismatches),'mismatches':mismatches[:100],'note':'Re-fetches official aggregate values for SQR-owned rows. Reviewed non-SQR and class-size records require separate source review.'}
