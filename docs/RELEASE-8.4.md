# V8.4 — Validated class-size update

V8.3 frontend and scoring weights are unchanged. The actual operator-provided June 2024–25 class-size workbook exposed two recognized K–5 tables. The previous parser correctly refused ambiguous tables but did not recognize the workbook's paired summary/distribution structure.

The updated parser explicitly identifies `K-5 Average` and `K-5 Counts`. It independently sums the distribution buckets by DBN, grade, program and compares all student and class counts against the average sheet. In the supplied workbook, all 10,057 groups reconcile, from 10,057 average rows and 15,095 count rows. Middle/high school and pupil–teacher ratio tables are not class-size inputs. No reported average is averaged again. The metric is total general-education students/seats divided by classes across the explicit regular K–5 grades observed in the workbook and those listed in the catalog. This avoids a grade-5-only average being described as a schoolwide elementary result where additional grades exist in the workbook. Mixed-program and special classes are not included. This is a dated June 2025 general-education snapshot, not current all-program class size. Current admission-grade lists can differ from historical grade scope.

## Actual operator data

- 747 directory schools, 503 new available class-size rows (67.34%). 187 schools had incomplete regular-grade general-education coverage, 52 had no general-education rows in regular grades, 5 had no regular K–5 workbook rows. These 244 schools are withheld, not assigned zero.
- Original 6,528 education rows retained exactly; 7,031 total education rows after publication. All school rows, traffic rows and non-class-size provenance preserved exactly.
- Original postal CSV SHA-256 matches its manifest. SQLite integrity and foreign-key checks pass. All nine local live verification gates pass. Publisher refetch not repeated here because external DNS failed; operator's previous publisher cross-check evidence remains separate.
- 723 schools have four core indicators in common latest period, and four in ZIP 11374 grade 5. Default family-match still uses the four-indicator core fallback; explicit class-size ranking, school profiles, passport, map, evidence dashboard and CSV expose the new metric. No scoring weights were changed.
- The class-size map has 502 available mapped schools. 503 values pass independent ratio arithmetic checks.
- 367 automated tests passed. Nine live API paths exercised against the actual copied database, not fictional data. Native browser acceptance and external publisher re-fetch were not repeated. Static interface assets remain identical to V8.3.

The full uploaded 2025 source catalog contains the exact EMS matched-cohort ELA progress variable `prof_pct_watn3_elalevel2` (685 publisher rows across all EMS schools, not a count of available elementary schools). No teacher safety, instructional leadership, parent trust or economic need variables were identified in the EMS catalog. Their actual values are not supplied. Review the 2024–25 School Quality Reports citywide workbook and matching-year teacher/family survey workbooks before publishing more records; no inference from metric counts or arbitrary substitution. The existing matched-cohort numerator/denominator requirement is unchanged. The original workbook and operator database are not bundled into public application source. Separate enriched database is available to the operator.

## Safe class-size-only import

Stop server and refresh processes. Use the real existing data folder and downloaded workbook. Back up the database, then:

```sh
python -m ifms.class_size_sync --file /path/to/class-size-2025.xlsx --data-dir /path/to/live-data
```

This is local-only, takes the existing publication lock, validates the original release, creates a candidate via SQLite backup, validates the candidate and compares unrelated rows, and atomically replaces the release only on success. Run `scripts/launch.py live --existing-only --data-dir /path/to/live-data` to launch. Preserve source and backups outside version control. Original combined SQR/class-size importer uses the same publication helper. No new dependencies, no schema migration, no forced traffic acquisition.
