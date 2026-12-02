import json,sqlite3,sys,shutil
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from seed_live import seed,validate,digest

def test_bundle_manifest_files():
    m=json.loads((ROOT/'bundled-data/manifest.json').read_text())
    for name,expected in m['files'].items():assert digest(ROOT/name)==expected,name
    assert validate(ROOT/'bundled-data/release.sqlite',m)==m['release_id']

def test_seed_and_preserve(tmp_path):
    assert seed(tmp_path)['state']=='bundled_snapshot_installed'
    db=tmp_path/'release.sqlite';assert digest(db)==digest(ROOT/'bundled-data/release.sqlite')
    with sqlite3.connect(db) as c:c.execute("INSERT INTO metadata VALUES ('test_marker','true')")
    before=digest(db);assert seed(tmp_path)['state']=='existing_preserved';assert digest(db)==before

def test_seed_tampered_input(tmp_path):
    source=tmp_path/'source';shutil.copytree(ROOT/'bundled-data',source)
    with (source/'release.sqlite').open('ab') as f:f.write(b'tamper')
    with pytest.raises(ValueError,match='checksum mismatch'):seed(tmp_path/'dest',source)
    assert not (tmp_path/'dest/release.sqlite').exists()
    assert not list((tmp_path/'dest').glob('.seed-*'))

def test_seed_invalid_existing_no_overwrite(tmp_path):
    db=tmp_path/'release.sqlite';db.write_bytes(b'bad database')
    with pytest.raises(sqlite3.Error):seed(tmp_path)
    assert db.read_bytes()==b'bad database'

def test_seed_real_evidence():
    with sqlite3.connect(ROOT/'bundled-data/release.sqlite') as c:
        assert c.execute('SELECT count(*) FROM schools').fetchone()[0]==747
        assert c.execute('SELECT count(*) FROM education').fetchone()[0]==7031
        assert c.execute("SELECT count(*) FROM education WHERE metric='class_size' AND status='available'").fetchone()[0]==503
        assert c.execute('SELECT count(*) FROM traffic').fetchone()[0]==8481
        assert c.execute("SELECT count(*) FROM provenance WHERE source LIKE 'school_quality_20%'").fetchone()[0]==3
        assert c.execute("SELECT count(*) FROM education WHERE metric IN ('growth_ela','instruction_support','teacher_safety','cafeteria_clear','family_trust')").fetchone()[0]==0
