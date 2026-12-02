# V8 Focus Edition — verification and scope

## Release changes

- V7.2 is the known-working baseline (operator reported success). V8 simplifies the homepage and navigation to the parent matrix and government evidence dashboard. It retires the alphabetical homepage preview and decorative catalog overlay from the primary interface. It keeps the backend API, source contracts, evidence passports, history, comparison/report, map and research capabilities available as supporting routes.
- The school search result is a single weighted matrix, not a repeated grid of cards. It uses the server's existing full filtered cohort, raw values, actual weights, percentile points and shared rank. The display-only category selector does not change scores. Missing values use a dash; unranked school rows remain present. Traffic fallback is clearly labeled as context. The matrix's shortlist shortcut replaces the floating comparison dock on this page.
- The government workspace shows primary education coverage, secondary evidence by disclosure, medians, and a new read-only `/api/v1/issues/traffic` endpoint. It selects only complete reconciled calendar years in a live release, sorts reported ZIP aggregates by the selected observed count, and retains explicit ties/age/missing ZIP/exposure caveats. Source links refer to crash and person publishers. No causal policy or funding recommendations.
- New project brief and full ten-indicator measurement table. Compressed original illustrative imagery is retained. Meaningful green/blue/gold/purple/teal category accents do not imply quality. No new runtime dependency or database migration.
- Retired duplicated old QA transcripts and old README summaries from the package; original data and scientific contracts remain. No raw person data or fictional live database is packaged.

## Tests executed during construction

- 359 Python tests passed (347 inherited and 12 new V8 cases). New cases include independent SQL issue counts for each metric, invalid inputs, complete-year selection, missing release, real zero counts, same-cohort arithmetic/pagination and navigation scope. The live readiness regression now includes the issue endpoint.
- Local HTTP acceptance passed, including government issue sorting, invalid year, 100 concurrent searches, ZIP, ranking, education and decision acceptance on isolated demo data.
- Offline Chromium integration passed on actual JS/CSS with a disposable demo API. It checked the matrix row ordering, percentile meters, view-only category selector, issue metric/year selectors, source/profile navigation, comparisons, disclosures, reporting, and responsive widths 320, 390, 768, 1024 and 1440 px. 51 internal rendered links passed the crawl. It is not native network navigation.
- JavaScript syntax checks passed. See accompanying final-package test output for the clean-extraction verification.

## Boundaries

The source code is a production candidate. The user reported V7.2 working, but that does not certify the new V8 native browser suite. Full localhost browser navigation in this environment was previously blocked; V8 native/hosting results are reported separately. Docker is unavailable here; the shared Python environment has an unrelated preinstalled moviepy/Pillow dependency conflict. Actual current NYC publisher acquisition, independent optional education evidence coverage, clean dependency installation, external links/map services, accessibility conformance, real family usability and production load/host acceptance require operator verification. No new real academic or collision data were downloaded, and demonstration records are fictional. Continue to require live-only protection and successful production acceptance before a public pilot.
