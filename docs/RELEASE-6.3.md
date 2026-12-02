# V6.3 — final production-candidate audit

This package supersedes V6.2, V6.1 and V6. It is a production *candidate*, not a certification of real-world school quality or the target host. It preserves the ten-indicator scientific model, schema, source adapters, responsive UI, graphics, shortlist, CSS-only fades, caching and compression. No new school results were invented or substituted. No original repositories or operator databases were modified.

## Defects addressed

1. Previously a live database could fail `/api/v1/ready` and still be served through direct data requests. All data routes now fail closed in live-only mode if the snapshot fails the catalog, traffic availability, exact reconciliation, projection manifest or aggregate integrity checks. A bounded file-generation-aware validation cache avoids auditing the whole database on each warm request. Both successful and failed validation are invalidated when the file changes. Readiness uses the same validation, and corrupt/unreadable databases return a controlled 503. Static help, health and source definitions remain available; status withholds invalid release details and explains the blockage. API reads use read transactions. The scheduled refresh checks invalid live releases rather than relying only on their age.
2. Map endpoint excludes invalid coordinate pairs consistently with the overview and geographic gates.
3. `launch.py live --existing-only` refuses missing data without preflight/download or changes to the prior release. It cannot be combined with refresh or automatic refresh.
4. Production acceptance now requires education by default. `--traffic-only` explicitly limits the acceptance scope; it is not broad family-ranking approval. Readiness must report live-only protection enabled and automatic refresh disabled. Acceptance checks the actual family-match query at ZIP 11374/grade 5 has at least two ranked schools using four or more indicators, binds ranking, ZIP and education evidence to the same release ID, verifies the publisher ZIP check and compares aggregate hashes before/after. `--require-ten` still requires broad 80% ten-indicator coverage, not universal availability.
5. Assertion-based acceptance scripts refuse Python optimized mode, avoiding false positives if assertions would be disabled. The frontend status note and JS cache version are updated. V6.1 unique panel identifiers and V6.2 CSS-only page-entry animation are retained; no browser errors are ignored.

## Executed checks

- 282 Python regression cases passed under deliberately conflicting live-only environment variables (22 new cases over V6.2). Includes controlled live snapshots, warmed search cache invalidation, five separate failed-readiness conditions across public data endpoints, atomic recovery, corrupt files, invalid map coordinates, no-download startup, optimized-mode rejection and production report scope/release mismatch. These controlled fixtures are not new NYC publisher data.
- Local HTTP demo acceptance passed: 100 concurrent requests, ZIP filters, ranking arithmetic and education export consistency. Demo records are synthetic.
- Actual offline Chromium integration passed using the real JS/CSS and in-process demo API. Covers unique preference panels, weight and program controls, overlays, keyboard focus, comparison, map selection, research links, all principal pages, responsive widths, CSS-only animation and reduced motion.
- Actual bundled LCGMS postal snapshot passed 174 sequential ZIP checks and 500 concurrent checks across 1,901 postal DBNs. These are postal-only isolated tests, not the full live school catalog.
- JavaScript syntax checks passed. ZIP integrity and fresh extraction are part of the final handoff check.

## Explicit blockers before public launch

Native browser navigation over localhost was attempted; Chromium returned `ERR_BLOCKED_BY_ADMINISTRATOR` before the first page. The offline browser tests cannot certify native navigation/downloads or production accessibility. Direct DNS lookups for NYC publisher hosts failed in this environment; no new live academic or traffic acquisition has been independently completed. Docker is not installed here. The shared Python environment has an unrelated preinstalled moviepy/Pillow dependency conflict; a clean installation on the target is required. Production hosting, privacy/contact information, map-service capacity/terms, backup/restore and realistic load/accessibility testing require the actual operator. No public launch is certified here.

## Handoff

1. Keep existing data and project intact. Stop old server/refresh. Extract V6.3 beside the previous project. Run `python scripts/launch.py test --browser` with your working interpreter. Expected 282 Python tests; the native browser check must also pass. Do not disable assertions or ignore page errors.
2. Point the new project at a *copy* of the verified live database and its reviewed inputs, or use the existing data directory explicitly with refresh off. `python scripts/launch.py live --existing-only --data-dir /absolute/path/to/live-data`. Missing files fail without acquisition. Import real education evidence separately as needed, never fill missing values with guesses.
3. With live server running, run `python scripts/production_acceptance.py --require-education` (education is the default). Require a newly generated `production-evidence/production-acceptance.json` with `passed: true`, matching release identity, and `scope: education_family_pilot` or `ten_indicator_family_pilot`. `--require-ten` for broad ten-indicator claims. Human source review remains required for optional evidence.
4. Repeat acceptance against the real HTTPS staging host; use one worker, persistent data, live-only mode, readiness routing, appropriate resource limits, monitoring, backups and rollback. Supply a real operator contact/privacy policy. Only then open the intended public pilot. See MARKET-READINESS-V6.md and HOSTING-ACCEPTANCE.md for operational details.
