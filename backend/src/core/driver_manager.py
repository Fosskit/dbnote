from __future__ import annotations

import asyncio
import hashlib
import importlib
import importlib.metadata
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

import httpx

from models import DriverDescriptor, DriverKind, DriverManifest, DriverStatus

DEFAULT_DRIVERS: list[DriverDescriptor] = [
    DriverDescriptor(
        id="sqlite",
        name="SQLite",
        package_name="aiosqlite",
        module_name="aiosqlite",
        built_in=True,
    ),
    DriverDescriptor(
        id="mariadb",
        name="MariaDB",
        package_name="pymysql>=1.1.1",
        module_name="pymysql",
    ),
    DriverDescriptor(
        id="mysql",
        name="MySQL",
        package_name="pymysql>=1.1.1",
        module_name="pymysql",
    ),
    DriverDescriptor(
        id="clickhouse",
        name="ClickHouse",
        package_name="clickhouse-connect>=0.8.0",
        module_name="clickhouse_connect",
    ),
    DriverDescriptor(
        id="redis",
        name="Redis",
        package_name="redis>=5.2.0",
        module_name="redis",
    ),
    DriverDescriptor(
        id="postgres",
        name="PostgreSQL",
        package_name="psycopg[binary]>=3.2.0",
        module_name="psycopg",
    ),
    DriverDescriptor(
        id="sqlserver",
        name="SQL Server",
        package_name="pyodbc>=5.2.0",
        module_name="pyodbc",
    ),
]


class DriverManager:
    """Manages optional database drivers with configurable dynamic manifest URLs."""

    def __init__(self, data_dir: Path) -> None:
        self._root = data_dir / "drivers"
        self._packages_dir = self._root / "packages"
        self._downloads_dir = self._root / "downloads"
        self._manifest_path = self._root / "manifest.json"
        self._ensure_sys_path()

    def _ensure_sys_path(self) -> None:
        self._packages_dir.mkdir(parents=True, exist_ok=True)
        pkg_str = str(self._packages_dir.resolve())
        if pkg_str not in sys.path:
            sys.path.insert(0, pkg_str)

    def load_manifest(self) -> DriverManifest:
        default_url = os.environ.get("DBNOTE_DRIVER_MANIFEST_URL")
        if self._manifest_path.exists():
            cached = DriverManifest.model_validate_json(self._manifest_path.read_text(encoding="utf-8"))
            by_id = {d.id: d for d in DEFAULT_DRIVERS}
            for item in cached.drivers:
                by_id[item.id] = item
            return DriverManifest(
                manifest_url=cached.manifest_url or default_url,
                drivers=list(by_id.values()),
            )
        return DriverManifest(manifest_url=default_url, drivers=list(DEFAULT_DRIVERS))

    def save_manifest(self, manifest: DriverManifest) -> DriverManifest:
        self._root.mkdir(parents=True, exist_ok=True)
        tmp = self._manifest_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(manifest.model_dump(by_alias=True), indent=2),
            encoding="utf-8",
        )
        tmp.replace(self._manifest_path)
        return manifest

    async def refresh_manifest(self, manifest_url: str) -> DriverManifest:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.get(manifest_url)
            resp.raise_for_status()
            remote = DriverManifest.model_validate(resp.json())
        remote.manifest_url = manifest_url
        by_id = {d.id: d for d in DEFAULT_DRIVERS}
        for item in remote.drivers:
            by_id[item.id] = item
        merged = DriverManifest(manifest_url=manifest_url, drivers=list(by_id.values()))
        return self.save_manifest(merged)

    def list_statuses(self) -> list[DriverStatus]:
        self._ensure_sys_path()
        importlib.invalidate_caches()
        manifest = self.load_manifest()
        statuses: list[DriverStatus] = []
        for desc in manifest.drivers:
            installed = False
            version: str | None = None
            try:
                mod = importlib.import_module(desc.module_name)
                installed = True
                version = getattr(mod, "__version__", None)
            except ImportError:
                installed = False
            statuses.append(
                DriverStatus(
                    id=desc.id,
                    name=desc.name,
                    package_name=desc.package_name,
                    installed=installed,
                    built_in=desc.built_in,
                    version=version,
                    download_url=desc.download_url,
                )
            )
        return statuses

    async def _install_wheel_direct(self, pkg_spec: str, download_url: str | None, sha256: str | None) -> None:
        """Download and extract a wheel (.whl) directly into self._packages_dir (no python/pip needed)."""
        wheel_bytes: bytes | None = None
        if download_url and download_url.lower().endswith(".whl"):
            async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
                resp = await client.get(download_url)
                resp.raise_for_status()
                wheel_bytes = resp.content
        else:
            pkg_name = re.split(r"[<>=\[!~\s]", pkg_spec.strip(), maxsplit=1)[0]
            pypi_url = f"https://pypi.org/pypi/{pkg_name}/json"
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                meta = (await client.get(pypi_url)).json()
                urls = meta.get("urls") or []
                wheel_entry = next(
                    (
                        u
                        for u in urls
                        if u.get("packagetype") == "bdist_wheel"
                        and ("none-any.whl" in str(u.get("filename", "")) or (sys.platform == "win32" and "win_amd64" in str(u.get("filename", ""))))
                    ),
                    None,
                )
                if not wheel_entry:
                    wheel_entry = next((u for u in urls if u.get("packagetype") == "bdist_wheel"), None)
                if not wheel_entry or not wheel_entry.get("url"):
                    raise RuntimeError(f"No compatible wheel found on PyPI for {pkg_name}")
                resp = await client.get(str(wheel_entry["url"]))
                resp.raise_for_status()
                wheel_bytes = resp.content

        if sha256:
            digest = hashlib.sha256(wheel_bytes).hexdigest()
            if digest.lower() != sha256.lower():
                raise ValueError(f"SHA-256 mismatch: expected {sha256}, got {digest}")

        self._downloads_dir.mkdir(parents=True, exist_ok=True)
        tmp_whl = self._downloads_dir / f"pkg_{hashlib.sha256(wheel_bytes).hexdigest()[:8]}.whl"
        tmp_whl.write_bytes(wheel_bytes)
        dest_root = self._packages_dir.resolve()
        with zipfile.ZipFile(tmp_whl, "r") as zf:
            for member in zf.infolist():
                target_path = (dest_root / member.filename).resolve()
                if target_path != dest_root and not target_path.is_relative_to(dest_root):
                    raise ValueError(f"Unsafe wheel entry path: {member.filename}")
            zf.extractall(dest_root)

    async def install_driver(self, driver_id: DriverKind) -> DriverStatus:
        manifest = self.load_manifest()
        desc = next((d for d in manifest.drivers if d.id == driver_id), None)
        if not desc:
            raise ValueError(f"Unknown driver: {driver_id}")

        self._ensure_sys_path()
        target_spec = desc.package_name

        if not getattr(sys, "frozen", False):
            python_exe = sys.executable
        else:
            python_exe = shutil.which("python") or shutil.which("python3") or ""

        if python_exe:
            if desc.download_url:
                self._downloads_dir.mkdir(parents=True, exist_ok=True)
                filename = desc.download_url.split("/")[-1].split("?")[0] or f"{driver_id}.whl"
                dest = self._downloads_dir / filename
                async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
                    resp = await client.get(desc.download_url)
                    resp.raise_for_status()
                    data = resp.content
                if desc.sha256:
                    digest = hashlib.sha256(data).hexdigest()
                    if digest.lower() != desc.sha256.lower():
                        raise ValueError(
                            f"SHA-256 mismatch for {driver_id}: expected {desc.sha256}, got {digest}"
                        )
                dest.write_bytes(data)
                target_spec = str(dest)

            proc = await asyncio.create_subprocess_exec(
                python_exe,
                "-m",
                "pip",
                "install",
                "--target",
                str(self._packages_dir),
                "--upgrade",
                target_spec,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await proc.communicate()
            if proc.returncode != 0:
                if getattr(sys, "frozen", False):
                    await self._install_wheel_direct(desc.package_name, desc.download_url, desc.sha256)
                else:
                    raise RuntimeError(f"Failed to install {driver_id}: {stderr.decode('utf-8', errors='replace')}")
        else:
            await self._install_wheel_direct(desc.package_name, desc.download_url, desc.sha256)

        importlib.invalidate_caches()
        statuses = self.list_statuses()
        return next(s for s in statuses if s.id == driver_id)
