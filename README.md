# V8.7 — Editorial Cinema · ready-to-run validated snapshot

**Start here: [QUICKSTART.md](QUICKSTART.md).** The actual December 2, 2026 live snapshot and local source evidence are bundled. Run `sh start.sh` to install runtime dependencies if needed and launch without acquiring publisher data. V8.7 uses restrained editorial typography, cinematic imagery, monochrome navigation and concise page copy. The sections below document advanced operations inherited from V8.4.

## iFindMySchool — unified evidence platform

**One platform. Shared evidence. Informed decisions.**

Student-built NYC elementary school decision support. Parents select their priorities and compare schools; public agencies investigate documented educational conditions, reporting gaps and neighborhood collisions. This is not an official school grade, admission or safety guarantee.

V8.3 improves the unified experience with an editorial visual system, photographic hero, a release-driven evidence summary, color-coded workflow and evidence sections, and stronger contrast. The platform remains organized by discovery, comparison and evidence analysis. All tools are open to everyone; there are no audience roles or separate data systems. The V8.1 accessibility and browser corrections remain in place.

V8.4 preserves the V8.3 interface and scoring weights. The June 2024–25 class-size importer now reconciles `K-5 Average` against `K-5 Counts` and publishes only complete general-education regular-grade records. The standalone local-workbook import does not fetch or replace academic/traffic data. See [actual-data audit](docs/RELEASE-8.4.md).

## 1. What is included

- **Explore schools `/schools`:** school/ZIP, grade, borough and district filters; five priority categories; ten default indicators; one comparable cohort; actual applied weights; raw values and relative percentile points. Use the category selector to reduce visible columns without changing scores. Select up to four schools and open the shortlist for raw comparisons and a printable decision report.
- **Evidence `/policy`:** education reporting coverage, borough medians, observed pedestrian issues by ZIP and complete calendar year, source-linked exports; optional advanced cross-sectional and longitudinal research. Counts are not safety ratings or causal findings.
- **Project brief `/about` and `/methodology`:** purpose, team, data pipeline, measurement definitions, ranking formula and sources.
- School profiles, evidence passports, history, maps, private proximity, detailed research, reports and status remain available through relevant links or direct routes. They are supporting tools, not separate products. Missing records appear in concise disclosures, not repeated empty cards.

No schema migration, new dependencies or forced refresh. Your existing validated database can be reused. No new publisher records were acquired for V8.7. The same validated V8.5 snapshot is included; existing installed releases are preserved. Illustrative photos are not specific campuses.

## 2. Install locally (macOS)

Extract the ZIP next to your previous project, keeping its database and environment intact.

```sh
cd ~/Downloads/ifms-v8.7
python3.13 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-dev.txt -r requirements-browser.txt
.venv/bin/python -m pip check
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/launch.py test --browser
```

The explicit interpreter avoids the previous missing `httpx` error. To check dependencies: `.venv/bin/python -c "import httpx,fastapi,uvicorn,numpy,openpyxl,pyproj,shapefile; print('Dependencies OK')"`.

## 3. Use your existing data

Stop the old server and any refresh process. Find the existing release:

```sh
find "$HOME/Downloads" -type f -name release.sqlite
```

If the valid live database is in `~/Downloads/ifms-v8.2/live-data`:

```sh
.venv/bin/python scripts/launch.py live --existing-only --data-dir "$HOME/Downloads/ifms-v8.2/live-data"
```

Change that path to the actual directory containing `release.sqlite`. `--existing-only` will not fetch data or silently use demo records. Keep a backup. Open http://localhost:8000. For a completely separate fictional preview: `.venv/bin/python scripts/launch.py demo` (http://localhost:8001).

If you truly have no valid live database, run `.venv/bin/python scripts/launch.py preflight` and then `.venv/bin/python scripts/launch.py live --refresh` deliberately. The live builder performs catalog and collision reconciliation before publication; failures preserve a previous release. The bundled postal data is dated; supply the current official LCGMS report when updated. See [data workflow](docs/DATA.md).

## 4. Education and history (only when needed)

If your existing release already contains validated education evidence, no reimport is needed. Otherwise stop the server and use the same actual live-data directory throughout:

```sh
DATA="$HOME/Downloads/ifms-v8.2/live-data"
.venv/bin/python scripts/launch.py education --education-year 2025 --data-dir "$DATA"
# Class-size-only import, from an already downloaded June 2024–25 official workbook
.venv/bin/python -m ifms.class_size_sync --file "$PWD/source-data/class-size-2025.xlsx" --data-dir "$DATA"
# Optional longitudinal research
.venv/bin/python scripts/sync_history.py --data-dir "$DATA" --years 2023 2024 2025
```

2025 is the adapter's 2024–25 report year, not a claim that this is the newest publisher data. Verify actual source definitions and reporting periods. For reviewed optional inputs use [indicator contracts](docs/INDICATORS-V4.md) and [family evidence rules](docs/FAMILY-INTELLIGENCE-V5.md); do not invent missing values. History is atomic per year, with a report of which imports passed. Restart using the same `--data-dir` after any successful import.

## 5. Production acceptance

Keep live-only protection on and automatic refresh off during acceptance. With the live server running, in a second terminal:

```sh
cd ~/Downloads/ifms-v8.7
.venv/bin/python scripts/production_acceptance.py --require-education
```

Use `--require-ten` before advertising broad ten-indicator coverage. Review `production-evidence/production-acceptance.json` (`passed: true` required) and separately review all optional source records. `--traffic-only` is only for an explicitly restricted traffic-context pilot. Read [hosting checklist](docs/HOSTING-ACCEPTANCE.md) and test the actual host, HTTPS, load, accessibility, backups and external maps. Native browser acceptance, publisher coverage and Docker on the target host are not certified by the build environment.

## 6. Explain the project

See [two-minute project brief](docs/PROJECT-BRIEF.md), [scientific contract](docs/DECISION-SCIENCE-V7.md), [traffic research protocol](docs/RESEARCH.md), [architecture](docs/ARCHITECTURE.md), and [V8.3 verification report](docs/RELEASE-8.3.md), [V8.2 verification report](docs/RELEASE-8.2.md), [V8.1 maintenance report](docs/RELEASE-8.1.md). The existing backend includes the original evidence, statistical models and reproducibility safeguards; older experimental interfaces are not required for the presentation. The API is at `/docs`.
