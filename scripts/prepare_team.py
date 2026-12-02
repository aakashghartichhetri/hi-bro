#!/usr/bin/env python3
"""Preserve and stage the team's historical CSVs; never label them current."""
import argparse,csv,json,math,sys
from collections import defaultdict
from pathlib import Path
from audit_team_data import audit,normal

def class_size(path,school_ids):
    # Weighted by number of classes, not a mean of row averages. Restrict to
    # elementary grade rows and General Education to avoid overlapping totals.
    groups=defaultdict(lambda:[0,0]); seen=set(); rejected=0
    with path.open(encoding='utf-8-sig',newline='') as f:
        for raw in csv.DictReader(f):
            r={normal(k):str(v or '').strip() for k,v in raw.items()}; dbn=r.get('dbn','').upper(); grade=r.get('gradelevel',r.get('grade','')).upper(); program=r.get('programtype','').lower()
            if dbn not in school_ids or grade not in ('K','0K','1','01','2','02','3','03','4','04','5','05') or program not in ('gen ed','general education','general ed','gened'):continue
            key=(dbn,grade.lstrip('0'),program)
            # Exclude repeated grain rather than quietly double-counting.
            if key in seen: raise ValueError(f'Duplicate class-size grain {dbn}/{grade}/{program}; inspect raw data.')
            seen.add(key)
            try:
                n=float(r.get('numberofstudents',r.get('numberofstudentsseatsfilled',''))); c=float(r.get('numberofclasses',r.get('numberofsections','')))
                if not n.is_integer() or not c.is_integer() or n<0 or c<=0:raise ValueError
            except ValueError: rejected+=1;continue
            groups[dbn][0]+=int(n);groups[dbn][1]+=int(c)
    return groups,rejected

def middle_directory(path,school_ids):
    """Match exact DBNs only. Directory label is not underlying metric year."""
    values=defaultdict(set)
    with path.open(encoding='utf-8-sig',newline='') as f:
        for raw in csv.DictReader(f):
            r={normal(k):str(v or '').strip() for k,v in raw.items()};ident=r.get('schooldbn',r.get('dbn','')).upper()
            if ident not in school_ids:continue
            for col,metric in [('surveysafety','survey_safety'),('elaprof','ela_proficiency'),('mathprof','math_proficiency')]:
                text=r.get(col,'')
                # Do not guess whether a bare decimal is a fraction or percent.
                if not text.endswith('%'):continue
                try:v=float(text[:-1].strip())
                except ValueError:continue
                if math.isfinite(v) and 0<=v<=100:values[(ident,metric)].add(v)
            try:n=float(r.get('totalstudents',''))
            except ValueError:continue
            if n.is_integer() and n>=0:values[(ident,'enrollment')].add(n)
    return [(ident,metric,next(iter(v))) for (ident,metric),v in sorted(values.items()) if len(v)==1]

def stage(root,db,out):
    import sqlite3
    with sqlite3.connect(f'{db.resolve().as_uri()}?mode=ro',uri=True) as c: ids={x[0] for x in c.execute('SELECT id FROM schools')}
    out.mkdir(parents=True,exist_ok=True); report=audit(root); (out/'team-audit.json').write_text(json.dumps(report,indent=2)+'\n')
    files=[p for p in (root/'data').glob('*.csv') if '2021' in p.name and 'Average_Class_Size' in p.name]
    dest=out/'education-candidate.csv'; rejected=0; count=0
    with dest.open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['school_id','metric','period','value','status','source_url','notes'])
        if len(files)==1:
            groups,rejected=class_size(files[0],ids)
            for dbn,(n,c) in sorted(groups.items()):
                w.writerow([dbn,'class_size','2021–2022',round(n/c,2),'partial','https://infohub.nyced.org/reports/government-reports/class-size-reports','Historical team snapshot; K–5 general education rows only, weighted by class counts. Verify grain and coverage before approval.']);count+=1
        middle=[p for p in (root/'data').glob('*.csv') if '2021_DOE_Middle_School_Directory' in p.name]
        if len(middle)==1:
            for dbn,metric,v in middle_directory(middle[0],ids):
                w.writerow([dbn,metric,'2021 directory snapshot (metric year unspecified)',v,'partial','https://infohub.nyced.org/reports/admissions-and-enrollment/directory-data','Historical middle-school directory; exact DBN match to selected catalog. Underlying cohort and reporting year require review; do not interpret as current or elementary-only.']);count+=1
    print(f'Audited {len(report["files"])} files; staged {count} historical education candidates; {rejected} invalid numeric rows. No changes to live database. Review before copying education-candidate.csv into reviewed-education.csv.')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('--database',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();stage(a.root,a.database,a.output_dir)
