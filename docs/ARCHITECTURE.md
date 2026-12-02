# Architecture and original-work integration

```mermaid
flowchart TD
  A[NYCPS admissions workbook] --> C[DBN catalog consolidation]
  B[Official school point reference] --> C
  T[Original team CSV snapshots] --> U[Historical audit and reviewed education staging]
  C --> G{Catalog coverage gates}
  G -->|pass| D[Collision and person source projections]
  G -->|fail| R[Retain previous release and report diagnostics]
  D --> E[Exact ID joins and spatial aggregation]
  U --> F[Candidate release]
  E --> F
  F --> H{Audit / reconciliation}
  H -->|pass| I[(Atomic SQLite snapshot)]
  H -->|fail| R
  I --> J[FastAPI read-only endpoints]
  J --> K[Search / map / compare / research / team archive]
```

Each source has a distinct population, grain, period and provenance. Traffic rollups process one calendar year at a time, then use geographic bins before exact haversine checks. No person-level rows enter the release. Schools are keyed by DBN. Proximity describes reported events near the selected point, not school participation, commuting routes or a child's probability of injury. Multiple campuses cannot be collapsed to one arbitrary point. The point export is a historical reference; review currency.

```mermaid
erDiagram
  SCHOOLS ||--o{ EDUCATION : has
  SCHOOLS ||--o{ TRAFFIC : proximity_aggregates
  METADATA ||--o{ PROVENANCE : describes
```

SQLite release tables: schools, traffic (city/ZIP/school-radius grains), education, provenance and metadata. The original PostgreSQL/PostGIS design remains a useful future architecture; this release deliberately uses a portable single-process stack. Raw historical snapshots stay in the original team repository; stage with `scripts/prepare_team.py`. The v2.1 user-reported evidence is archived as proof of prior work, not a live seed. A standalone reviewed team publisher preserves traffic aggregates without redownloading them. A failed candidate keeps the former snapshot; data status records refresh failure.

## Product paths

`/` search entry, `/schools` filters and pagination, `/schools/{id}` school profile, `/compare`, `/map`, `/research` interactive indicators/coverage/bounds, `/team` archive, `/methodology` source definitions, `/status` operations, `/about`, `/docs` API. Search/filter APIs respond to the current snapshot immediately, while publisher ingestion is scheduled. Future district polygons, 311 metrics, facility history, current schoolwide and grade-specific education adapters, user research and multi-instance deployment are separate project work.
