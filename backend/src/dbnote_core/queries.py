from __future__ import annotations

import json
import re
from pathlib import Path

from dbnote_types import SavedQuery

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class QueryStore:
    """Persists user-created queries under <data_dir>/queries.json."""

    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "queries.json"

    def list_all(self) -> list[SavedQuery]:
        if not self._path.exists():
            return []
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        return [SavedQuery.model_validate(item) for item in raw]

    def _write_all(self, queries: list[SavedQuery]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps([q.model_dump(by_alias=True) for q in queries], indent=2),
            encoding="utf-8",
        )
        tmp.replace(self._path)

    def save(self, query: SavedQuery) -> SavedQuery:
        if not _SAFE_ID_RE.match(query.id):
            raise ValueError(f"Invalid query id: {query.id}")
        items = [q for q in self.list_all() if q.id != query.id]
        items.insert(0, query)
        self._write_all(items)
        return query

    def delete(self, query_id: str) -> None:
        if not _SAFE_ID_RE.match(query_id):
            raise ValueError(f"Invalid query id: {query_id}")
        items = [q for q in self.list_all() if q.id != query_id]
        self._write_all(items)
