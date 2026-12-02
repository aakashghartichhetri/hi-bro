# iFindMySchool — Why, what, how, and what we measure

## 1. Why we built it

Parents must piece together school performance, programs, classroom life and neighborhood records. Public agencies need transparent evidence about educational conditions and pedestrian incidents. Our goal is to make those records easier to understand, without replacing official admissions processes or making unsupported claims about schools.

## 2. What we built

One shared educational decision platform, open to everyone. Explore schools, select comparison priorities, inspect a decision matrix and shortlist, and investigate citywide educational and neighborhood evidence. All tools use the same validated release. No audience-specific sections, accounts or role selection are required. Raw aggregate observations, rather than personalized scores, support public-issue investigation; no score is a funding recommendation.

## 3. How we built it

Brandon worked on data cleaning; Simon on statistical research; Ace on application development. Python data adapters acquire and validate public records, use exact DBNs and collision IDs, calculate aggregates and school-centered geographic buffers, and publish a validated SQLite snapshot atomically. FastAPI serves the data; HTML, CSS and JavaScript provide the responsive interface. No person-level records are publicly served. The live-only gate blocks incomplete releases.

## 4. How the decision matrix works

1. Filter by school ZIP, name, grade, borough or district. A ZIP is not a school zone.
2. Choose comparison priorities across five categories. The default category weights are learning 35%, teaching 20%, safety and health 20%, family engagement 15%, neighborhood 10%.
3. Select a common comparison model and reporting period. For each indicator, a school receives `100 × (strictly less preferred + 0.5 × tied) / N` percentile points in the comparable cohort. Smaller class sizes and fewer recorded collisions receive more preferred percentiles.
4. Calculate the weighted mean using the actual applied weights. Equal scores share a position; schools without comparable evidence stay unranked. If the full model is unavailable, the named fallback model and actual weights are disclosed. A traffic-only result is not a school-quality recommendation.

### Ten default indicators

| Category | Measure | Weight | Measurement |
|---|---|---:|---|
| Learning | Matched ELA progress | 15% | Grade 3 Level 2 starters reaching Level 3/4 in grade 5; matched cohort, not schoolwide growth |
| Learning | ELA proficiency | 10% | Published proficient share |
| Learning | Math proficiency | 10% | Published proficient share |
| Teaching | Instructional leadership | 12% | Favorable teacher survey responses |
| Teaching | Class size | 8% | Average general education students per class, weighted by class count |
| Safety & health | Teacher safety | 15% | Favorable teacher survey responses |
| Safety & health | Cafeteria | 5% | Reviewed inspection visits without recorded critical citations |
| Family engagement | Attendance | 8% | Published average attendance rate |
| Family engagement | Parent–teacher trust | 7% | Favorable parent survey responses |
| Neighborhood | Pedestrian-involved collisions | 10% | Recorded count within 500 m over common complete reconciled calendar years |

All weights are product choices, not scientifically established measures of child outcomes. Actual data coverage and definitions matter; schoolwide participants may differ from the grade selected. Do not use economic need as a negative ranking factor.

## 5. What the shared evidence explorer reveals

- Education indicator availability and unweighted borough medians among reporting schools for one period.
- Recorded pedestrian-involved collisions, nonfatal pedestrian injuries and injuries among ages 5–11 by reported ZIP for complete reconciled calendar years. Unknown ages are not treated as adults; no exposure-adjusted risk is estimated. Missing ZIPs are not zero. Counts are not proof of where intervention is most effective.
- Optional source-linked exports, geographic evidence and exploratory OLS/panel associations. Review coverage and methods before making any policy inference. Associations are not causal.

## 6. A two-minute demo

1. Home: explain the single platform and shared evidence foundation (20 seconds).
2. School decision matrix: pick a ZIP and grade, change priorities, show the actual weights, raw values, relative scores and the shortlisted schools (45 seconds).
3. Evidence explorer: select an academic indicator and compare reporting coverage/borough medians; switch the traffic measure and complete year (35 seconds).
4. Explain data sources, matching, validation, formula and limitations (20 seconds). If running demo mode, clearly say that all examples are fictional. Never quote a demonstration number as a real finding.
