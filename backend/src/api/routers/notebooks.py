from __future__ import annotations


from fastapi import APIRouter, Query

from api.deps import (
    _notebook_store,
)
from models import (
    NotebookLibrary,
    NotebookMeta,
    NotebookPage,
    NotebookSnapshot,
    NotebookSnapshotMeta,
    NotebookSnapshotPage,
    SnapshotSummary,
)

router = APIRouter()


@router.get("/api/notebook/library", response_model=NotebookLibrary)
def load_notebook_library() -> NotebookLibrary:
    return _notebook_store.load_library()


@router.post("/api/notebook/notebooks", response_model=NotebookMeta)
def save_notebook(notebook: NotebookMeta) -> NotebookMeta:
    return _notebook_store.save_notebook(notebook)


@router.delete("/api/notebook/notebooks/{notebook_id}")
def delete_notebook(notebook_id: str) -> dict[str, bool]:
    _notebook_store.delete_notebook(notebook_id)
    return {"ok": True}


@router.get("/api/notebook/pages/{page_id}", response_model=NotebookPage | None)
def load_notebook_page(page_id: str) -> NotebookPage | None:
    return _notebook_store.load_page(page_id)


@router.post("/api/notebook/pages", response_model=NotebookPage)
def save_notebook_page(page: NotebookPage) -> NotebookPage:
    return _notebook_store.save_page(page)


@router.delete("/api/notebook/pages/{page_id}")
def delete_notebook_page(page_id: str) -> dict[str, bool]:
    _notebook_store.delete_page(page_id)
    return {"ok": True}


@router.get("/api/notebook/snapshots", response_model=list[SnapshotSummary])
def list_notebook_snapshots() -> list[SnapshotSummary]:
    return _notebook_store.list_snapshots()


@router.post("/api/notebook/snapshots", response_model=NotebookSnapshotMeta)
def save_notebook_snapshot(snapshot: NotebookSnapshot) -> NotebookSnapshotMeta:
    return _notebook_store.save_snapshot(snapshot)


@router.get("/api/notebook/snapshots/{snapshot_id}", response_model=NotebookSnapshot | None)
def load_notebook_snapshot_raw(snapshot_id: str) -> NotebookSnapshot | None:
    return _notebook_store.load_snapshot_raw(snapshot_id)


@router.get("/api/notebook/snapshots/{snapshot_id}/page", response_model=NotebookSnapshotPage | None)
def load_notebook_snapshot_page(
    snapshot_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
) -> NotebookSnapshotPage | None:
    return _notebook_store.load_snapshot_page(snapshot_id, offset=offset, limit=limit)


@router.delete("/api/notebook/snapshots/{snapshot_id}")
def delete_notebook_snapshot(snapshot_id: str) -> dict[str, bool]:
    _notebook_store.delete_snapshot(snapshot_id)
    return {"ok": True}


# --- Tools, Saved Tasks & Task Lists ---


