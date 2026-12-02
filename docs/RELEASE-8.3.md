# V8.3 — Editorial Evidence Edition

This presentation-focused update is based on the complete V8.2 release. The single shared workflow, statistical models, data gates, API contracts, database schema and publication rules are preserved. The only backend source change is the API version string.

## Visual experience

- Warm forest-green photographic hero, gold editorial emphasis, Georgia serif headings and system sans-serif interface text; no external font requests.
- Three locally hosted, compressed WebP photographic illustrations. All are derived from previously generated design concepts, not photographs verified to depict actual schools or families. The third asset, `school-day.webp`, uses a photo-only crop of the school-profile concept, excluding the fictional school name and UI text. Contextual captions distinguish these illustrations from campus evidence.
- Shared workflow cards with distinct green, blue and teal category accents. No separate user-role experiences, no new service duplication or extra promotional pages.
- Release-driven homepage ribbon uses the existing status response: catalog count, imported school-quality row count if present, and complete traffic periods if present. It excludes partial periods and does not invent counts. Education rows are not necessarily usable metrics or distinct schools. Demo values remain explicitly labeled.
- Color-coded evidence panels, readable matrix headers and scores, improved contrast, keyboard focus, local map artwork, responsive layouts and reduced-motion handling. Missing data remain in a single disclosure. All photo assets and existing local SVG graphics are served by the application.
- New asset cache keys and release metadata: 8.3. No extra dependencies or database migration.

## Verification

The revised source passed 363 pytest cases (362 inherited plus a new image asset case), HTTP acceptance including 100 concurrent requests, JavaScript syntax validation and the offline Chromium component suite. The latter exercised all main routes, 51 distinct internal links, five screen widths (320, 390, 768, 1024, 1440), the reduced-motion homepage contract, new workflow accent colors and footer contrast, keyboard controls, sparse education data, and original data/decision interactions. This is offline component integration with the real API, not a native network-navigation pass. The V8.2 backend source comparison confirms all Python modules are byte-identical apart from the API version string. No genuine data records are included or modified.

The user's December 2, 2026 log establishes that the V8.2 live database has 747 school records and 2,181 imported school-quality rows; 725 schools have complete core educational evidence. The separate class-size import failed on an unrecognized workbook layout. V8.3 does not claim to correct that parser without the official workbook itself. Reuse the successfully published V8.2 database and keep any unavailable indicators unavailable. Native browser acceptance, actual education source coverage, target-host, Docker, accessibility and production acceptance remain separate checks.

## Run

Stop the V8.2 server, extract this edition alongside it, and use the installed V8.2 interpreter and validated V8.2 data directory:

```sh
cd ~/Downloads/ifms-v8.3
PY="$HOME/Downloads/ifms-v8.2/.venv/bin/python"
DATA="$HOME/Downloads/ifms-v8.2/live-data"
"$PY" scripts/launch.py test --browser
"$PY" scripts/launch.py live --existing-only --data-dir "$DATA"
```

No full data refresh or reinstall is needed when using those existing paths. See README for clean installation and production acceptance.
