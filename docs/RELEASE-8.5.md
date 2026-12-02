# V8.5 — bundled validated snapshot

The application is V8.4 with a ready-to-run dated aggregate database and safe local/Docker startup. Frontend assets and ranking formulas are unchanged. No new dependencies or database migrations. The immutable seed is an exact copy of the separately validated V8.4 database, SHA-256 `87a1010ac38e818885b11ed4564867f72d78041ba112a73c8efac7927d73829e`. Source hashes are in `bundled-data/manifest.json`. The class-size workbook and minimized postal CSV are included, plus earlier publisher catalogue and reconciliation evidence. Individual collision/person source rows are not distributed; the database stores aggregates. No unrelated user terminal logs or staff contact data included in the package.

## Executed checks

- 372 Python tests passed (367 inherited + five bundle cases). Seed installs a verified database, preserves existing release bytes, rejects tampered seed and invalid existing DB, and validates counts and manifest files.
- Isolated demo HTTP acceptance and offline Chromium integration passed, including five responsive widths and missing-data interactions.
- Actual bundled HTTP acceptance passed all five groups, including 100 concurrent searches, 231 ZIP areas (165 school ZIPs), exact ranking arithmetic, source coverage, and decision exports. Four schools scored in ZIP 11374 Grade 5. 723/747 schools have the latest four core comparison indicators (96.79%). Two historical attendance comparison pairs; panel econometrics remains unavailable because required economic-need data are missing. The snapshot was unchanged during the audit.
- SQLite integrity and foreign-key checks passed. All previous class-size validations remain documented in RELEASE-8.4.md and evidence/.

## Scope and unresolved evidence

Only five scoring indicator types are present: ELA, mathematics, attendance, class size, and pedestrian collision context. The default four-indicator fallback excludes class size; class size is available as a separate comparison. No claim of full ten-indicator coverage. The 2025 SQR catalog lists the exact matched-cohort growth code, but not values or denominators. The official 2025 teacher and family survey workbooks were identified but downloads failed in this environment. The publisher lists 2025–26 school quality data as well, which is not bundled. No fresh external publisher verification was performed. Do not imply that the included dated snapshot is a continuously updating live connection. No fabricated records or weakened production acceptance gates.

Official source pages for future reviewed updates:
- https://infohub.nyced.org/reports/students-and-schools/school-quality/nyc-school-survey/survey-archives
- https://infohub.nyced.org/reports/students-and-schools/school-quality/school-quality-reports-and-resources

First-run script installs Python runtime dependencies if necessary; no publisher acquisition. Docker seed startup and readiness healthcheck are configured, but Docker runtime is unavailable here. Full native Chromium localhost and target-host HTTPS/production acceptance require separate execution. External map tiles and links need internet. The native browser suite is retained, not bypassed. See QUICKSTART.md for operations and the distinction between bundled-snapshot acceptance and full production acceptance.
