from __future__ import annotations

import datetime as dt
import json
import threading
import uuid
from pathlib import Path

from models import (
    SavedTask,
    SavedTaskCreate,
    SavedTaskUpdate,
    TaskList,
    TaskListCreate,
    TaskListUpdate,
)


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


class TaskStore:
    """Thread-safe JSON persistence for saved automation tasks and ordered task lists."""

    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "tasks.json"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._tasks: dict[str, SavedTask] = {}
        self._task_lists: dict[str, TaskList] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except Exception:
            return
        for item in raw.get("tasks", []):
            try:
                task = SavedTask.model_validate(item)
                self._tasks[task.id] = task
            except Exception:
                continue
        for item in raw.get("task_lists", []):
            try:
                tl = TaskList.model_validate(item)
                self._task_lists[tl.id] = tl
            except Exception:
                continue

    def _save(self) -> None:
        payload = {
            "tasks": [t.model_dump(mode="json") for t in self._tasks.values()],
            "task_lists": [tl.model_dump(mode="json") for tl in self._task_lists.values()],
        }
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self._path)

    # --- Saved Tasks ---

    def list_tasks(self) -> list[SavedTask]:
        with self._lock:
            return sorted(self._tasks.values(), key=lambda t: t.updated_at, reverse=True)

    def get_task(self, task_id: str) -> SavedTask | None:
        with self._lock:
            return self._tasks.get(task_id)

    def create_task(self, req: SavedTaskCreate) -> SavedTask:
        now = _now_iso()
        task = SavedTask(
            id=f"task-{uuid.uuid4().hex[:10]}",
            name=req.name.strip() or "Untitled Task",
            kind=req.kind,
            description=req.description,
            config=req.config,
            execution_mode=req.execution_mode,
            auto_execute=req.auto_execute,
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._tasks[task.id] = task
            self._save()
        return task

    def update_task(self, task_id: str, req: SavedTaskUpdate) -> SavedTask | None:
        with self._lock:
            cur = self._tasks.get(task_id)
            if not cur:
                return None
            updates = req.model_dump(exclude_none=True)
            updates["updated_at"] = _now_iso()
            updated = SavedTask.model_validate({**cur.model_dump(), **updates})
            self._tasks[task_id] = updated
            self._save()
            return updated

    def delete_task(self, task_id: str) -> bool:
        with self._lock:
            if task_id not in self._tasks:
                return False
            self._tasks.pop(task_id, None)
            # Remove deleted task from any task lists
            for lid, tl in list(self._task_lists.items()):
                filtered = [s for s in tl.steps if s.task_id != task_id]
                if len(filtered) != len(tl.steps):
                    self._task_lists[lid] = tl.model_copy(update={"steps": filtered, "updated_at": _now_iso()})
            self._save()
            return True

    def record_task_run(self, task_id: str, status: str, message: str) -> None:
        with self._lock:
            cur = self._tasks.get(task_id)
            if not cur:
                return
            self._tasks[task_id] = cur.model_copy(
                update={
                    "last_run_at": _now_iso(),
                    "last_status": status,
                    "last_message": message[:500],
                }
            )
            self._save()

    # --- Task Lists ---

    def list_task_lists(self) -> list[TaskList]:
        with self._lock:
            return sorted(self._task_lists.values(), key=lambda tl: tl.updated_at, reverse=True)

    def get_task_list(self, list_id: str) -> TaskList | None:
        with self._lock:
            return self._task_lists.get(list_id)

    def create_task_list(self, req: TaskListCreate) -> TaskList:
        now = _now_iso()
        tl = TaskList(
            id=f"tlist-{uuid.uuid4().hex[:10]}",
            name=req.name.strip() or "Untitled Task List",
            description=req.description,
            stop_on_error=req.stop_on_error,
            execution_mode=req.execution_mode,
            auto_execute=req.auto_execute,
            steps=sorted(req.steps, key=lambda s: s.order),
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._task_lists[tl.id] = tl
            self._save()
        return tl

    def update_task_list(self, list_id: str, req: TaskListUpdate) -> TaskList | None:
        with self._lock:
            cur = self._task_lists.get(list_id)
            if not cur:
                return None
            updates = req.model_dump(exclude_none=True)
            if "steps" in updates and req.steps is not None:
                updates["steps"] = [s.model_dump() for s in sorted(req.steps, key=lambda s: s.order)]
            updates["updated_at"] = _now_iso()
            updated = TaskList.model_validate({**cur.model_dump(), **updates})
            self._task_lists[list_id] = updated
            self._save()
            return updated

    def delete_task_list(self, list_id: str) -> bool:
        with self._lock:
            if list_id not in self._task_lists:
                return False
            self._task_lists.pop(list_id, None)
            self._save()
            return True

    def record_task_list_run(self, list_id: str, status: str, message: str) -> None:
        with self._lock:
            cur = self._task_lists.get(list_id)
            if not cur:
                return
            self._task_lists[list_id] = cur.model_copy(
                update={
                    "last_run_at": _now_iso(),
                    "last_status": status,
                    "last_message": message[:500],
                }
            )
            self._save()
