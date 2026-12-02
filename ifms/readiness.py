"""Validate an immutable published release before any public data is served."""
from .analytics import evidence
from .quality import catalog_quality
from .reconciliation import policy_ok
from .store import meta


def live_readiness(c):
    """One consistent read transaction; no network and no publication writes.

    Caller may memoize this result by database file generation and gate settings.
    A release that fails readiness must never be served through the data API.
    """
    m = meta(c)
    if m.get('mode') != 'live':
        return {'status': 'waiting_for_live_data'}
    if not m.get('traffic_available'):
        return {'status': 'waiting_for_traffic', 'mode': 'live'}
    quality = catalog_quality(c)
    if not all(quality['gates'].values()):
        return {'status': 'catalog_needs_review', 'mode': 'live', 'catalog_quality': quality}
    if not policy_ok(m):
        return {'status': 'traffic_needs_review', 'mode': 'live'}
    coverage = m['traffic_coverage']
    if not all(isinstance(r.get(k), str) and len(r[k]) == 64 and all(ch in '0123456789abcdef' for ch in r[k])
               for r in coverage for k in ('crash_projection_sha256', 'pedestrian_projection_sha256')):
        return {'status': 'source_manifests_need_review', 'mode': 'live'}
    report = evidence(c)
    if not report['checks_passed']:
        return {'status': 'aggregate_needs_review', 'mode': 'live'}
    return {'status': 'ready', 'mode': 'live'}
