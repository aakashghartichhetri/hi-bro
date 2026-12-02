# Data guide

## Live sources

- NYCPS directory: https://infohub.nyced.org/reports/admissions-and-enrollment/directory-data
- Fall 2026 workbook: https://infohub.nyced.org/docs/default-source/default-document-library/ose/fall-2026---es-directory-data-wgo.xlsx
- NYPD crashes: https://data.cityofnewyork.us/d/h9gi-nx95
- NYPD persons: https://data.cityofnewyork.us/d/f55k-p6yu

The application reads the workbook (or CSV) and recognizes normalized field aliases. If the publisher schema differs, use the original source to produce a reviewed CSV with `dbn,school_name,gradespan,zip,latitude,longitude,address,website,phone,overview`. Grade range must explicitly include K–5; coordinate values must be real WGS84 school coordinates. Do not fabricate missing values. Directory scope is publisher directory membership, not proof of an active school census. Co-located schools may share a point. Admissions program rows are consolidated by DBN with explicit grade unions; conflicting geographic fields are withheld. Review ambiguous sites and missing charter/specialized schools. Coordinates may need separate verified school point data from https://data.cityofnewyork.us/d/jfju-ynrr. Missing coordinates disable proximity metrics and map markers. Keep the source workbook and normalization script in your own protected data archive.

Traffic imports use a common crash-date window and opaque text identifiers (including hexadecimal IDs and leading zeros). Text keyset cursors are quoted in SoQL, and crash-to-person joins preserve the exact identifier. All crash events are retained for denominators; pedestrian persons (all ages) are selected for involvement and injury measures. A crash is counted once, even when multiple persons are involved. Injured persons are counted once per source row. Fatalities are not included in nonfatal injury counts. Unknown ages are excluded from known-age proportions. Ages 5–11 are an approximation, not a student's school enrollment. ZIP totals use reported ZIP, not ZCTA polygons. The citywide total includes missing ZIP and location. School radius uses the selected directory or historical source-reference point, not historical school location, walking distance or school zone. Overlapping radius counts cannot be summed across schools. The importer checks count reconciliation, IDs, orphan pedestrians, and records geographic and age coverage. It cannot prove upstream completeness or freeze a mutable API snapshot. Do not interpret a reported zero as proof that no incident occurred. Annual records use half-open calendar periods, YTD excludes today's incomplete records.

## Geographic source acquisition (v3.2)

The authoritative download URL listed by data.gov is https://data.cityofnewyork.us/download/jfju-ynrr/application/x-zip-compressed (catalog https://catalog.data.gov/dataset/school-point-locations). It is a shapefile ZIP published November 2024, not proof of current campus location. The importer requires a complete shapefile and a declared projection, converts point geometry to WGS84 with `always_xy=True`, filters to NYC bounds, and retains DBN/ZIP/address/geometry only. The source archive and canonical converted payload are fingerprinted. An explicit local ZIP or GeoJSON override bypasses network point acquisition without bypassing coverage checks. No unsupported legacy export is retried. Failed acquisition reports an actionable local-file override.

## Reviewed school indicators

Save `data/reviewed-education.csv` (or set `IFMS_EDUCATION_CSV`) with this exact header. Example only — do not import the example into live mode:

```csv
school_id,metric,period,value,status,source_url,notes
01M001,class_size,2024-2025,22.1,available,https://infohub.nyced.org/reports/government-reports/class-size-reports,Verified grade and program weighted definition
01M001,school_incidents,2024-2025,,suppressed,https://www.nysed.gov/student-support-services/school-safety-and-educational-climate-ssec-incident-data,Source suppressed count
```

Supported metrics: `enrollment`, `class_size`, `survey_safety`, `school_incidents`, `cafeteria_inspections`, `cafeteria_violations`, `ela_proficiency`, `math_proficiency`. Percent metrics are 0–100. States: `available`, `partial`, `suppressed`, `not_available`. Suppressed/unavailable rows must have blank values. DBN must exist in the release. A source URL, notes and period are required. Use identical definitions for each metric across schools and periods; this release cannot automatically check cohort or inspection grain compatibility. The comparison interface refuses different periods, missing and partial education values but the team must validate underlying semantic consistency. Verify grade cohorts, test eligibility, student enrollment denominators, suppression rules and shared cafeteria facility mapping before import. Never merge cafeterias solely by name or lat/lon.

## Publication

Brandon checks source coverage and matching. Simon checks denominators, sample sizes, limitations and interpretations. Ace verifies app and deployment. Preserve the downloaded raw files/checksums outside Git. The SQLite release stores only directory and aggregate values, not person-level records. The importer currently records workbook checksum and aggregate coverage, not a complete immutable archive of every traffic response. For research-grade repeatability archive official query outputs and methodology versions independently. No inferential conclusions are supplied by this application.

## Evidence and v3 catalog gates

The release records year-specific SHA-256 fingerprints of the ordered crash and pedestrian query projections, crash-table pedestrian casualty totals, person-table injury counts and their discrepancy. `/api/v1/evidence` and CSV exports provide an aggregate fingerprint, known-age sensitivity bounds, radius sensitivity and reconciliation checks. `python -m ifms.verify --require-live --cross-check` independently re-queries publisher record counts. A successful count match is not proof of immutable rows or complete reporting; retain original authorized snapshots externally if needed. The current version still does not automatically archive raw person rows or implement 311 or polygon joins.


Use `scripts/check_catalog.py` for preflight before traffic import. The geographic reference is published in 2024; verify campus currency. `scripts/prepare_team.py` stages partial historical indicators and audit metadata, with no automatic cafeteria name join. `python -m ifms.publish_team --audit ... --education ... --reviewed` publishes approved inputs without re-downloading traffic. Keep reviewed source files in live-data for future refreshes.
