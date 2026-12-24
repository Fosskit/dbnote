from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "DBNote"
APP_VERSION = "0.2.0-beta.1"
GITHUB_REPO = "Fosskit/dbnote"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_bundle_dir() -> Path:
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[3]


def get_default_data_dir() -> Path:
    env_dir = os.environ.get("DBNOTE_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    if not is_frozen():
        return Path(".dbnote-data")

    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / APP_NAME / "data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".local" / "share")
    return base / APP_NAME
