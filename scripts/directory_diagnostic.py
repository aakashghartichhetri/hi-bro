"""Read-only diagnostic for iFMS v2.1. Run from the project root.
Writes a workbook snapshot and a JSON report; never changes the release database.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from openpyxl import load_workbook
import httpx
from ifms import ingest


def inspect(raw):
    workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    sheets = []
    try:
        for sheet in workbook.worksheets:
            preview = []
            for i, row in enumerate(sheet.iter_rows(max_row=25, values_only=True), 1):
                nonempty = [{'column': j, 'value': str(v)[:160]} for j, v in enumerate(row, 1) if v is not None and str(v).strip()]
                if not nonempty:
                    continue
                keys = {ingest.norm(x['value']) for x in nonempty}
                is_header = bool(keys & {'dbn','schooldbn','schoolcode','locationcode','atscode','schoolid','schoollocationcode'} and keys & {'schoolname','name','locationname'})
                if i <= 5 or is_header:
                    preview.append({'row': i, 'recognized_header': is_header, 'cells': nonempty})
                if is_header:
                    break
            sheets.append({'sheet': sheet.title, 'reported_rows': sheet.max_row, 'reported_columns': sheet.max_column, 'preview': preview})
    finally:
        workbook.close()
    records = defaultdict(set)
    counts = Counter()
    fields = Counter()
    grade_values = Counter()
    rejected_examples = []
    for row in ingest.directory_rows(raw):
        counts['rows_read'] += 1
        fields.update(k for k, v in row.items() if k and ingest.clean(v))
        ident = ingest.clean(ingest.value(row,'dbn','schooldbn','school code','ats code','location code','school id','school location code')).upper()
        grades = ingest.clean(ingest.value(row,'grade span','gradespan','grades served','grades','grades final text','grades text','grade levels','grade range','school grades','grade offerings','grades offered','grades served in school'))
        grade_values[grades or '(blank or unrecognized)'] += 1
        school = ingest.parse_school(row)
        if school is None:
            counts['rejected_rows'] += 1
            if len(rejected_examples) < 12:
                rejected_examples.append({'id': ident,'grade_field': grades, 'parsed_grades':sorted(ingest.grade_tokens(grades))})
        else:
            counts['accepted_rows'] += 1
            records[school[0]].add(school)
    consolidated, ambiguous = ingest.catalog.merge_school_rows([s for group in records.values() for s in group], ingest.grade_tokens)
    unique = list(consolidated.values())
    conflict = sorted(k for k,v in records.items() if len(v)>1)
    return {'sheets':sheets,'current_parser':dict(counts),'unique_dbns_before_conflict_removal':len(records),'conflicting_dbns_count':len(conflict),'ambiguous_site_count':ambiguous,'conflicting_dbns_sample':conflict[:30],'published_school_count':len(unique),'with_zip':sum(bool(x[3]) for x in unique),'with_coordinates':sum(x[7] is not None and x[8] is not None for x in unique),'schools_by_borough':dict(Counter(x[2] for x in unique)),'nonblank_fields':dict(fields),'grade_values':dict(grade_values.most_common(40)),'rejected_examples':rejected_examples}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workbook',type=Path,help='Use an already downloaded official XLSX rather than downloading again')
    p.add_argument('--output',type=Path,default=Path('directory-diagnostic.json'))
    p.add_argument('--snapshot',type=Path,default=Path('directory-snapshot.xlsx'))
    a=p.parse_args()
    if a.workbook:
        raw=a.workbook.read_bytes(); url='local supplied workbook'; label=a.workbook.name
    else:
        with httpx.Client(timeout=90,follow_redirects=True) as client:
            raw,url,label=ingest.directory_download(client)
        a.snapshot.write_bytes(raw)
    report={'source':url,'filename':label,'sha256':hashlib.sha256(raw).hexdigest(), **inspect(raw)}
    a.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k in ('source','filename','current_parser','unique_dbns_before_conflict_removal','conflicting_dbns_count','published_school_count','with_zip','with_coordinates','schools_by_borough')},indent=2))
    print(f'Full report: {a.output.resolve()}')

if __name__=='__main__': main()
