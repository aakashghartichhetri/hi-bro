# School discovery and relative ranking (v3.6)

## Upgrade an existing verified live release

No database schema migration and no new publisher import are required for rankings. Stop the previous server (and any refresh) before starting the new version. Unzip the new project into a separate folder. Use the existing Python 3.13 virtual environment if dependencies are already installed, or install the supplied requirements in a new environment. From the new project directory:

```sh
python scripts/launch.py live --data-dir "$HOME/Downloads/ifms/live-data"
```

The launcher runs local release validation before serving. If the existing release fails that validation, investigate the report; do not bypass it. For a clean copy rather than shared storage, stop both processes and copy the existing live-data folder before launching. Do not run both automatic refresh workers against the same folder. No `--refresh` is needed just to change ranking or UI.

Open `/schools?q=11374&grade=5` on the local server. An exact five-digit search is treated as a ZIP filter. Results are ranked by default in the website; the API preserves its old alphabetical default unless `sort=auto` or another preference is requested.

In a second terminal:

```sh
python scripts/ranking_acceptance.py --base http://127.0.0.1:8000 --zip 11374 --grade 5 --require-live
```

This checks all ordering modes, exact ZIP matches, pagination, rank/score consistency and raw school proximity counts against the school detail API. It prints the actual automatic results and reports how many could be ranked. It is read-only, not an independent publisher audit, and may correctly report unranked schools. The exact four-school live ordering has not been executed in the development environment; no real scores are asserted in the package.

## Ranking method

The five proposed balanced weights are ELA proficiency 20%, math proficiency 20%, positive school safety survey responses 25%, average class size 15%, and pedestrian-involved reported collisions within 500 m 20%. Higher proficiency and positive survey responses are preferred, lower average class size and lower collision counts are preferred. These are initial design choices, not validated family preferences. The separate learning, climate, class size and traffic choices let a family select a different priority. There is no predictive model or universal safety score.

For each metric, compute a midrank percentile among comparable schools: `100 * (number with strictly worse value + 0.5 * number with equal value) / n`. Equal values have equal percentiles. Weighted mean of those percentiles is the relative score. Displayed scores are rounded to two decimals; equal displayed scores share competition rank (1, 1, 3). Sort the entire filtered cohort before pagination, then show unranked matches by school name. Scores vary with the filtered group; they are not percentages of school quality or probability of an outcome. A single school cannot be scored relative to itself.

Use reviewed education records marked `available` from the same explicit academic year (e.g. 2024–2025). Reviewers must ensure the same definitions, tested populations, survey question groups and grade/class-size scope across schools. A matching academic year alone does not certify comparability. Duplicate normalized periods are withheld. Synthetic demo values remain demo-only. The default balanced comparison requires every matching school to have all five components for a common academic year. Otherwise it switches explicitly to a traffic-context-only ordering, if at least two comparable schools have traffic records. Explicit priority selections can rank the complete subset and leave other schools unranked. Missing, suppressed, partial and invalid observations do not become zero and no per-school reweighting is applied.

Traffic uses the latest up to three completed calendar years in the release, same radius and window for all schools, with a usable school point and complete aggregate rows. No current partial year is included. Show raw counts and the number of reported nonfatal pedestrian injuries ages 5–11 as context (not a separate weighted component). Collision counts depend on exposure, reporting, road layout, geographic missingness, and potentially historical school site locations. They are not an individual safety probability, and a lower count does not establish that a school is safer or academically better. ZIP is a school postal filter, not a measured distance, attendance zone, admissions eligibility or travel route. There is no actual route-to-school ranking.

## Enabling a fuller ranking

Publish comparable reviewed education metrics with the existing reviewed education pipeline. See README section on team research and `docs/DATA.md`. The schema is `school_id,metric,period,value,status,source_url,notes`. Required balanced keys: `ela_proficiency`, `math_proficiency`, `survey_safety`, `class_size`; use the same reviewed academic year and definitions across schools. NYCPS school survey, class size reports and NYSED academic results are documented in the sources page. This release does not automatically fetch them. Never enter guessed values to make rankings appear. Cafeteria findings, school-reported incidents, and other useful context can be displayed in profiles when reviewed; they are not automatically added to this initial formula. Absolute counts without suitable denominators and comparable definitions are inappropriate for school-wide quality scores. User-selected weights and validated exposure-adjusted measures are future improvements.

## Testing scope

The new tests include rank direction, ties, exact ZIP and grade filters, ranking before pagination, missing records, mixed reporting years, fallback, suppression, invalid sort and zero/single result cases. A controlled test uses the four DBNs in the user's 11374 screenshot with artificial collision values to verify sorting; it is not actual 11374 evidence. Actual HTTP acceptance used the demo database. JavaScript syntax checked; Chromium launched but navigation to localhost was blocked by administrator policy. Run `python scripts/launch.py test --browser` on Mac to verify the new UI. Existing live catalog, publisher and hosted gates are unchanged.
