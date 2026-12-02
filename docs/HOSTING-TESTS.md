# v3.5 verification record — December 1, 2026

## Actual executed checks

* Reopened the original uploaded UTF-16 HTML `lcgms.xlsx`; extracted 1,901 usable DBNs from 1,904 source rows and verified the exact postal tuples equal the included minimized snapshot. Original and derived fingerprints retained. 174 distinct ZIP strings, not exclusively elementary schools.
* All 180 Python cases passed, including 153 existing regressions and 27 new cases for address normalization, exact identity and building checks, duplicate admissions addresses, unrelated coordinate protection, and diagnostic failure capture. Ran under conflicting live-only and refresh environment variables.
* A controlled 747-school integration test uses real postal DBNs/ZIPs/building codes, synthetic grade eligibility and synthetic point coordinates. It successfully joined all 747 ZIPs and retained 743 coordinates. This is not the current real elementary catalog or a geographic accuracy test.
* Disposable demo HTTP acceptance passed: 8 fictional schools, 10 internal audit checks, all demo ZIPs, 100 concurrent search requests. JavaScript syntax passed.
* Real postal-only local HTTP benchmark passed across 174 distinct ZIPs and 500 concurrent queries with 16 workers. See ACTUAL-POSTAL-HTTP.json. It is not full live traffic or production capacity evidence.
* No changes to coverage thresholds. Failed preflight diagnostics are tested to leave an existing database unchanged.

## User-reported prior results

The user ran the v3.4 dependency installation, 153 Python tests, demo browser acceptance and actual postal-only HTTP tests successfully on macOS. Actual full catalog join failed with 0/747 ZIPs and 743/747 coordinates. This version addresses the suspected address comparison defect; the exact live join remains unverified.

## Outstanding acceptance gates

Actual admissions workbook and point file not supplied, and publisher DNS unavailable here. No new live traffic download, complete actual catalog join, publisher ZIP reconciliation, final browser run, Docker runtime or hosting capacity certification. Six CI environments configured, not run. A successful preflight and full live verification on the target host are required. Historical education inputs still need review; automated education ingestion, cafeteria reconciliation, 311 and district polygon analysis remain incomplete. No guarantee of zero errors. Original repositories untouched. See README and HOSTING-ACCEPTANCE.md.
