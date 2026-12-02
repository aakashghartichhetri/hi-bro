# iFindMySchool V6: market readiness runbook

## Product promise

An independent family school-discovery tool and public evidence lab. We show source-linked comparative information, never claim to certify a school's quality, guarantee admission, predict a child's outcomes, or calculate individual pedestrian risk. No school should be penalized for economic need or missing records. The score is cohort-relative, not a universal grade.

## Release gates

V6.3 supersedes the earlier V6 software revisions. Public data endpoints enforce readiness in live-only mode. The production acceptance command now requires education verification unless `--traffic-only` explicitly limits the report to a traffic-context pilot. Use `--existing-only` when starting a copied database. See `RELEASE-6.3.md` for the final audit.

1. Keep a separate copy of the working live-data directory. Install into a clean virtual environment. Run `python -m pip check` and `python scripts/launch.py test --browser` on the Mac; run the included CI matrix before merging. V6 changed the interface, so a previous V5 browser pass is not enough.
2. Validate actual source coverage and independently review academic and cafeteria/growth evidence. Run live acceptance with `--require-education`, plus `--require-ten` before advertising broad ten-indicator coverage. Review the publisher discrepancies and dated snapshots. A passing automated suite does not mean every school metric is accurate or complete.
3. Test at narrow and wide screen sizes, keyboard navigation, screen reader output, high zoom, reduced motion, slow and offline connections. Check explanations, source links, shortlist behavior, admissions links and map display. The included Playwright script covers controls and responsive widths, not formal accessibility conformance. Involve actual parents in usability testing.
4. Build the Docker image and initialize persistent `/app/data` with the validated release. Use TLS, one worker, read-only public API, reverse proxy request limits, resource limits, backups and alerting. Use `/api/v1/ready` for routing and `/api/v1/health` for liveness. Enable refresh only after validation. Check restart and rollback in staging before releasing to the public.
5. Repeat `scripts/production_acceptance.py --base https://<your-host> --require-education` on the real deployment, with automatic refresh disabled for the duration. Load test a representative mix of ZIP, broad ranked, detail, comparison, map and export requests (not just repeated warm searches). Define a latency/error budget and provision based on measurements. The V6 benchmark is not a hosted concurrency promise.
6. Review the application's privacy page against actual host logs, retention and local laws. Add a genuine support contact and operator privacy statement, not fictitious credentials. Ensure map provider terms/attribution are appropriate for expected traffic; the current tile service is a pilot dependency. No external tracking or child-level data is added by V6. Do not submit child names or personal details to the search.
7. Roll out gradually. Track errors, latency, stale data, source reconciliation, coverage, feedback and incidents. Keep the previous release and image tag so the operator can roll back. Do not monetize or claim official affiliation without appropriate review.

## Assets and motion

`city-scene.svg` and `favicon.svg` are original vector assets created for this project. The neighborhood scene is explicitly conceptual, not a photo of an actual school. The overlay and chart are driven by the current release. CSS perspective and CSS-only page-entry fades are progressive enhancements; there is no WebGL dependency. Respect reduced-motion settings and provide keyboard-accessible controls. The app does not send geolocation, microphone or camera data.

## Scope boundary

This release is suitable for staging and pilot acceptance once live inputs pass. It does not include unlimited-scale architecture, auth, billing, actual school photographs, verified current zone polygons, door-to-door route advice or a complete automatic import of every optional education indicator. The prior scientific measurement rules still apply. The existing SQLite architecture is optimized for a read-heavy pilot; evaluate a separate ingestion service, PostgreSQL/PostGIS, a CDN and monitored multi-instance serving only when validated demand warrants it.
