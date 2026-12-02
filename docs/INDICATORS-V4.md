# Indicator contract and public evidence lab (4.0)

## Research basis

Team source: [scoring_system.py](https://github.com/IIBrandonII/CTP-ACE-BRANDON-SIMON-PROJECT/blob/main/scoring_system.py) and [filter_data.py](https://github.com/IIBrandonII/CTP-ACE-BRANDON-SIMON-PROJECT/blob/main/filter_data.py). The original middle-school prototype proposed academics 50, health/safety 25, neighborhood 25; class sizes, ELA/math, STEM/accelerated courses, safety survey, cafeteria and ZIP crash context. The elementary pilot adapts that framework, not the old middle-school rows as current outcomes.

| Indicator | Operational definition | Six-indicator weight | Source / readiness |
|---|---|---:|---|
| ELA | Percent of tested students scoring level 3 or 4 | 20 | NYCPS SQR EMS, new adapter; live coverage not yet verified |
| Mathematics | Same definition, math | 20 | NYCPS SQR EMS |
| Class size | K–5 general education students/seats divided by classes, all offered K–5 grades | 10 | June 2024–25 detail, optional adapter; no mixing with other class types |
| Teacher safety | Favorable teacher survey safety answers (not observed incidents) | 15 | SQR exact published definition, optional; no student/teacher survey substitution |
| Attendance | Average student attendance (EMS) | 10 | NYCPS SQR, added indicator |
| Nearby traffic | Distinct reported pedestrian-involved collisions in 500 m, most recent up to 3 reconciled complete years | 25 | NYPD crashes and persons; not exposure-adjusted risk |
| Economic Need Index | Published school-level economic need, context only | 0 | SQR; no penalty for poverty; suppressed values not imputed |

Four-indicator core: ELA, math, attendance and traffic, 25 each. At least two comparable schools; auto requires 80% cohort coverage in a common academic period. A different model is explicitly labelled; scores from different cohorts/modes cannot be compared. No school-specific reweighting. The optional older v3 five-indicator model remains available for previously reviewed metrics. Parent preference modes include academic, attendance, class size, teacher climate and traffic. Class size direction (smaller preferred) is a preference assumption, not a proven optimal class size. School grades filtered are admissions eligibility, not grade-specific outcomes. Schoolwide EMS test rates can cover differing grade populations (K–5 versus K–8); no value-added claim. School selection still depends on zoning, seats, individual needs, programs, visits and actual travel routes.

## Other original indicators

School profiles retain ZIP crash counts, shares, youth/child pedestrian injury counts and missing-age bounds, school incident counts, cafeteria inspections/violations, enrollment and safety survey via existing reviewed education import. The counts are not all universal ranking inputs. Incidents require matched definitions, enrollment and reporting years; cafeteria data require verified facility/building matching (one inspection may have multiple violation rows). STEM/accelerated offerings and accessibility should be reviewed as admissions/program-fit information, not inferred from absence of keywords, and are not yet systematically imported as structured indicators. 311 infrastructure complaints and district polygon analysis are not implemented; 311 counts can reflect reporting behavior as well as infrastructure conditions. No claim of full automation for these sources. Historical team dataset audits and original research archive remain separate from current publisher snapshots.

## Source registration

- [School Quality Reports long-format NYC Open Data](https://data.cityofnewyork.us/Education/School-Quality-Reports-Data/dnpx-dfnc) — report year 2025 = 2024–25; explicitly selected, not a claim of newest release.
- [NYCPS School Quality Reports resources](https://infohub.nyced.org/reports/students-and-schools/school-quality/school-quality-reports-and-resources) and [2024–25 EMS educator guide](https://infohub.nyced.org/docs/default-source/default-document-library/finalized-2024-25-educator-guide-ems--1-1.pdf) — state test participation, survey, attendance and suppression definitions.
- [NYCPS Class size reports](https://infohub.nyced.org/reports/government-reports/class-size-reports) — choose June 2024–25 school detail, not a citywide summary.
- [NYSED SSEC](https://www.nysed.gov/student-support-services/school-safety-and-educational-climate-ssec-incident-data), [DOHMH cafeteria inspections](https://data.cityofnewyork.us/d/5ery-qagt), [NYPD crash table](https://data.cityofnewyork.us/d/h9gi-nx95), [NYPD person table](https://data.cityofnewyork.us/d/f55k-p6yu).

SQR selects exact catalogue code and display label in EMS, then checks count before and after fetching. Proportions converted to percent; nonnumeric suppressed values stay missing, core denominators below 15 are withheld, missing denominator explicitly noted. ENI above 95 is withheld rather than guessed. Only exact DBN matches. If the actual publisher uses a different label, `education-source-catalog.json` and `education-sync.json` identify it. An operator may supply `--education-mapping` JSON of exact reviewed code and label pairs (e.g. `{"ela_proficiency":{"code":"<actual code>","label":"<actual label>"}}`); never choose a subgroup, comparator, rating, or scale score. Confirm units in the publisher dictionary. Official long CSV override must have the nine named API columns; no automatic mapping of arbitrary spreadsheets. Local files are operator-supplied, their official provenance must be checked. The new API data and class-size workbook could not be downloaded here: source mappings and 4/6 indicator live coverage must be verified, not assumed. No fictional academic values are bundled as live data.

## Reproducible analysis

For a common cohort of n schools and indicator k, preferred-direction midrank percentile = 100*(number strictly worse + 0.5*number tied)/n. Weighted average gives relative score in 0–100, ties share position; n>=2. Sorting is before pagination. No missing-value imputation. Sensitivity holds cohort fixed and recomputes ranks with equal weights and with each indicator doubled, normalized to sum 100. Rank range is a scenario range, not a confidence interval or probability.

Evidence Lab `/policy` reports available counts, missing values, four-indicator coverage, unweighted school medians by borough (not student-weighted rates), and a source-linked CSV. For an exploratory school-level OLS model, ELA percentage points = intercept + beta1*(attendance/10) + beta2*(ENI/10) + borough fixed effects + error. Only same-period complete SQR records, minimum 30 schools, residual df>=20, rank/condition/leverage checks. HC3 robust standard errors and 95% normal-approximation model intervals. Not causal, no individual prediction, selection and omitted variables remain, spatial dependence is not corrected. No ranking adjustment for ENI, no funding allocation or sanction recommendation. Do not use relative rankings as accountability decisions. Existing missing-age identification bounds are not sampling confidence intervals. Counts are reported records, not probabilities of a child being injured.

Data science (engineering, EDA, spatial joins, comparative model, provenance, data quality) is the main project. Econometrics and statistics/probability overlap with it; 95+8+2=105%, not exclusive percentages. This release adds substantive methods, not arbitrary measured discipline percentages.
