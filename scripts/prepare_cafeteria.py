"""Prepare candidate cafeteria indicators using an explicitly reviewed school/facility crosswalk."""
import argparse,csv,json,sqlite3,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ifms.cafeteria import prepare,FIELDS
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--inspections',type=Path,required=True);p.add_argument('--crosswalk',type=Path,required=True);p.add_argument('--database',type=Path,required=True);p.add_argument('--year',type=int,default=2025);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
with sqlite3.connect(a.database.resolve().as_uri()+'?mode=ro',uri=True) as c:ids={r[0] for r in c.execute('SELECT id FROM schools')}
rows,report=prepare(a.inspections,a.crosswalk,a.year,ids)
with a.output.open('w',encoding='utf-8',newline='') as f:w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
a.output.with_suffix('.audit.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
