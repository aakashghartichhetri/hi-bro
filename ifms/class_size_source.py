"""June K–5 general education class size: reconcile publisher views, never average averages."""
import io,csv,hashlib,re
from collections import defaultdict,Counter
from openpyxl import load_workbook
from .ingest import grade_tokens
from .education_sources import exact_int
URL='https://infohub.nyced.org/docs/default-source/default-document-library/june-2024-25-class-size---school.xlsx'
SOURCE='https://infohub.nyced.org/reports/government-reports/class-size-reports'

def norm(s):return re.sub('[^a-z0-9]','',str(s or '').lower())
FIELDS={'dbn':{'dbn','schooldbn','districtboroughnumber'},'grade':{'grade','gradelevel'},'program':{'programtype','program','classtype'},'students':{'numberofstudents','numberofstudentsseatsfilled','students','totalstudents'},'classes':{'numberofclasses','numberofsections','classes','totalclasses'}}

def header(rows,extra=None):
    fields=dict(FIELDS,**(extra or {}))
    for i,line in enumerate(rows[:50]):
        h=[norm(v) for v in line];positions={k:[j for j,x in enumerate(h) if x in aliases] for k,aliases in fields.items()}
        if all(len(v)==1 for v in positions.values()):return rows[i+1:],{k:v[0] for k,v in positions.items()},[str(v or '') for v in line]
    return None

def grade(s):
    s=str(s or '').strip().upper()
    if s in ('K','0K','KG','KINDERGARTEN'):return 0
    if re.fullmatch('0?[1-5](?:\\.0+)?',s):return exact_int(s)
    return None

def exact_groups(rows,pos,buckets=False):
    groups={};seen=set()
    for row in rows:
        if not any(v is not None and str(v).strip() for v in row):continue
        if len(row)<=max(pos.values()):raise ValueError('Incomplete official class-size row')
        sid=str(row[pos['dbn']] or '').strip().upper();g=str(row[pos['grade']] or '').strip().upper();p=norm(row[pos['program']])
        if not re.fullmatch(r'\d{2}[A-Z]\d{3}',sid) or not g or not p:raise ValueError('Unexpected official class-size identity')
        key=(sid,g,p);token=key+(str(row[pos['bucket']]),) if buckets else key
        if token in seen:raise ValueError('Duplicate official class-size group or size bucket')
        seen.add(token)
        n,k=exact_int(row[pos['students']]),exact_int(row[pos['classes']])
        if not n or not k or n/k>100:raise ValueError('Invalid official class-size totals')
        old=groups.get(key,(0,0));groups[key]=(old[0]+n,old[1]+k)
    return groups

def parse(raw,school_grades,year=2025):
    official=False;reconciliation=None;headers={}
    if raw.startswith(b'PK'):
        wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
        try:
            by_name={norm(s.title):s for s in wb.worksheets}
            if 'k5average' in by_name and 'k5counts' in by_name:
                if year!=2025:raise ValueError('This official workbook adapter is scoped to June 2024–25')
                avg,counts=by_name['k5average'],by_name['k5counts'];name=avg.title
                a=header(list(avg.values),{'average':{'averageclasssize'}});b=header(list(counts.values),{'bucket':{'classsize'}})
                if not a or not b:raise ValueError('Official K–5 workbook headers changed')
                rows,pos,h=a;other,otherpos,otherh=b;headers={name:h,counts.title:otherh}
                totals=exact_groups(rows,pos);bucket_totals=exact_groups(other,otherpos,True)
                if not totals or totals!=bucket_totals:raise ValueError('K–5 Average and Counts sheets disagree; no records published')
                reconciliation={'average_sheet':name,'counts_sheet':counts.title,'groups':len(totals),'average_rows':len(rows),'count_rows':len(other),'passed':True}
                official=True
            else:
                tables=[(s.title,list(s.values)) for s in wb.worksheets]
        finally:wb.close()
    else:tables=[('CSV',list(csv.reader(io.StringIO(raw.decode('utf-8-sig')))))]
    if not official:
        matched=[]
        for name,rows in tables:
            h=header(rows)
            if h:matched.append((name,*h))
        if len(matched)!=1:raise ValueError('Expected one unambiguous K–5 class size detail table; inspect official workbook sheets')
        name,rows,pos,h=matched[0];headers[name]=h
    values=defaultdict(dict);observed=defaultdict(set);bad=set();seen=set();excluded=Counter()
    for row in rows:
        if len(row)<=max(pos.values()):continue
        sid=str(row[pos['dbn']] or '').strip().upper();program=norm(row[pos['program']]);g=grade(row[pos['grade']])
        if sid not in school_grades or g is None:continue
        observed[sid].add(g)
        if program not in ('gened','generaleducation','generaled'):continue
        if (sid,g) in seen:raise ValueError(f'Duplicate class-size school/grade general education row: {sid}/{g}')
        seen.add((sid,g))
        try:
            n,k=exact_int(row[pos['students']]),exact_int(row[pos['classes']])
            if not k or not n or n/k>100:raise ValueError('Invalid classroom denominator')
        except (ValueError,TypeError):bad.add(sid);excluded['invalid_grade_row']+=1;continue
        values[sid][g]=(n,k)
    result=[]
    for sid,gs in sorted(values.items()):
        expected=grade_tokens(school_grades[sid])&set(range(6))
        # Current admissions grade lists can be narrower than actual historical grade coverage.
        # Never silently publish only grade 5 as a schoolwide result when the workbook contains K–5.
        if official:expected|=observed[sid]
        if sid in bad or not expected or not expected<=set(gs):excluded['incomplete_grade_coverage']+=1;continue
        n=sum(gs[g][0] for g in expected);k=sum(gs[g][1] for g in expected)
        grade_labels=','.join('K' if g==0 else str(g) for g in sorted(expected))
        result.append((sid,'class_size',f'{year-1}–{year}',round(n/k,6),'available',URL if year==2025 else SOURCE,f'K–5 general education only; grades {grade_labels}; {n} students/seats, {k} classes. Students/seats divided by classes. June snapshot, not all program types.'+(' Average and Counts sheets reconciled; all observed regular K–5 grades and catalog-listed K–5 grades required.' if official else '')))
    if len(result)<2:raise ValueError('Insufficient valid K–5 class-size records')
    if official:
        excluded['no_general_education_rows']=len(set(observed)-set(values));excluded['no_regular_k5_workbook_rows']=len(set(school_grades)-set(observed))
    return result,{'available':len(result),'catalog_schools':len(school_grades),'excluded':dict(excluded),'sheet':name,'headers':headers,'sha256':hashlib.sha256(raw).hexdigest(),'year':year,'source_url':URL if year==2025 else SOURCE,'reconciliation':reconciliation,'scope':'K–5 general education; weighted by class counts; all observed regular grades and catalog-listed grades required' if official else 'K–5 general education; catalog-listed grades required'}
