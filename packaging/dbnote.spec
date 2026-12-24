# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
BACKEND_SRC = ROOT / "backend" / "src"
FRONTEND_DIST = ROOT / "frontend" / "dist"

datas = [
    (str(FRONTEND_DIST), "frontend/dist"),
    (str(ROOT / "packaging" / "assets"), "assets"),
]
binaries = []
hiddenimports = [
    "api",
    "core",
    "drivers",
    "formats",
    "sql",
    "models",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "pymysql",
    "clickhouse_connect",
    "redis",
    "sshtunnel",
    "paramiko",
    "cryptography",
    "keyring",
    "sqlglot",
    "aiosqlite",
    "httpx",
    "openpyxl",
    "et_xmlfile",
]

for local_pkg in ("api", "core", "drivers", "formats", "sql", "models"):
    hiddenimports += collect_submodules(local_pkg)

for pkg in ("webview", "sqlglot", "uvicorn", "fastapi", "pydantic", "pymysql", "clickhouse_connect", "redis", "openpyxl"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

a = Analysis(
    [str(ROOT / "desktop_win.py")],
    pathex=[str(ROOT), str(BACKEND_SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DBNote",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "packaging" / "assets" / "dbnote.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="DBNote",
)
