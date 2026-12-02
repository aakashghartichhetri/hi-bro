"""Regression cases for the operator's actual live-shell failure."""
import os
from contextlib import closing
from pathlib import Path
import pytest
from ifms import store, ingest, app, verify, publish_team


def test_runtime_paths_are_disposable(tmp_path):
    assert os.environ['IFMS_DATA_DIR'] == str(tmp_path)
    assert os.environ['IFMS_REQUIRE_LIVE'] == '0'
    assert os.environ['IFMS_AUTO_REFRESH'] == '0'
    assert 'SOCRATA_APP_TOKEN' not in os.environ
    for module in (store, ingest, app, verify, publish_team):
        assert module.DB == tmp_path / 'release.sqlite'
    with closing(store.connect()) as c:
        assert Path(c.execute('PRAGMA database_list').fetchone()[2]) == store.DB


def test_demo_protection_still_works(tmp_path, monkeypatch):
    monkeypatch.setenv('IFMS_REQUIRE_LIVE', '1')
    assert not ingest.refresh('demo')
    assert not (tmp_path / 'release.sqlite').exists()
    monkeypatch.setenv('IFMS_REQUIRE_LIVE', '0')
    assert ingest.refresh('demo')
    assert (tmp_path / 'release.sqlite').is_file()


def test_launcher_demo_ignores_live_overrides(tmp_path, monkeypatch):
    from scripts.launch import environment
    monkeypatch.setenv('IFMS_DIRECTORY_FILE', 'operator.xlsx')
    monkeypatch.setenv('IFMS_MIN_SCHOOLS', '99999')
    monkeypatch.setenv('SOCRATA_APP_TOKEN', 'fixture')
    env = environment('demo', tmp_path)
    assert env['IFMS_REQUIRE_LIVE'] == '0'
    assert not {'IFMS_DIRECTORY_FILE', 'IFMS_MIN_SCHOOLS', 'SOCRATA_APP_TOKEN'} & env.keys()
    assert os.getenv('IFMS_DIRECTORY_FILE') == 'operator.xlsx'


def test_launcher_live_retains_source_configuration(tmp_path, monkeypatch):
    from scripts.launch import environment
    monkeypatch.setenv('IFMS_DIRECTORY_FILE', 'reviewed.xlsx')
    env = environment('live', tmp_path, auto=True)
    assert env['IFMS_REQUIRE_LIVE'] == '1' and env['IFMS_AUTO_REFRESH'] == '1'
    assert env['IFMS_DIRECTORY_ONLY'] == '0'
    assert env['IFMS_DIRECTORY_FILE'] == 'reviewed.xlsx'


def test_launcher_preflight_failure_stops_before_ingest(tmp_path, monkeypatch):
    from scripts import launch
    calls = []
    monkeypatch.setattr(launch, 'command', lambda args, env: calls.append(args) or 1)
    assert launch.main(['live', '--data-dir', str(tmp_path), '--refresh']) == 1
    assert len(calls) == 1 and calls[0][0] == 'scripts/check_catalog.py'
    assert not (tmp_path / 'release.sqlite').exists()


def test_launcher_existing_release_verification_failure_stops(tmp_path, monkeypatch):
    from scripts import launch
    path = tmp_path / 'release.sqlite'; path.write_bytes(b'preserve this')
    calls = []
    monkeypatch.setattr(launch, 'command', lambda args, env: calls.append(args) or 1)
    assert launch.main(['live', '--data-dir', str(tmp_path)]) == 1
    assert len(calls) == 1 and calls[0][:2] == ['-m', 'ifms.verify']
    assert path.read_bytes() == b'preserve this'


def test_invalid_geography_is_not_counted_as_usable(tmp_path, monkeypatch):
    from ifms.quality import catalog_quality
    assert ingest.refresh('demo')
    with closing(store.connect()) as c:
        c.execute("UPDATE schools SET lat=0, lon=0, zip='invalid'")
        q = catalog_quality(c)
        assert q['point_count'] == q['zip_count'] == 0
        assert not q['gates']['coordinate_coverage'] and not q['gates']['zip_coverage']
        assert not q['gates']['school_radius_coverage']


@pytest.mark.parametrize('grade', ['K-99', '5-3', '13-15'])
def test_invalid_grade_ranges_rejected(grade):
    assert ingest.grade_tokens(grade) == set()
