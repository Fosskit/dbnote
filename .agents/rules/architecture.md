---
description: Layered architecture, safety guards, and coding conventions for dbnote (Python + Vue 3 + TypeScript).
---

# dbnote Architecture & Development Rules

## 1. Python Backend Layering (Zero Circular Dependencies)

Follow strict downward dependency order:

```text
dbnote_api (FastAPI routes & WebSocket)
    │
dbnote_core (orchestration, safety guards, connection/group store, notebook store)
    ├── dbnote_drivers (DB adapters, SSH tunnels, keyring/DPAPI secrets)
    │       └── dbnote_types
    ├── dbnote_sql (dialect registry, sqlglot parsing, risk/DML/DDL classification)
    │       └── dbnote_types
    ├── dbnote_formats (streaming CSV / JSON / XLSX exporters)
    │       └── dbnote_types
    └── dbnote_types (Pydantic v2 DTOs only — no driver or I/O imports)
```

- Lower layers (`dbnote_types`, `dbnote_sql`, `dbnote_drivers`, `dbnote_formats`) **must never** import from `dbnote_core` or `dbnote_api`.
- Keep `dbnote_api` handlers thin: validate input, call `dbnote_core`, return DTOs.

## 2. Production Safety & Grouping

- Every connection belongs to an optional hierarchical **Connection Group** (DBeaver-style) and carries an environment tag (`dev` | `staging` | `prod`) + `read_only` flag.
- Destructive SQL (`DROP`, `TRUNCATE`, `DELETE` without `WHERE`, etc.) must be classified by `dbnote_sql` and gated when `read_only` or `prod` protection is active.

## 3. Frontend (Vue 3 + TypeScript)

- Strict TypeScript (`vue-tsc --noEmit`), Composition API (`<script setup lang="ts">`).
- Feature-first layout under `frontend/src/features/<feature>/` (`connections`, `explorer`, `grid`, `query`, `files`, `notebook`).
- Desktop-first Windows UX with clean Web parity (all backend calls go through `frontend/src/lib/api.ts`).

## 4. Naming & Communication

- **Do not** mention third-party database/notebook product names (e.g. DBeaver, DataGrip, Navicat, Jupyter) in UI labels, code comments, documentation, or responses. Describe capabilities directly (e.g. "hierarchical connection groups", "database explorer", "SQL notebook").
