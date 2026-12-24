from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from models import WorkspaceState


class WorkspaceStore:
    """Thread-safe JSON persistence for workspace tabs, layout, explorer state, and theme."""

    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "workspace.json"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._state = self._load_from_disk()

    def _load_from_disk(self) -> WorkspaceState:
        if not self._path.exists():
            return WorkspaceState()
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return WorkspaceState.model_validate(raw)
        except Exception:
            return WorkspaceState()

    def _save(self) -> None:
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state.model_dump(mode="json"), indent=2), encoding="utf-8")
        tmp.replace(self._path)

    def load(self) -> WorkspaceState:
        with self._lock:
            return self._state.model_copy(deep=True)

    def update(self, patch: dict[str, Any]) -> WorkspaceState:
        with self._lock:
            cur = self._state.model_dump()
            # Accept camelCase or snake_case keys cleanly via WorkspaceState.model_validate
            merged_raw = self._state.model_dump(by_alias=True)
            for k, v in patch.items():
                if v is not None:
                    merged_raw[k] = v
            self._state = WorkspaceState.model_validate(merged_raw)
            self._save()
            return self._state.model_copy(deep=True)
