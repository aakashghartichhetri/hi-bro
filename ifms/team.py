"""Only aggregate, bounded, non-personal audit metadata is published."""
import json,re
from pathlib import Path

def import_audit(c,path):
    if not path or not Path(path).exists(): return
    obj=json.loads(Path(path).read_text(encoding='utf-8'))
    files=[]
    for f in obj.get('files',[]):
        if len(files)>=100: raise ValueError('Too many team audit files')
        rows=f.get('rows'); sha=f.get('sha256',''); path=Path(f.get('path','')).name
        if type(rows) is not int or rows<0 or not re.fullmatch('[0-9a-f]{64}',sha): raise ValueError('Invalid team audit file manifest')
        files.append({'file':path,'rows':rows,'sha256':sha,'kind':f.get('kind','unknown'),'observed_year_rows':f.get('observed_year_rows',{}),'under18_label':bool(f.get('under18_label'))})
    pairs=[]
    for p in obj.get('collision_pairs',[]):
        n=p['distinct_person_collision_ids']; matched=p['matched']; unmatched=p['unmatched']
        if not all(type(x) is int and x>=0 for x in (n,matched,unmatched)) or matched+unmatched!=n: raise ValueError('Invalid team collision audit counts')
        pairs.append({'crashes':Path(p['crashes']).name,'persons':Path(p['persons']).name,'distinct_person_collision_ids':n,'matched':matched,'unmatched':unmatched})
    c.execute('INSERT INTO provenance VALUES (?,?)',('team',json.dumps({'state':'historical_audit','files':files,'collision_pairs':pairs,'note':'Team snapshots may overlap and may have incomplete coverage. Historical records were not added to live denominators. Audit is not publication approval.'})))
