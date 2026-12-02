"""Publish reviewed team aggregates to an existing live release, no traffic re-download.
Stop server and refresh before invoking. Inputs must be approved by team; data remain historical.
"""
import argparse,json,os,sqlite3,tempfile,hashlib
from contextlib import closing
from pathlib import Path
from .store import DATA,DB,reader,connect,meta,setmeta,now
from .ingest import load_education
from .team import import_audit
from .analytics import evidence

def publish(audit,education=None):
    if not DB.exists():raise ValueError('No existing release')
    with closing(sqlite3.connect(DATA/'refresh-lock.sqlite',timeout=0)) as lock:
        lock.execute('BEGIN EXCLUSIVE')
        fd,name=tempfile.mkstemp(prefix='candidate-team-',suffix='.sqlite',dir=DATA);os.close(fd);p=Path(name)
        try:
            with closing(reader()) as old,closing(connect(p)) as c:
                m=meta(old)
                if m.get('mode')!='live' or not m.get('traffic_available'):raise ValueError('Live traffic release required')
                old.backup(c)
                with c:
                    c.execute("DELETE FROM provenance WHERE source='team'");import_audit(c,audit)
                    if education:
                        # User's approved file is complete authoritative reviewed education set.
                        from .education_sources import SOURCE as SQR_SOURCE
                        from .class_size_source import URL as CLASS_SOURCE
                        c.execute("DELETE FROM education WHERE source_url NOT IN (?,?) AND notes NOT LIKE '[ifms-v5 reviewed] %'",(SQR_SOURCE,CLASS_SOURCE));n=load_education(c,education)
                        if not n:raise ValueError('Reviewed education file is empty')
                        from .store import EDUCATION
                        for source in {x[2] for x in EDUCATION.values()}-{'school_quality','family_reviewed'}:c.execute('DELETE FROM provenance WHERE source=?',(source,))
                        for metric,count in c.execute("SELECT metric,count(*) FROM education WHERE source_url NOT IN (?,?) AND notes NOT LIKE '[ifms-v5 reviewed] %' GROUP BY metric",(SQR_SOURCE,CLASS_SOURCE)).fetchall():
                            source=EDUCATION[metric][2];r=c.execute('SELECT details FROM provenance WHERE source=?',(source,)).fetchone();d=json.loads(r[0]) if r else {'state':'reviewed_import','records':0,'sha256':hashlib.sha256(Path(education).read_bytes()).hexdigest(),'note':'Reviewed historical/education indicators; periods and scope documented per record.'};d['records']+=count;c.execute('INSERT OR REPLACE INTO provenance VALUES (?,?)',(source,json.dumps(d)))
                        setmeta(c,reviewed_education_records=n)
                    setmeta(c,release_id=m['release_id']+'-team-'+now(),team_published_at=now())
                    if not evidence(c)['checks_passed']:raise ValueError('Candidate failed data audit')
            os.replace(p,DB)
        finally:p.unlink(missing_ok=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--audit',type=Path,required=True);p.add_argument('--education',type=Path);p.add_argument('--reviewed',action='store_true',required=True);a=p.parse_args()
    if not a.audit.is_file() or (a.education and not a.education.is_file()):p.error('Input file missing')
    publish(a.audit,a.education);print('Published historical audit / reviewed education; traffic aggregates unchanged.')
