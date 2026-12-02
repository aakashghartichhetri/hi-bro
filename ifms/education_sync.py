"""Atomic education-only update. Never downloads or recalculates traffic."""
import argparse,json,os,sqlite3,tempfile,logging
from contextlib import closing
from pathlib import Path
import httpx
from . import store
from .education_sources import acquire,SOURCE,CORE
from .analytics import evidence


def import_source(c,records,report):
    """Replace only same-year source-owned rows; don't overwrite operator reviewed data silently."""
    period=f"{report['report_year']-1}–{report['report_year']}"
    c.execute('DELETE FROM education WHERE source_url=? AND period=?',(SOURCE,period))
    existing={(r[0],r[1],r[2]) for r in c.execute('SELECT school_id,metric,period FROM education')}
    # Avoid alias-period collisions with reviewed files as well.
    from .ranking import academic_period
    normalized={(sid,k,academic_period(p)) for sid,k,p in existing}
    inserted=0; collisions=0
    for r in records:
        if (r[0],r[1],academic_period(r[2])) in normalized:
            collisions+=1;continue
        c.execute('INSERT INTO education VALUES (?,?,?,?,?,?,?)',r);inserted+=1
    report=dict(report,inserted=inserted,reviewed_conflicts_preserved=collisions)
    # Preserve a dated manifest for each year, including the previous legacy pointer.
    prior=c.execute("SELECT details FROM provenance WHERE source='school_quality'").fetchone()
    if prior:
        previous=json.loads(prior[0]);old_year=previous.get('report_year')
        if isinstance(old_year,int):c.execute('INSERT OR IGNORE INTO provenance VALUES (?,?)',(f'school_quality_{old_year}',prior[0]))
    c.execute('INSERT OR REPLACE INTO provenance VALUES (?,?)',(f"school_quality_{report['report_year']}",json.dumps(report)))
    c.execute('INSERT OR REPLACE INTO provenance VALUES (?,?)',('school_quality',json.dumps(report)))
    return report

def sync(year=2025,local=None,mapping=None,client=None,class_file=None,official_classes=False):
    if not store.DB.is_file():raise ValueError('A live school and traffic release must exist first. Run launch.py live --refresh.')
    with closing(sqlite3.connect(store.DATA/'refresh-lock.sqlite',timeout=0)) as lock:
        lock.execute('BEGIN EXCLUSIVE')
        with closing(store.reader()) as old:
            m=store.meta(old)
            if m.get('mode')!='live' or not m.get('traffic_available'):raise ValueError('Education sync requires a live traffic release')
            audit=evidence(old)
            if not audit['checks_passed'] or not all(audit['catalog_quality']['gates'].values()):raise ValueError('Existing release failed audit or catalog coverage')
            if client is None:
                with httpx.Client(timeout=90,follow_redirects=False,headers={'User-Agent':'iFindMySchool/4 (public education data)'}) as h:
                    records,report=acquire(old,h,year,local,mapping,store.DATA)
            else:records,report=acquire(old,client,year,local,mapping,store.DATA)
            class_records=[];class_report=None
            if class_file or official_classes:
                from .class_size_source import parse,URL
                if year!=2025:raise ValueError('The documented class-size adapter is scoped to June 2024–25; use the reviewed education import for other years')
                if class_file:raw=Path(class_file).read_bytes()
                else:
                    from .ingest import request
                    with httpx.Client(timeout=90,follow_redirects=True) as h:raw=request(h,URL).content
                class_records,class_report=parse(raw,dict(old.execute('SELECT id,grades FROM schools')),year)
            # Reject substantial loss relative to previously published same-year SQR rows.
            prev=old.execute('SELECT details FROM provenance WHERE source=?',(f'school_quality_{year}',)).fetchone() or old.execute("SELECT details FROM provenance WHERE source='school_quality'").fetchone()
            if prev:
                prior=json.loads(prev[0])
                if prior.get('report_year')==year and report['core_complete_schools']<.95*prior.get('core_complete_schools',0):
                    raise ValueError('SQR coverage shrank by >5%; review before publishing')
            fd,name=tempfile.mkstemp(prefix='candidate-education-',suffix='.sqlite',dir=store.DATA);os.close(fd);p=Path(name)
            try:
                with closing(store.connect(p)) as c:
                    old.backup(c)
                    with c:
                        report=import_source(c,records,report)
                        if class_report:
                            from .class_size_sync import publish
                            report['class_size']=publish(c,class_records,class_report)
                        store.setmeta(c,release_id=m['release_id']+'-edu-'+store.now(),education_synced_at=store.now(),school_quality_records=c.execute('SELECT count(*) FROM education WHERE source_url=?',(SOURCE,)).fetchone()[0])
                        if not evidence(c)['checks_passed'] or c.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Education candidate failed integrity audit')
                os.replace(p,store.DB)
            finally:p.unlink(missing_ok=True)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--year',type=int,default=2025,choices=range(2023,2027));p.add_argument('--csv',type=Path,help='Official long-format SQR CSV export');p.add_argument('--class-size-file',type=Path,help='Reviewed June K–5 detail workbook/CSV for the selected year');p.add_argument('--official-class-size',action='store_true',help='Also download documented June 2024–25 school detail workbook');p.add_argument('--mapping',type=Path,help='Explicit reviewed publisher code/label mapping JSON');a=p.parse_args()
    try:
        report=sync(a.year,a.csv,json.loads(a.mapping.read_text()) if a.mapping else None,class_file=a.class_size_file,official_classes=a.official_class_size);print(json.dumps(report,indent=2));return 0
    except Exception as exc:
        logging.error('Education sync failed; existing release retained: %s',exc);return 1
if __name__=='__main__':raise SystemExit(main())
