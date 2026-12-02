"""Prepare reviewed facility-linked inspection evidence from official CSV.
No fuzzy matching. One visit = facility ID + inspection date. Only observed visits.
The publisher's rolling active-facility snapshot is not a historical census.
"""
import csv, hashlib, json, re
from collections import defaultdict,Counter
from datetime import date,datetime
from pathlib import Path
from .store import safeurl
from .family import reviewed_record
SOURCE='https://data.cityofnewyork.us/d/5ery-qagt'
FIELDS=['school_id','metric','period','value','status','source_url','notes']
def norm(s):return re.sub(r'[^a-z0-9]','',str(s or '').lower())
def pick(headers,aliases):
    matches=[h for h in headers if norm(h) in aliases]
    if len(matches)!=1:raise ValueError(f'Expected exactly one column from {sorted(aliases)}; got {matches}')
    return matches[0]
def day(v):
    try:return date.fromisoformat(v[:10])
    except ValueError:return datetime.strptime(v,'%m/%d/%Y').date()
def prepare(raw_path,crosswalk_path,year,school_ids):
    """Crosswalk explicitly reviewed, complete active facility set per school.
    Multiple schools may share a facility; multiple facilities per school allowed.
    """
    mapping=defaultdict(set); facilities=set(); links=set()
    with open(crosswalk_path,encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            sid=row['school_id'].strip().upper();fid=row['record_id'].strip();source=row['source_url'].strip();note=row['notes'].strip()
            if sid not in school_ids or not re.fullmatch(r'[0-9A-Za-z_-]{1,50}',fid) or not safeurl(source) or not note or row['review_status']!='verified_complete':raise ValueError('Invalid/unreviewed facility crosswalk; confirm all facilities for each school.')
            if (sid,fid) in links:raise ValueError('Duplicate crosswalk link')
            links.add((sid,fid));mapping[sid].add(fid);facilities.add(fid)
    if not mapping:raise ValueError('No reviewed facility links')
    visits=defaultdict(set);bad_facility=set();seen=Counter();source_rows=0
    with open(raw_path,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f);heads=reader.fieldnames or []
        fidcol=pick(heads,{'recordid','camis'});daycol=pick(heads,{'inspectiondate'});codecol=pick(heads,{'code','violationcode'});levelcol=pick(heads,{'level','criticallevel'});desc_cols=[h for h in heads if norm(h) in ('violationdescription','description')];desc_col=desc_cols[0] if len(desc_cols)==1 else None
        if len(desc_cols)>1:raise ValueError('Ambiguous violation description columns')
        for r in reader:
            source_rows+=1;fid=r[fidcol].strip()
            if fid not in facilities:continue
            try:d=day(r[daycol].strip())
            except (ValueError,TypeError):bad_facility.add(fid);continue
            if not date(year-1,7,1)<=d<date(year,7,1):continue
            code=r[codecol].strip();level=norm(r[levelcol]);state=None
            if not code and level in ('','notapplicable','naviolation','noviolations','nocitation','na') and (not desc_col or norm(r[desc_col]) in ('','noviolations','noviolationscited','nocitation','notapplicable','na')):state='clear'
            elif code and level=='critical':state='critical'
            elif code and level in ('general','noncritical','notcritical'):state='general'
            if state is None:bad_facility.add(fid);continue
            visits[fid,d].add((code,state));seen[fid]+=1
    visit_index=defaultdict(list)
    for (fid,d),items in visits.items():
        states={v[1] for v in items}
        if 'clear' in states and len(states)>1:bad_facility.add(fid)
        visit_index[fid].append((d,states))
    excluded=Counter();rows=[];period=f'{year-1}–{year}'
    for sid,fids in sorted(mapping.items()):
        if fids&bad_facility or any(not visit_index[f] for f in fids):excluded['unknown_or_unobserved_facility']+=1;continue
        all_visits=[v for fid in fids for v in visit_index[fid]];n=len(all_visits);clear=sum('critical' not in v[1] for v in all_visits)
        if n<2:excluded['fewer_than_two_visits']+=1;continue
        notes=f'definition=critical_free_inspections; facility_crosswalk=reviewed; visits={n}; clear={clear}; window={year-1}-07-01/{year}-07-01; Latest observed inspection {max(v[0] for v in all_visits)}. Active-facility snapshot, not all historical visits.'
        value=round(100*clear/n,6);reviewed_record('cafeteria_clear',value,'available',SOURCE,notes)
        rows.append(dict(zip(FIELDS,[sid,'cafeteria_clear',period,value,'available',SOURCE,notes])))
    return rows,{'source_url':SOURCE,'reporting_year':year,'source_rows':source_rows,'reviewed_schools':len(mapping),'available_schools':len(rows),'excluded':dict(excluded),'source_sha256':hashlib.sha256(Path(raw_path).read_bytes()).hexdigest(),'crosswalk_sha256':hashlib.sha256(Path(crosswalk_path).read_bytes()).hexdigest(),'note':'Counts observed distinct facility-date visits, not violation rows; manual crosswalk and completeness must be verified.'}
