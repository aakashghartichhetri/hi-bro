# V8.2 — Unified Evidence Edition

Based on the full V8.1 archive. The user requested one shared trusted system, not separate parent and government sections. This release keeps the focused visual identity and all V8.1 evidence/decision functions.

## Changes

- One search-first homepage with a single shared workflow (Discover → Compare → Investigate); no audience-selection cards, accounts or roles.
- Neutral task-based navigation: Explore schools, Evidence, Shortlist, Methodology and Data status.
- Shared school decision matrix and education/neighborhood evidence explorer; direct cross-links between the tools, with ZIP links from the issue table to schools. The evidence explorer remains citywide unless its own controls specify a different scope. A personalized preference score is not an official grade or funding signal.
- Updated project explanation, titles and decision report language; existing URLs, API model identifiers and links remain compatible. Preserved substantive family and parent survey indicator labels.
- Removed obsolete split-workspace styles. Updated cache keys to 8.2 and API version metadata to 8.2.0. No new dependencies or database migration.
- Native/offline Chromium use shared homepage assertions; native test clicks the three shared workflow links. Regression coverage verifies shared routes, removal of audience divisions, and the same published release across matrix and evidence APIs. All scientific, source, readiness and data-protection code is unchanged apart from API version metadata.

## Verification

Development verification: 362 Python cases passed (359 inherited plus 3 new); local HTTP acceptance and offline Chromium integration passed, including 5 responsive widths. A visual review identified and corrected a stale CSS selector after that first run; tests now check the trust-strip display as well. The final ZIP is independently extracted and retested; see the companion final-run results supplied with the release. The native browser suite requires real localhost navigation and must also pass on your Mac or staging host. No new live publisher values are bundled. Existing live education coverage, external source verification, hosting, HTTPS, Docker and load acceptance remain operator responsibilities. No blanket production reliability certification is implied.

Run `python scripts/launch.py test --browser`, then use `live --existing-only` with the actual validated data directory. See the README.
