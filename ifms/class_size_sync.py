"""Import local June 2024–25 class-size evidence without downloading education or traffic."""
import argparse,json,logging,os,sqlite3,tempfile
from contextlib import closing
from pathlib import Path
from . import store
from .analytics import evidence
from .reconciliation import policy_ok
from .ranking import academic_period
from .class_size_source import URL,parse

def publish(c,records,report):
    period='2024–2025'
    # Preserve independently reviewed records and all unrelated periods/sources.
    previous=c.execute("SELECT count(*) FROM education WHERE metric='class_size' AND source_url=? AND period=? AND status='available'",(URL,period)).fetchone()[0]
    if previous and len(records)<.95*previous:raise ValueError('Class-size coverage shrank by >5%; review before publishing')
    c.execute('DELETE FROM education WHERE metric=? AND source_url=? AND period=?',('class_size',URL,period))
    keys={(r[0],r[1],academic_period(r[2])) for r in c.execute('SELECT school_id,metric,period FROM education')}
    added=0
    for r in records:
        token=(r[0],r[1],academic_period(r[2]))
        if token not in keys:c.execute('INSERT INTO education VALUES (?,?,?,?,?,?,?)',r);keys.add(token);added+=1
    report=dict(report,inserted=added,reviewed_conflicts_preserved=len(records)-added,state='validated',retrieved_at=store.now())
    c.execute('INSERT OR REPLACE INTO provenance VALUES (?,?)',('class_size_official',json.dumps(report)))
    return report

def sync(file):
    if not store.DB.is_file():raise ValueError('No existing live release.sqlite')
    raw=Path(file).read_bytes()
    with closing(sqlite3.connect(store.DATA/'refresh-lock.sqlite',timeout=0)) as lock:
        lock.execute('BEGIN EXCLUSIVE')
        with closing(store.reader()) as old:
            m=store.meta(old);before=evidence(old)
            if m.get('mode')!='live' or not m.get('traffic_available') or not policy_ok(m) or not before['checks_passed'] or not all(before['catalog_quality']['gates'].values()):raise ValueError('Existing live release failed audit')
            records,report=parse(raw,dict(old.execute('SELECT id,grades FROM schools')))
            if not report['reconciliation'] or not report['reconciliation']['passed']:raise ValueError('Standalone importer requires the reconciled official workbook')
            fd,name=tempfile.mkstemp(prefix='candidate-class-size-',suffix='.sqlite',dir=store.DATA);os.close(fd);p=Path(name)
            try:
                with closing(store.connect(p)) as c:
                    old.backup(c)
                    with c:
                        report=publish(c,records,report)
                        store.setmeta(c,release_id=m['release_id']+'-class-'+store.now(),class_size_synced_at=store.now())
                        after=evidence(c)
                        if not after['checks_passed'] or not all(after['catalog_quality']['gates'].values()) or c.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or c.execute('PRAGMA foreign_key_check').fetchone() is not None:raise ValueError('Class-size candidate failed integrity audit')
                        for table,where in [('schools',''),('traffic',''),('education'," WHERE metric!='class_size'"),('provenance'," WHERE source!='class_size_official'")]:
                            order={'schools':'id','traffic':'scope,entity,year,radius','education':'school_id,metric,period','provenance':'source'}[table]
                            sql='SELECT * FROM '+table+where+' ORDER BY '+order
                            if [tuple(r) for r in old.execute(sql)]!=[tuple(r) for r in c.execute(sql)]:raise ValueError('Unrelated evidence changed: '+table)
                os.replace(p,store.DB)
            finally:p.unlink(missing_ok=True)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--file',type=Path,required=True);p.add_argument('--data-dir',type=Path,required=True);a=p.parse_args()
    store.DATA=a.data_dir.resolve();store.DB=store.DATA/'release.sqlite'
    try:report=sync(a.file)
    except Exception as exc:logging.error('Class-size import failed; existing release retained: %s',exc);return 1
    print(json.dumps(report,indent=2,ensure_ascii=False));return 0
if __name__=='__main__':raise SystemExit(main())
