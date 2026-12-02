# iFindMySchool V8.7 — Monochrome UI

The archive includes the actual validated aggregate database from the December 2, 2026 acquisition, enriched with the supplied June 2025 class-size workbook. No data download or API key is needed to start. Internet access may be needed to install Python dependencies or load external map tiles. This is a dated snapshot, not a continuously live connection to publishers.

## Mac / Linux

Extract the archive. Open a terminal in `ifms-v8.7` (Python 3.13 must already be installed):

```sh
cd ~/Downloads/hi-bro-monochrome-ui
sh start.sh
```

Open http://localhost:8000. Stop with Ctrl+C. The same command starts it again. For a different port: `sh start.sh --port 8002`.

The script installs runtime packages into a project-local `.venv` if needed, checks dependencies, verifies the included snapshot and creates `live-data/release.sqlite` only if no database exists. It never downloads publisher data or overwrites an existing release. To use an existing interpreter without creating a new environment:

```sh
/path/to/python scripts/seed_live.py
/path/to/python scripts/launch.py live --existing-only
```

## Optional verification on your own machine

```sh
.venv/bin/python -m pip install -r requirements-dev.txt -r requirements-browser.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/launch.py test --browser
.venv/bin/python scripts/bundled_acceptance.py --browser --output snapshot-audit.json
```

The second audit uses a disposable copy of the actual bundled snapshot and never contacts publishers. It does not overwrite your running database. Before public deployment, separately run `scripts/production_acceptance.py --require-education` with the live application running and browser dependencies installed. That audit re-fetches official publisher records; revisions can require an intentional refresh. `--require-ten` is not appropriate for this snapshot: only five indicator types are available.

## Docker staging

```sh
docker compose up --build -d
docker compose ps
```

Open http://localhost:8000. The Docker entrypoint seeds an empty persistent volume without publisher acquisition and refuses invalid existing databases. It does not overwrite an existing volume. Docker and HTTPS host acceptance are separate deployment checks. Use an HTTPS reverse proxy for public access, restrict the origin port, configure monitoring, backups and operator contact details. Do not delete a persistent volume merely to update the code. Use a dedicated project/volume for an isolated staging test. `docker compose down` stops the containers without deleting the volume.

## Data coverage and limits

747 schools, 744 postal ZIPs, 743 mapped schools. 454,300 collision records and 48,949 pedestrian records were used to calculate aggregate traffic evidence. 2022–2025 complete calendar periods and partial 2026 (exclusive end December 2). 7,031 education rows including 14 suppressed/unavailable observations, three academic periods ending 2025, and 503 verified class-size values. The bundled SQLite contains aggregates, not the original individual collision/person records. The complete ten-indicator design is preserved, but only five types have actual data; the default recommendation uses a comparable fallback. Survey, cafeteria and matched-cohort growth values are not included. The source catalogue identifies a growth variable, not its values. Optional sources are documented; no missing values have been guessed.

See `bundled-data/manifest.json`, `evidence/`, and `source-data/`. Original dated source reports are distinct from newly executed local checks. The class-size workbook and postal snapshot are included for reproducibility; do not manually edit the immutable seed. Back up `live-data/` before intentional updates. Maps and source links need internet access. Source records can change after the acquisition date.

## Windows (PowerShell)

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/seed_live.py
.\.venv\Scripts\python.exe scripts/launch.py live --existing-only
```

Open http://localhost:8000. The UI uses a black background and white text. Charts and map evidence use grayscale marks to preserve meaning; print output remains paper-friendly.
