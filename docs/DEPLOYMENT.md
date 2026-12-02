# Deployment runbook

## Launch checklist

1. Review code and source terms; use a fresh live-only persistent directory. Never copy demo SQLite data to a production volume.
2. Set environment variables as described in README, run the isolated catalog preflight (`python scripts/check_catalog.py`) and inspect roster/grade/ZIP/coordinates. Run full live import and verify year counts, person joins, age/geographic missingness. Check multiple known school profiles against source files. If sources fail, inspect logs and adapt source schema before launch.
3. Supply reviewed education CSV if those indicators are within the assignment. Obtain team approval on population, measures and data release. Do not claim full school safety assessment or school rankings.
4. Run unit/API tests and browser tests on desktop and mobile. Verify missing, suppression, comparison and data failure states. Test Docker build and persistent volume locally. Configure CI branch protection.
5. Host Docker as a single always-on process with 1 worker. Mount a writable persistent directory at /app/data owned by UID 10001. Set PORT using your host. Set IFMS_AUTO_REFRESH=0 for acceptance, IFMS_REQUIRE_LIVE=1 and IFMS_REFRESH_HOURS=24; enable automatic refresh only after verification; leave IFMS_DIRECTORY_ONLY unset or 0. Allow outbound HTTPS to publisher sources. Start with 1 vCPU and 1–2 GB RAM, then measure refresh memory/time and scale accordingly. A sleeping host will not refresh on schedule while asleep.
6. Enable TLS and health monitoring at the platform. Verify /api/v1/health, /api/v1/ready, /status, /schools, /map, /compare, /research and /methodology over the public domain. Test after restart; ensure the snapshot persists. If using public OSM tiles, follow https://operations.osmfoundation.org/policies/tiles/ and switch to a commercial/self-hosted tile provider for substantial traffic.
7. Backup release.sqlite and the reviewed input files, test restoration, and retain previous application revision. No public admin endpoint or secrets in Git. Set resource limits and platform request limits, monitor refresh logs and stale release age.

## Refresh behavior

A daemon thread checks age at boot and at most hourly. When stale it performs a full refresh (default interval 24 hours). A SQLite lock prevents concurrent refreshes on one shared local filesystem. Candidate data is built in a temporary database, validated and atomically swapped into place. A failed refresh leaves the previous snapshot intact. `/status` reports the most recent attempt and release timestamp. Process shutdown may interrupt an in-progress refresh; a later startup tries again if stale. A full refresh re-fetches the configured years, so review source rate limits and operating costs. Use a dedicated scheduled job and object storage/database publication if scaling beyond a single service.

## Backup / rollback

Copy the existing `release.sqlite` after successful publication to separate backup storage; the active release is read-only to application requests. Also preserve original source files, configuration, and reviewed CSV. Stop the service and any importer before restoring a known-good release, then restart and verify readiness and data mode. If a bad candidate is rejected automatically, inspect the logs; do not delete the previous release. This deployment does not include a managed multi-region database, restore automation, centralized monitoring or availability SLA.

## v3 production guardrails

Set `IFMS_REQUIRE_LIVE=1` on public hosting. Demo publishing and demo analytics are blocked, and readiness requires a live traffic release and catalog/proximity gates. Directory-only imports cannot downgrade an existing full live release. Use a separate temporary directory for directory-only debugging. Check `python -m ifms.verify --require-live --cross-check` before launch, and use `python scripts/smoke.py --base https://YOUR_HOST --require-live` for real HTTPS acceptance. Review source differences and geographic coverage, not just test exit status. GitHub Actions defines six OS/Python demo browser combinations; run `scripts/browser_check.py --require-live` against the live host and manually check real profiles against the official roster. Docker and hosting have not been verified in this environment.
