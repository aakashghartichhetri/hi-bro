# V8.7 — Editorial Cinema

## Scope and visual references

This is an original, minimalist redesign of the V8.6 ready-to-run application. The Nissan Rogue Hybrid product page and supplied screenshot inform the full-width photographic composition, black masthead, monochrome navigation and restrained rounded actions. The New York Times informs the editorial type hierarchy, generous white space, fine rules and functional sans-serif controls. The Times homepage was not accessible for direct inspection; secondary typography references describe its custom Cheltenham, Imperial and Franklin families. This release uses system Georgia / Times New Roman and Arial / Helvetica instead of copying or redistributing proprietary typefaces, logos, CSS or brand assets. All three previously generated illustrative photographs remain local and labeled; none is presented as a specific campus photograph.

## Route-by-route review

| Route | Editorial changes |
|---|---|
| `/` | One concise headline and supporting sentence; full-width dark photo; direct search; a factual release summary and three shared tasks. |
| `/schools` | Short headings for filtering, priorities and results. Program/priority controls remain collapsible; detailed and compact matrix modes preserved. |
| `/schools/{id}` | Concise evidence labels and unified profile surfaces; available measurements remain prominent, missing records grouped. |
| `/compare` | Direct comparison heading, raw evidence and shortlist controls; no separate audience experience. |
| `/policy` | Shorter citywide narrative, education and neighborhood sections, advanced research disclosure, source links. |
| `/decision` | Concise guided-priorities language; input, interpreted filters and provenance retained. |
| `/nearby` | Direct proximity heading; straight-line distance limitations and privacy safeguards preserved. |
| `/map` | Concise geographic evidence heading; existing layers, scale and map interaction remain. |
| `/passport/{id}` | Direct definitions, sources and gaps; reproducible hashes preserved. |
| `/history/{id}` and `/trends` | Shorter longitudinal headings; matched-school and methodological caveats remain. |
| `/family-report` | Direct report title; existing printable and CSV evidence. |
| `/research` | Shorter validation, age/radius sensitivity and traffic section headings; full technical tables retained. |
| `/methodology`, `/about`, `/status` | Plain editorial headings, reading-serif body text for explanatory pages, evidence and source links retained. |
| `/help`, `/privacy`, `/team` | Concise introductory copy; original substantive privacy, usability and historical provenance retained. |

All routes use the shared black/white/gray design, with evidence category accents and warning colors preserved where informative. No role separation, scoring changes, schema migration, new dependencies, or additional publisher acquisition. The V8.6 database is byte-for-byte identical (SHA-256 in `bundled-data/manifest.json`).

## Verification executed

- 372 Python regression tests passed; JavaScript syntax checks passed.
- Bundled actual-data HTTP acceptance passed all five groups (HTTP smoke, ZIP, ranking, education and decision science), including 100 concurrent HTTP requests. The audit used a temporary copy and verified the database remained unchanged.
- Offline Chromium component suite passed, covering every main and secondary route at desktop and 390px; eight main tools also checked at widths 320, 390, 768, 1024 and 1440. 52 rendered internal links passed. Keyboard dialog focus restoration, reduced motion, masthead/footer contrast and full-width hero tested. The research-heading assertion was updated to match the simplified copy while preserving the existing functional checks.
- Actual bundled database UI: home, original ZIP 11374 grade 5 decision matrix, school profile and evidence explorer rendered and checked at 390px and 1440px. Score display switching does not change ranking values. Screenshots are offline Chromium renders of the real frontend and genuine API responses.
- Existing V8.5/8.6 auto-start script and Docker configuration retained. Full native browser navigation, Docker runtime, current publisher re-verification and public HTTPS hosting acceptance remain separate checks in the target environment.

## Data limitations

747 elementary schools, 7,031 education rows, 503 available class-size measurements, three academic periods ending 2025, four complete calendar traffic periods plus partial 2026. The snapshot contains processed traffic aggregates. Five of ten proposed indicator types have genuine values. Missing survey, academic-progress and cafeteria measurements are not fabricated. The original fallback model and source limitations remain disclosed.

## Run

Extract `ifms-v8.7`. With Python 3.13 installed, run `sh start.sh` and open http://localhost:8000. The first start may require internet for Python dependencies. No school/traffic/education dataset download is required. Existing runtime releases are never overwritten by the seed command. See QUICKSTART for staging and production acceptance.
