# V8.6 — Luminous Atlas

A visual and interaction upgrade of the V8.5 ready-to-run snapshot. The exact bundled database, data-source files and manifest are unchanged. No new publisher records, dependency or schema migration. Original generated illustrative imagery is retained and labeled. The app still serves all audiences in one common evidence system.

## Changes
- A five-color identity strip, richer editorial hero, gradient surfaces, colored evidence groups, updated card hierarchy, and responsive typography. Colors identify evidence types, not safety/quality grades.
- Compact matrix display toggles percentile details while preserving raw values, score, cohort and rank. Horizontal matrix controls are hidden when all columns fit. Category filtering is unchanged. The controls are keyboard accessible and use native buttons.
- In-page evidence navigation jumps to education, neighborhood and advanced research; opens the latter disclosure and moves keyboard focus. Reduced-motion preference is respected.
- Homepage distinguishes school-quality report rows (6,528) from all education rows (7,031, including 503 class-size records).
- Asset cache keys updated; no externally hosted fonts or new JS framework.

## Verification
- 372 regression tests passed, including inherited data validation and scoring checks. JS syntax checks passed.
- Full bundled live HTTP acceptance passed: smoke, ZIP, ranking, education, decision; 100 concurrent requests. The tested snapshot stayed unchanged.
- Offline Chromium component suite passed with 51 internal links and five widths (320–1440px). New controls tested for unchanged scores and values, focus and navigation.
- A separate offline Chromium test rendered the actual 747-school snapshot on home, ZIP 11374 grade 5 matrix, school profile and evidence page at 390 and 1440px. This does not replace native browser navigation or guarantee external tile availability.
- No native browser or Docker hosting certification; prior environment localhost browser restriction and external publisher limitations remain. Public deployment requires staging, HTTPS and fresh publisher checks. Only five of the proposed ten indicator types have usable source data.

## Startup
Extract `ifms-v8.6` and run `sh start.sh`. Python 3.13 must be installed. Dependencies may need internet, but no publisher download is required. Existing runtime data is not overwritten. Optional actual UI test: install dev/browser requirements, run `python scripts/browser_live_snapshot.py` (set IFMS_CHROMIUM to a Chromium executable if necessary). For public deployment see QUICKSTART and hosting acceptance documentation.
