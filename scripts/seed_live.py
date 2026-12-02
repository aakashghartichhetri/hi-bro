"""Install the included dated live snapshot, without network access or overwrite."""
import argparse, hashlib, json, os, shutil, sqlite3, sys, tempfile
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ifms.readiness import live_readiness
from ifms.store import meta

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def validate(path,expected=None):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as c:
        c.row_factory=sqlite3.Row
        if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or c.execute('PRAGMA foreign_key_check').fetchone() is not None:raise ValueError('Database integrity or foreign-key audit failed')
        r=live_readiness(c)
        if r['status']!='ready':raise ValueError('Release not ready: '+r['status'])
        m=meta(c)
        if expected is not None and (m['release_id']!=expected['release_id'] or c.execute('SELECT count(*) FROM schools').fetchone()[0]!=expected['school_count'] or c.execute('SELECT count(*) FROM education').fetchone()[0]!=expected['education_rows']):raise ValueError('Bundled database does not match manifest')
        return m['release_id']

def seed(directory,seed_dir=ROOT/'bundled-data'):
    directory=Path(directory).resolve();directory.mkdir(parents=True,exist_ok=True)
    target=directory/'release.sqlite'
    if target.exists():return {'state':'existing_preserved','release_id':validate(target)}
    seed_dir=Path(seed_dir).resolve();manifest=json.loads((seed_dir/'manifest.json').read_text());source=seed_dir/'release.sqlite'
    fd,name=tempfile.mkstemp(prefix='.seed-',suffix='.sqlite',dir=directory);os.close(fd);temp=Path(name)
    try:
        shutil.copyfile(source,temp)
        if digest(temp)!=manifest['files']['bundled-data/release.sqlite']:raise ValueError('Bundled database checksum mismatch; extract original archive again')
        rid=validate(temp,manifest)
        # Atomic publish without replacing an existing database, even with concurrent seeders.
        try:os.link(temp,target)
        except FileExistsError:return {'state':'existing_preserved','release_id':validate(target)}
        status=seed_dir/'refresh-status.json'
        if status.is_file() and digest(status)==manifest['files'].get('bundled-data/refresh-status.json'):
            try:
                with (directory/'refresh-status.json').open('x') as f:f.write(status.read_text())
            except FileExistsError:pass
        return {'state':'bundled_snapshot_installed','release_id':rid}
    finally:temp.unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--data-dir',type=Path,default=ROOT/'live-data');p.add_argument('--seed-dir',type=Path,default=ROOT/'bundled-data');a=p.parse_args()
    try:print(json.dumps(seed(a.data_dir,a.seed_dir),indent=2));return 0
    except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as e:print(f'Snapshot setup failed: {e}. No existing database was overwritten.',file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
