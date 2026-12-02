# Research protocol — traffic-descriptive-v2

## Research question

How do reported traffic collision counts and recorded pedestrian injuries vary over time, across reported NYC ZIP areas, and within consistent straight-line buffers around current elementary-school directory points? How sensitive is the picture to unknown age and choice of radius?

## Study population and unit

All reported crash records returned by the official NYPD crash dataset for each requested half-open date window. Pedestrian persons are selected from all ages, linked by COLLISION_ID, and counted once per source UNIQUE_ID. School identity is DBN; directory membership with explicit K–5 grade overlap is the current scope (not a verified active-school census). One crash may lie inside multiple school buffers. Spatial points are WGS84; spherical great-circle distance with radius 6,371 km approximates meters. The 250 m/500 m comparison is a sensitivity analysis, not a claim about routes or zones. ZIP is a reported postal field, not district boundaries. Current sites applied to historical crashes may differ from historical sites.

## Definitions and computations

| Metric | Computation | Interpretation |
|---|---|---|
| Reported crashes | Distinct collision IDs | Recorded events, not injury probability |
| Pedestrian-involved crashes | Distinct crashes with pedestrian row or pedestrian casualty in crash record | Recorded involvement, not all actual involvement |
| Pedestrian crash share | Pedestrian-involved / all crashes | Conditional on a recorded crash |
| Nonfatal pedestrian injuries | Pedestrian person records with outcome Injured | Person records, not unique people over time |
| Elementary-age injured pedestrians | Valid integer age 5–11 among nonfatal pedestrian injuries | Approximation, not confirmed enrollment |
| Youth injuries | Age 0–17 among nonfatal pedestrian injuries | Separate cohort |
| Known-age child share | Child injuries / injured pedestrians with valid age | Conditional on known age |
| Age coverage | Known age / injured pedestrians | Observability |
| Missing age identification bounds | child injuries / all injuries to (child injuries + unknown ages) / all injuries | Extreme assignments; not confidence intervals |
| Annual crash change | 100 × (current − previous) / previous | Adjacent completed calendar periods only, baseline > 0 |
| Radius sensitivity | Median across school sites of 100 × 250 m crashes / 500 m crashes for nonzero 500 m count | Dependence on area definition |

Unknown ages stay unknown. Zero denominator produces unavailable. No fatalities are counted in nonfatal injuries. A crash table pedestrian injury total is separately reconciled to nonfatal person rows; differences are disclosed for review and are not automatically overwritten. Missing locations are counted in citywide totals but excluded from proximity. Missing ZIP records are excluded from ZIP totals. Census-like descriptive records are not an independent random sample; no unsupported significance tests or confidence intervals are claimed. Real pedestrian exposure, route use, traffic volumes, and school attendance links are not available. No causal or individual safety prediction is valid from this design.

## Evidence and QA

The research page and `/api/v1/evidence` include coverage notes, internal integrity, school counts, metric invariants, radius nesting, references, ZIP reconciliation and year reconciliation. The aggregate content hash covers canonical sorted school, traffic, and education rows, not the entire database file or raw upstream records. The live importer records query-projection SHA-256 fingerprints and counts by year. Exported CSV rows are labeled by mode and release. Raw API projections are not archived automatically; preserve authorized raw snapshots separately for independent row-level reproducibility, with restricted access and data retention. A count match is not proof of unchanged rows; source revisions remain possible.

## Real-data acceptance worksheet

Before claiming empirical results, fill in actual measured values (do not use demo results):

- Release identifier, retrieval date, directory file checksum, methodology version, aggregate fingerprint.
- Directory school count and distribution by borough/grade; ZIP/coordinate coverage; review conflicting DBNs and source exclusions.
- Years and dates, unique crash counts, person row counts, orphan count, missing location/ZIP, age coverage, injury source discrepancy, and independent source count checks.
- At least five school profiles checked directly against directory records and ten ZIP/year counts checked using independent source queries.
- Compare full-year periods only; report latest partial year separately. Explain notable patterns using observed counts and limitations, not invented explanations.
- Brandon verifies source and joins; Simon verifies computations and interpretation; Ace verifies app and launch. Record signatures or GitHub review references.

## Future research, not implemented

Test school incident rates using enrollment and comparable reporting periods once source data and suppression are reviewed. For exposure-adjusted analysis, obtain appropriate pedestrian counts and contextual data; pre-register hypotheses, choose appropriate count models, evaluate spatial autocorrelation, confounding, uncertainty and held-out validation. Do not make school safety predictions or rank children by neighborhood data. An ML model is optional and should answer a defensible question, not be added merely for a hackathon label.
