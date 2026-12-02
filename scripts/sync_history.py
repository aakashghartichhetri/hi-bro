"""Import selected official academic years into a validated live release, one atomic year at a time.
No traffic downloads. A failed year stops the batch; successful earlier years remain published.
"""
import argparse,json,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--data-dir',required=True,type=Path,help='Existing live-data directory containing release.sqlite');p.add_argument('--years',nargs='+',type=int,choices=range(2023,2027),default=[2023,2024,2025]);p.add_argument('--local-dir',type=Path,help='Use only local official SQR long-format CSV exports named sqr-YYYY.csv; no network fallback');p.add_argument('--mapping-dir',type=Path,help='Optional reviewed year-specific mapping JSON files named sqr-YYYY.json');p.add_argument('--output',type=Path,default=Path('history-import-evidence.json'));a=p.parse_args(argv)
    directory=a.data_dir.resolve();years=sorted(set(a.years));report={'passed':False,'requested_years':years,'completed_years':[],'reports':[],'note':'Each year publishes atomically. On failure, previously successful years remain; no fictional or estimated education values are substituted.'}
    try:
        if not (directory/'release.sqlite').is_file():raise ValueError('No existing release.sqlite; history import never creates a traffic release.')
        if a.local_dir and any(not (a.local_dir/f'sqr-{y}.csv').is_file() for y in years):raise ValueError('Local-only mode requires all requested sqr-YYYY.csv files before import.')
        os.environ['IFMS_DATA_DIR']=str(directory);os.environ['IFMS_AUTO_REFRESH']='0';os.environ['IFMS_REQUIRE_LIVE']='1'
        from ifms.education_sync import sync
        for y in years:
            report['active_year']=y
            file=a.local_dir/f'sqr-{y}.csv' if a.local_dir else None
            mapping_path=a.mapping_dir/f'sqr-{y}.json' if a.mapping_dir else None
            mapping=json.loads(mapping_path.read_text()) if mapping_path and mapping_path.is_file() else None
            result=sync(year=y,local=file,mapping=mapping);report['reports'].append(result);report['completed_years'].append(y)
            print(f'Published education year {y}',flush=True)
        report['passed']=True
    except Exception as exc:report['error']=str(exc)
    report.pop('active_year',None) if report['passed'] else None
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
