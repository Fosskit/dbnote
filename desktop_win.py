from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

# Ensure local backend/src is importable when running directly from source.
_ROOT = Path(__file__).resolve().parent
_BACKEND_SRC = _ROOT / "backend" / "src"
if _BACKEND_SRC.is_dir() and str(_BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(_BACKEND_SRC))

import uvicorn
import webview

from core.version import APP_NAME, APP_VERSION, get_bundle_dir, get_default_data_dir
from api import DATA_DIR, app, mount_frontend_dist
from win32_frame import apply_borderless_aero_snap, set_app_user_model_id, set_window_icon, start_native_drag


def _resolve_icon_path() -> Path | None:
    for candidate in (
        get_bundle_dir() / "assets" / "dbnote.ico",
        _ROOT / "packaging" / "assets" / "dbnote.ico",
    ):
        if candidate.is_file():
            return candidate
    return None


class WindowApi:
    """JS-to-Python bridge for custom frameless window controls."""

    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._maximized = False

    def bind(self, window: webview.Window) -> None:
        self._window = window

    def minimize(self) -> None:
        if self._window:
            self._window.minimize()

    def toggle_maximize(self) -> bool:
        if not self._window:
            return False
        if self._maximized:
            self._window.restore()
            self._maximized = False
        else:
            self._window.maximize()
            self._maximized = True
        return self._maximized

    def close(self) -> None:
        if self._window:
            self._window.destroy()

    def start_drag(self) -> None:
        if self._window:
            start_native_drag(self._window)

    def pick_folder(self) -> str | None:
        if not self._window:
            return None
        dialog_type = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        result = self._window.create_file_dialog(dialog_type)
        if result and len(result) > 0:
            return str(result[0])
        return None

    def pick_file(self, file_types: list[str] | None = None) -> str | None:
        if not self._window:
            return None
        dialog_type = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        kwargs = {"file_types": tuple(file_types)} if file_types else {}
        result = self._window.create_file_dialog(dialog_type, **kwargs)
        if result and len(result) > 0:
            return str(result[0])
        return None


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch DBNotebook Windows desktop shell")
    parser.add_argument(
        "--dev",
        action="store_true",
        help="Connect WebView2 to Vite HMR dev server (http://localhost:5173) and auto-reload Python backend",
    )
    parser.add_argument("--dev-url", default=os.environ.get("DBNOTE_DEV_URL", "http://localhost:5173"))
    args = parser.parse_args()

    set_app_user_model_id("Fosskit.DBNote")
    icon_path = _resolve_icon_path()
    window_api = WindowApi()

    if args.dev:
        env = os.environ.copy()
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{_BACKEND_SRC}{os.pathsep}{existing_pp}" if existing_pp else str(_BACKEND_SRC)
        backend_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "api:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8787",
                "--reload",
                "--reload-dir",
                str(_BACKEND_SRC),
            ],
            cwd=str(_ROOT),
            env=env,
        )
        try:
            win = webview.create_window(
                f"{APP_NAME} v{APP_VERSION} (Dev)",
                args.dev_url,
                width=1280,
                height=820,
                min_size=(840, 560),
                js_api=window_api,
            )
            window_api.bind(win)
            def _on_dev_shown() -> None:
                apply_borderless_aero_snap(win)
                set_window_icon(win, icon_path)

            win.events.shown += _on_dev_shown
            webview.start(debug=True, icon=str(icon_path) if icon_path else None)
        finally:
            backend_proc.terminate()
            backend_proc.wait(timeout=5)
        return

    dist_dir = get_bundle_dir() / "frontend" / "dist"
    mount_frontend_dist(dist_dir)

    port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.monotonic() + 5.0
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)

    win = webview.create_window(
        f"{APP_NAME} v{APP_VERSION}",
        f"http://127.0.0.1:{port}",
        width=1280,
        height=820,
        min_size=(840, 560),
        js_api=window_api,
    )
    window_api.bind(win)
    def _on_shown() -> None:
        apply_borderless_aero_snap(win)
        set_window_icon(win, icon_path)

    win.events.shown += _on_shown
    webview_storage = DATA_DIR / "webview"
    webview_storage.mkdir(parents=True, exist_ok=True)
    # debug=False disables WebView2's AreBrowserAcceleratorKeysEnabled,
    # AreDefaultContextMenusEnabled, AreDevToolsEnabled, and IsStatusBarEnabled
    # in edgechromium.py while keeping them enabled in --dev (debug=True).
    webview.start(
        debug=False,
        private_mode=False,
        storage_path=str(webview_storage),
        icon=str(icon_path) if icon_path else None,
    )
    server.should_exit = True


if __name__ == "__main__":
    main()
