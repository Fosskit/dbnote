---
name: dbnote-feature
description: >-
  Use this skill when designing or implementing a new feature or database driver
  in dbnote (Python layered backend + Vue 3 TypeScript frontend).
---

# dbnote Feature Implementation Workflow

1. **Plan under `docs/plans/`**: Write a concise plan listing affected backend layers and frontend feature modules.
2. **DTOs first (`dbnote_types`)**: Define Pydantic v2 models with `alias_generator=to_camel` / camelCase JSON serialization.
3. **Domain logic (`dbnote_sql` / `dbnote_drivers` / `dbnote_formats` / `dbnote_core`)**: Implement pure parsing/formatting in lower packages and orchestration/persistence in `dbnote_core`.
4. **API (`dbnote_api`)**: Expose thin FastAPI routes under `/api/...`.
5. **Frontend (`frontend/src/features/<feature>/`)**: Add typed API client calls, Pinia store, and Vue 3 components.
6. **Verify**: Run `python -m compileall backend/src` (and `ruff`/`mypy` if installed) plus `pnpm --dir frontend typecheck`.
