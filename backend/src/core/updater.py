from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx

from core.jobs import JobManager
from core.version import APP_NAME, APP_VERSION, GITHUB_REPO, get_default_data_dir, is_frozen

UpdateChannel = Literal["beta", "stable"]

_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$")
_ALLOWED_DOWNLOAD_HOSTS = (
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
)


def _validate_download_url(download_url: str) -> None:
    parsed = urlparse(download_url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host:
        raise ValueError("Update download URL must use HTTPS.")
    if not any(host == h or host.endswith(f".{h}") for h in _ALLOWED_DOWNLOAD_HOSTS):
        raise ValueError(f"Untrusted update download host: {host}")


def parse_semver(ver: str) -> tuple[int, int, int, int, tuple[tuple[int, int | str], ...]]:
    """Parse semver so stable (1, ()) > prerelease (0, parsed_parts)."""
    m = _SEMVER_RE.match(ver.strip())
    if not m:
        return (0, 0, 0, 0, ())
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    pre = m.group(4)
    if not pre:
        return (major, minor, patch, 1, ())
    parts: list[tuple[int, int | str]] = []
    for p in pre.split("."):
        if p.isdigit():
            parts.append((0, int(p)))
        else:
            parts.append((1, p))
    return (major, minor, patch, 0, tuple(parts))


def is_newer_version(candidate: str, current: str = APP_VERSION) -> bool:
    return parse_semver(candidate) > parse_semver(current)


def _platform_key() -> str:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _match_platform_asset(assets: list[dict[str, Any]]) -> dict[str, Any] | None:
    plat = _platform_key()
    for asset in assets:
        name = str(asset.get("name") or "").lower()
        if plat == "windows" and name.endswith(".exe") and "setup" in name:
            return asset
        if plat == "macos" and name.endswith(".dmg"):
            return asset
        if plat == "linux" and (name.endswith(".appimage") or name.endswith(".tar.gz")):
            return asset
    return None


def get_system_info() -> dict[str, Any]:
    return {
        "appName": APP_NAME,
        "version": APP_VERSION,
        "platform": _platform_key(),
        "frozen": is_frozen(),
        "dataDir": str(get_default_data_dir()),
        "githubRepo": GITHUB_REPO,
    }


async def check_for_update(channel: UpdateChannel = "beta") -> dict[str, Any]:
    url = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=10"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"{APP_NAME}/{APP_VERSION}"}
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(url, headers=headers)
        if resp.status_code == 404:
            return {
                "currentVersion": APP_VERSION,
                "channel": channel,
                "updateAvailable": False,
                "latestVersion": APP_VERSION,
                "releaseNotes": "No published releases found yet.",
                "downloadUrl": None,
                "assetName": None,
                "sha256": None,
                "htmlUrl": f"https://github.com/{GITHUB_REPO}/releases",
            }
        resp.raise_for_status()
        releases = [r for r in resp.json() if not r.get("draft")]

    if channel == "stable":
        releases = [r for r in releases if not r.get("prerelease")]

    if not releases:
        return {
            "currentVersion": APP_VERSION,
            "channel": channel,
            "updateAvailable": False,
            "latestVersion": APP_VERSION,
            "releaseNotes": f"No {channel} releases published yet.",
            "downloadUrl": None,
            "assetName": None,
            "sha256": None,
            "htmlUrl": f"https://github.com/{GITHUB_REPO}/releases",
        }

    latest = releases[0]
    tag = str(latest.get("tag_name") or "").lstrip("v")
    assets = list(latest.get("assets") or [])
    matched = _match_platform_asset(assets)

    sha256: str | None = None
    manifest_asset = next((a for a in assets if str(a.get("name") or "").lower() == "latest.json"), None)
    if manifest_asset and manifest_asset.get("browser_download_url"):
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                m_resp = await client.get(str(manifest_asset["browser_download_url"]), headers=headers)
                if m_resp.is_success:
                    m_data = m_resp.json()
                    plat_info = (m_data.get("platforms") or {}).get(_platform_key()) or {}
                    sha256 = plat_info.get("sha256")
        except Exception:
            pass

    return {
        "currentVersion": APP_VERSION,
        "channel": channel,
        "updateAvailable": is_newer_version(tag, APP_VERSION),
        "latestVersion": tag or APP_VERSION,
        "releaseNotes": str(latest.get("body") or ""),
        "publishedAt": latest.get("published_at"),
        "downloadUrl": matched.get("browser_download_url") if matched else None,
        "assetName": matched.get("name") if matched else None,
        "sha256": sha256,
        "htmlUrl": latest.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases",
    }


async def download_update_installer(
    download_url: str,
    asset_name: str,
    expected_sha256: str | None,
    job_manager: JobManager,
) -> Path:
    _validate_download_url(download_url)
    safe_name = Path(asset_name).name or f"{APP_NAME}-update"
    dest = Path(tempfile.gettempdir()) / f"{APP_NAME}-updates" / safe_name
    dest.parent.mkdir(parents=True, exist_ok=True)

    job = job_manager.create_job(
        "export",
        f"Download Update: {safe_name}",
        total_rows=100,
        detail="Connecting...",
    )
    hasher = hashlib.sha256()
    try:
        async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
            async with client.stream("GET", download_url) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("content-length") or 0)
                downloaded = 0
                with dest.open("wb") as fh:
                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                        if job_manager.is_cancelled(job.id):
                            raise RuntimeError("Update download cancelled.")
                        fh.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        pct = min(99, int((downloaded / total) * 100)) if total > 0 else 50
                        mb_done = downloaded / (1024 * 1024)
                        mb_tot = total / (1024 * 1024) if total > 0 else 0
                        msg = f"{mb_done:.1f} / {mb_tot:.1f} MB" if total > 0 else f"{mb_done:.1f} MB"
                        job_manager.update_job(job.id, processed_rows=pct, total_rows=100, progress=pct, detail=msg)

        actual_sha = hasher.hexdigest().lower()
        if expected_sha256 and actual_sha != expected_sha256.strip().lower():
            dest.unlink(missing_ok=True)
            raise ValueError(f"SHA-256 mismatch: expected {expected_sha256}, got {actual_sha}")

        job_manager.complete_job(job.id, detail=f"Downloaded {safe_name}", processed_rows=100)
        return dest
    except Exception as exc:
        job_manager.fail_job(job.id, str(exc))
        raise


def apply_downloaded_update(installer_path: Path) -> dict[str, Any]:
    updates_root = (Path(tempfile.gettempdir()) / f"{APP_NAME}-updates").resolve()
    resolved_inst = installer_path.resolve()
    if not resolved_inst.is_relative_to(updates_root):
        raise ValueError("Installer path must be inside the DBNote updates directory.")
    if not resolved_inst.is_file():
        raise FileNotFoundError(f"Installer not found: {resolved_inst}")

    if sys.platform == "win32":
        inst_esc = str(resolved_inst).replace("'", "''")
        log_file = str(Path(tempfile.gettempdir()) / f"{APP_NAME}-update.log").replace("'", "''")
        args_list = [
            "'/SP-'",
            "'/SILENT'",
            "'/NORESTART'",
            "'/FORCECLOSEAPPLICATIONS'",
            f"'/LOG={log_file}'",
        ]
        relaunch_cmd = ""
        if is_frozen():
            exe_dir = str(Path(sys.executable).parent).replace("'", "''")
            app_exe = str(sys.executable).replace("'", "''")
            args_list.append(f"'/DIR={exe_dir}'")
            relaunch_cmd = f"if ($p.ExitCode -eq 0 -and (Test-Path '{app_exe}')) {{ Start-Process -FilePath '{app_exe}' }}"
        ps_script = (
            "Start-Sleep -Milliseconds 1200; "
            f"$p = Start-Process -FilePath '{inst_esc}' -ArgumentList {','.join(args_list)} -Wait -PassThru; "
            f"{relaunch_cmd}"
        )
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )
        subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command", ps_script],
            close_fds=True,
            creationflags=flags,
        )
        threading.Timer(0.2, lambda: os._exit(0)).start()
        return {"ok": True, "action": "launching_installer", "message": "Closing DBNote, installing update, and restarting..."}

    if sys.platform == "darwin":
        subprocess.Popen(["open", str(resolved_inst)], close_fds=True)
        return {"ok": True, "action": "opened_dmg", "message": "Opened DMG. Drag DBNote to Applications."}

    if resolved_inst.name.lower().endswith(".appimage"):
        resolved_inst.chmod(0o755)
    subprocess.Popen(["xdg-open", str(resolved_inst.parent)], close_fds=True)
    return {"ok": True, "action": "opened_folder", "message": f"Update saved at {resolved_inst}"}
