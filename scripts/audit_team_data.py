#!/usr/bin/env python3
"""Read-only audit of the original team CSVs. No publication or changes to inputs."""
import argparse
import csv
import hashlib
import json
import re
import sqlite3
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path


def normal(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


def parsed_year(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).year
    except ValueError:
        for fmt in ('%m/%d/%Y', '%m/%d/%Y %H:%M:%S', '%m/%d/%Y %I:%M:%S %p'):
            try:
                return datetime.strptime(s, fmt).year
            except ValueError:
                pass
    return None


def audit(root):
    report = {'root': str(root), 'files': [], 'collision_pairs': [],
              'publication_approved': False,
              'note': 'Observed rows and years only; not a completeness certification. IDs are exact text. No raw person rows exported.'}
    with tempfile.TemporaryDirectory() as td, sqlite3.connect(Path(td)/'audit.sqlite') as db:
        db.execute('CREATE TABLE keys (file INTEGER, id TEXT, PRIMARY KEY(file,id)) WITHOUT ROWID')
        db.execute('CREATE TABLE links (file INTEGER, id TEXT, PRIMARY KEY(file,id)) WITHOUT ROWID')
        paths = sorted(p for p in root.rglob('*.csv') if p.is_file() and not any(x in ('.git','.venv','node_modules') for x in p.relative_to(root).parts))
        for i,p in enumerate(paths):
            relative = str(p.relative_to(root)); lower = relative.lower()
            info = {'path': relative, 'bytes':p.stat().st_size, 'rows':0, 'malformed_rows':0}
            with p.open('rb') as f:
                info['sha256'] = hashlib.file_digest(f,'sha256').hexdigest()
            with p.open(encoding='utf-8-sig',newline='') as f:
                reader=csv.reader(f,strict=True); headers=next(reader,[]); names=[normal(x) for x in headers]
                if not names or len(names)!=len(set(names)):
                    raise ValueError(f'Empty or duplicate normalized headers: {relative}')
                cols={k:j for j,k in enumerate(names)}; info['columns']=headers
                kind='person' if 'collisionid' in cols and 'uniqueid' in cols and 'persontype' in cols else 'crash' if 'collisionid' in cols and 'numberofpedestriansinjured' in cols else 'education_or_other'
                info['kind']=kind; info['under18_label']=('under18' in lower or 'under_18' in lower)
                key='uniqueid' if kind=='person' else 'collisionid' if kind=='crash' else None
                date_col=next((k for k in ('crashdate','inspectiondate','lastinspection','createddate') if k in cols),None)
                years=Counter(); types=Counter(); duplicates=missing=bad_dates=0; blank=Counter()
                for row in reader:
                    info['rows']+=1
                    if len(row)!=len(headers): info['malformed_rows']+=1;continue
                    if date_col:
                        v=row[cols[date_col]].strip(); y=parsed_year(v)
                        if y is not None: years[y]+=1
                        elif v: bad_dates+=1
                        else: blank[date_col]+=1
                    if key:
                        ident=row[cols[key]]
                        if not ident.strip(): missing+=1
                        else:
                            types['digits_only' if ident.isascii() and ident.isdigit() else 'other_text']+=1
                            if db.execute('INSERT OR IGNORE INTO keys VALUES (?,?)',(i,ident)).rowcount==0: duplicates+=1
                    if kind=='person':
                        ident=row[cols['collisionid']]
                        if ident.strip(): db.execute('INSERT OR IGNORE INTO links VALUES (?,?)',(i,ident))
                db.commit(); info.update(observed_year_rows=dict(sorted(years.items())),unparsed_dates=bad_dates,blank_dates=sum(blank.values()),candidate_key=key,missing_keys=missing if key else None,duplicate_keys=duplicates if key else None,identifier_types=dict(types))
            report['files'].append(info)
        for i,c in enumerate(report['files']):
            if c['kind']!='crash': continue
            for j,p in enumerate(report['files']):
                if p['kind']!='person': continue
                n=db.execute('SELECT count(*) FROM links WHERE file=?',(j,)).fetchone()[0]
                matched=db.execute('SELECT count(*) FROM links l JOIN keys k ON k.file=? AND k.id=l.id WHERE l.file=?',(i,j)).fetchone()[0]
                report['collision_pairs'].append({'crashes':c['path'],'persons':p['path'],'distinct_person_collision_ids':n,'matched':matched,'unmatched':n-matched})
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('root',type=Path);parser.add_argument('--output',type=Path,required=True);a=parser.parse_args()
    root=a.root.resolve(); output=a.output.resolve()
    if not root.is_dir(): parser.error('CSV directory does not exist')
    if output.suffix.lower()!='.json' or output.exists(): parser.error('Choose a new .json report path (no overwrite)')
    result=audit(root)
    if not result['files']: parser.error('No CSV files found')
    output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(f"Audited {len(result['files'])} CSV files; report: {output}. No data published.")

if __name__=='__main__': main()
