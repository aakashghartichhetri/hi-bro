# V8.1 — Browser acceptance maintenance

V8 operator log (macOS, Python 3.13.18): 359 regression tests, HTTP and government issue acceptance, ranking/education/decision acceptance in demo mode passed. Native browser acceptance reached its final reduced-motion check and failed because it required `#city-panel`, a decorative element deliberately retired in V8.

Correction: `scripts/browser_contract.py` defines a shared check for the actual Focus homepage, both workspace links, search control, active reduced-motion media setting, disabled page-entry animation, and evidence-dialog keyboard/focus behavior. Both native and offline browser suites call it. Native responsive checks now include 320, 390, 768, 1024 and 1440 px. No browser errors or assertions are suppressed. All 40 files under `ifms/` are byte-for-byte identical to the original V8 archive. No runtime behavior, scientific calculation, source data, database schema or dependency changes.

## Executed checks on the extracted, corrected source

- Python regression: 359 passed in 25.56 seconds.
- HTTP acceptance: passed (including government issues, ranking, education and decision checks, 100 concurrent demo searches).
- Offline Chromium: passed, including the shared native/offline reduced-motion contract, 51 internal rendered links, five widths and missing-evidence cases.
- JavaScript syntax and Python compilation: passed.
- Native Chromium: attempted; blocked at initial localhost navigation by `ERR_BLOCKED_BY_ADMINISTRATOR`. The revised full native sequence needs to be run on the operator's Mac. No claim of a native pass here.

No live dataset was fetched or modified. Existing V8 runtime and data can be reused. Production publisher, actual data coverage and deployment-host acceptance remain separate requirements.
