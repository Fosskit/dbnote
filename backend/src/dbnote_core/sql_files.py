from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

from dbnote_types import AttachedFolder, ContentSearchMatch, SqlFileNode


class SqlFileStore:
    """Manages local .sql script roots (default + user-attached folders)."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        self._default_root = (data_dir / "sql-files").resolve()
        self._default_root.mkdir(parents=True, exist_ok=True)
        self._roots_path = data_dir / "sql_roots.json"

    def _load_attached_roots(self) -> list[AttachedFolder]:
        if not self._roots_path.exists():
            return []
        try:
            raw = json.loads(self._roots_path.read_text(encoding="utf-8"))
            return [AttachedFolder.model_validate(item) for item in raw]
        except Exception:
            return []

    def _save_attached_roots(self, roots: list[AttachedFolder]) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self._roots_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps([r.model_dump(by_alias=True) for r in roots], indent=2),
            encoding="utf-8",
        )
        tmp.replace(self._roots_path)

    def _root_map(self) -> dict[str, Path]:
        mapping: dict[str, Path] = {"default": self._default_root}
        for r in self._load_attached_roots():
            p = Path(r.path).resolve()
            if p.is_dir():
                mapping[r.id] = p
        return mapping

    def _parse_scoped_path(self, scoped_path: str) -> tuple[str, Path, Path]:
        if "::" in scoped_path:
            root_id, rel = scoped_path.split("::", 1)
        else:
            root_id, rel = "default", scoped_path

        roots = self._root_map()
        root_dir = roots.get(root_id)
        if not root_dir:
            raise ValueError(f"Unknown folder root: {root_id}")

        clean = rel.strip().lstrip("/\\")
        target = (root_dir / clean).resolve() if clean else root_dir
        if target != root_dir and root_dir not in target.parents:
            raise ValueError(f"Invalid SQL file path: {scoped_path}")
        return root_id, root_dir, target

    def attach_folder(self, folder_path: str, name: str | None = None) -> AttachedFolder:
        resolved = Path(folder_path).expanduser().resolve()
        if not resolved.is_dir():
            raise ValueError(f"Folder does not exist: {folder_path}")

        roots = self._load_attached_roots()
        existing = next((r for r in roots if Path(r.path).resolve() == resolved), None)
        if existing:
            return existing

        entry = AttachedFolder(
            id=f"root-{uuid.uuid4().hex[:10]}",
            name=(name or resolved.name or str(resolved)).strip(),
            path=str(resolved),
        )
        roots.append(entry)
        self._save_attached_roots(roots)
        return entry

    def detach_folder(self, root_id: str) -> None:
        if root_id == "default":
            raise ValueError("Cannot detach the built-in Scripts folder")
        roots = [r for r in self._load_attached_roots() if r.id != root_id]
        self._save_attached_roots(roots)

    def _walk_dir(self, root_id: str, root_dir: Path, dir_path: Path, depth: int = 0) -> list[SqlFileNode]:
        if depth > 6:
            return []
        nodes: list[SqlFileNode] = []
        try:
            entries = sorted(dir_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError:
            return []
        for entry in entries:
            if entry.name.startswith(".") or entry.name in ("node_modules", "__pycache__", "target", ".venv"):
                continue
            rel = entry.relative_to(root_dir).as_posix()
            scoped = f"{root_id}::{rel}"
            if entry.is_dir():
                nodes.append(
                    SqlFileNode(
                        name=entry.name,
                        path=scoped,
                        is_dir=True,
                        root_id=root_id,
                        children=self._walk_dir(root_id, root_dir, entry, depth + 1),
                    )
                )
            elif entry.suffix.lower() in (".sql", ".txt", ".md"):
                nodes.append(
                    SqlFileNode(
                        name=entry.name,
                        path=scoped,
                        is_dir=False,
                        root_id=root_id,
                    )
                )
        return nodes

    def list_tree(self) -> list[SqlFileNode]:
        result: list[SqlFileNode] = [
            SqlFileNode(
                name="Scripts",
                path="default::",
                is_dir=True,
                is_root=True,
                root_id="default",
                children=self._walk_dir("default", self._default_root, self._default_root),
            )
        ]
        for r in self._load_attached_roots():
            resolved = Path(r.path).resolve()
            if not resolved.is_dir():
                continue
            result.append(
                SqlFileNode(
                    name=r.name,
                    path=f"{r.id}::",
                    is_dir=True,
                    is_root=True,
                    root_id=r.id,
                    children=self._walk_dir(r.id, resolved, resolved),
                )
            )
        return result

    def read_file(self, scoped_path: str) -> str:
        _, _, target = self._parse_scoped_path(scoped_path)
        if not target.is_file():
            raise FileNotFoundError(f"SQL file not found: {scoped_path}")
        return target.read_text(encoding="utf-8")

    def save_file(self, scoped_path: str, content: str) -> str:
        root_id, root_dir, target = self._parse_scoped_path(scoped_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        rel = target.relative_to(root_dir).as_posix()
        return f"{root_id}::{rel}"

    def create_folder(self, scoped_path: str) -> str:
        root_id, root_dir, target = self._parse_scoped_path(scoped_path)
        target.mkdir(parents=True, exist_ok=True)
        rel = target.relative_to(root_dir).as_posix()
        return f"{root_id}::{rel}"

    def delete_path(self, scoped_path: str) -> None:
        _, root_dir, target = self._parse_scoped_path(scoped_path)
        if target == root_dir:
            raise ValueError("Cannot delete root folder; detach it instead")
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()

    def search_content(self, query: str, limit: int = 80) -> list[ContentSearchMatch]:
        needle = query.strip().lower()
        if not needle:
            return []
        matches: list[ContentSearchMatch] = []
        for root_id, root_dir in self._root_map().items():
            try:
                for path in root_dir.rglob("*"):
                    if len(matches) >= limit:
                        return matches
                    if not path.is_file() or path.suffix.lower() not in (".sql", ".txt", ".md"):
                        continue
                    if any(part.startswith(".") or part in ("node_modules", "__pycache__", "target", ".venv") for part in path.parts):
                        continue
                    try:
                        text = path.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
                    rel = path.relative_to(root_dir).as_posix()
                    scoped = f"{root_id}::{rel}"
                    for idx, line_text in enumerate(text.splitlines(), start=1):
                        if needle in line_text.lower():
                            matches.append(
                                ContentSearchMatch(
                                    source="file",
                                    id_or_path=scoped,
                                    title=rel,
                                    line=idx,
                                    snippet=line_text.strip()[:160],
                                )
                            )
                            if len(matches) >= limit:
                                return matches
            except OSError:
                continue
        return matches
