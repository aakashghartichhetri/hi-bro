"""All tests run with disposable paths and no inherited operator settings.

Explicit monkeypatches inside a test can exercise live-only behaviour without
changing the developer's shell, contacting publishers or touching real data.
"""
import os
import tempfile
from pathlib import Path
import pytest

# Before test modules import configuration at collection time.
@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    patch = pytest.MonkeyPatch()
    scratch = tempfile.TemporaryDirectory(prefix='ifms-pytest-')
    config._ifms_isolation = (patch, scratch)
    for key in list(os.environ):
        if key.startswith('IFMS_') or key == 'SOCRATA_APP_TOKEN':
            patch.delenv(key, raising=False)
    patch.setenv('IFMS_DATA_DIR', scratch.name)
    patch.setenv('IFMS_REQUIRE_LIVE', '0')
    patch.setenv('IFMS_AUTO_REFRESH', '0')


def pytest_unconfigure(config):
    if hasattr(config, '_ifms_isolation'):
        patch, scratch = config._ifms_isolation
        patch.undo()
        scratch.cleanup()


@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path, monkeypatch):
    from ifms import store, ingest, app, verify, publish_team
    for key in list(os.environ):
        if key.startswith('IFMS_') or key == 'SOCRATA_APP_TOKEN':
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('IFMS_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('IFMS_REQUIRE_LIVE', '0')
    monkeypatch.setenv('IFMS_AUTO_REFRESH', '0')
    for module in (store, ingest, app, verify, publish_team):
        if hasattr(module, 'DATA'):
            monkeypatch.setattr(module, 'DATA', tmp_path)
        monkeypatch.setattr(module, 'DB', tmp_path / 'release.sqlite')
