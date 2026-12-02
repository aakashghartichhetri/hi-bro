"""Atomic reviewed family-evidence import; no downloads and no changes to traffic.
Only explicitly scoped optional metrics; cannot overwrite SQR or other reviewed rows.
"""
import argparse,csv,hashlib,json,os,sqlite3,tempfile
from contextlib import closing
from pathlib import Path
from . import store
from .analytics import evidence
from .ranking import academic_period
from .family import reviewed_record,FIT
MARKER='[ifms-v5 reviewed] '
KEYS={'growth_ela','cafeteria_clear','instruction_support','family_trust','chronic_absenteeism','incident_rate','infrastructure_requests'} | set(FIT)
def publish(path):
    raw=Path(path).read_bytes()
    if not store.DB.is_file():raise ValueError('Live release required')
    with closing(sqlite3.connect(store.DATA/'refresh-lock.sqlite',timeout=0)) as lock:
        lock.execute('BEGIN EXCLUSIVE')
        with closing(store.reader()) as old:
            m=store.meta(old);audit=evidence(old)
            if m.get('mode')!='live' or not audit['checks_passed'] or not all(audit['catalog_quality']['gates'].values()):raise ValueError('Validated live release required')
            schools={r[0] for r in old.execute('SELECT id FROM schools')};existing={(r['school_id'],r['metric'],academic_period(r['period'])):dict(r) for r in old.execute('SELECT * FROM education')};incoming={}
            import io,math
            for r in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
                sid=r['school_id'];k=r['metric'];p=academic_period(r['period']);status=r['status'];source=store.safeurl(r['source_url']);notes=r['notes'].strip()
                if sid not in schools or k not in KEYS or not p or not source or not notes or status not in ('available','suppressed','not_available'):raise ValueError('Invalid family evidence row')
                # Use source-specific links for manually reviewed rows to avoid pretending they are SQR-owned API imports.
                from .education_sources import SOURCE
                if source==SOURCE:raise ValueError('Use the exact official report/record link, not the automatically managed SQR dataset URL')
                v=float(r['value']) if status=='available' else None
                if v is None and r['value'].strip():raise ValueError('Missing value must be blank')
                if v is not None and (not math.isfinite(v) or v<0 or (store.EDUCATION[k][1]=='%' and v>100)):raise ValueError('Out-of-range value')
                if k in FIT and status=='available' and v not in (0,1):raise ValueError('Reviewed program availability must be 0 or 1.')
                reviewed_record(k,v,status,source,notes)
                token=(sid,k,p)
                if token in incoming:raise ValueError('Duplicate school/metric/period')
                prev=existing.get(token)
                if prev and not prev['notes'].startswith(MARKER):raise ValueError('Conflicting existing non-family evidence; resolve explicitly')
                incoming[token]=(sid,k,p,v,status,source,MARKER+notes)
            if not incoming:raise ValueError('No reviewed evidence rows')
            fd,name=tempfile.mkstemp(prefix='candidate-family-',suffix='.sqlite',dir=store.DATA);os.close(fd);dest=Path(name)
            try:
                with closing(store.connect(dest)) as c:
                    old.backup(c)
                    with c:
                        for token,row in incoming.items():
                            prev=existing.get(token)
                            if prev:c.execute('DELETE FROM education WHERE school_id=? AND metric=? AND period=?',(prev['school_id'],prev['metric'],prev['period']))
                            c.execute('INSERT INTO education VALUES (?,?,?,?,?,?,?)',row)
                        count=c.execute('SELECT count(*) FROM education WHERE notes LIKE ?',(MARKER+'%',)).fetchone()[0]
                        report={'state':'reviewed_import','records':count,'updated':len(incoming),'sha256':hashlib.sha256(raw).hexdigest(),'retrieved_at':store.now(),'note':'Operator-reviewed optional indicators; source authenticity and completeness require independent human verification.'}
                        c.execute('INSERT OR REPLACE INTO provenance VALUES (?,?)',('family_reviewed',json.dumps(report)))
                        store.setmeta(c,release_id=m['release_id']+'-family-'+store.now(),family_reviewed_records=count)
                        if not evidence(c)['checks_passed'] or c.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Candidate audit failed')
                os.replace(dest,store.DB)
            finally:dest.unlink(missing_ok=True)
    return report
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--file',type=Path,required=True);p.add_argument('--reviewed',action='store_true',required=True);a=p.parse_args();print(json.dumps(publish(a.file),indent=2))
