# Beta Release, Per-User Installers & In-App Updater

## Versioning & User Data Isolation
- **`core/version.py`**: `APP_NAME = "DBNote"`, `APP_VERSION = "0.2.0-beta.1"`, `GITHUB_REPO = "Fosskit/dbnote"`.
- **Frozen Data Directory**: When `sys.frozen` is true, `get_default_data_dir()` resolves to `%LOCALAPPDATA%\DBNote\data` (Windows), `~/Library/Application Support/DBNote` (macOS), or `$XDG_DATA_HOME/DBNote` / `~/.local/share/DBNote` (Linux), keeping user connections, secrets, notebooks, tasks, and workspace separate from the install directory.

## Packaging & Installers
- **`packaging/dbnote.spec`**: PyInstaller `--onedir` spec bundling `desktop_win.py`, `backend/src`, and `frontend/dist`.
- **`packaging/windows/dbnote.iss`**: Inno Setup script with `PrivilegesRequired=lowest` (installs to `%LOCALAPPDATA%\Programs\DBNote` without admin UAC) and `/SILENT /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS` support.
- **`packaging/macos/build_dmg.sh`** & **`packaging/linux/build_linux.sh`**: macOS `.dmg` and Linux `.tar.gz` packaging scripts.
- **`.github/workflows/release.yml`**: Multi-OS GitHub Actions workflow triggered on `v*` tags that builds Windows/macOS/Linux installers, generates `latest.json` with SHA-256 checksums via `packaging/generate_manifest.py`, and publishes a GitHub Release.

## In-App Updater
- **`core/updater.py`** & **`api/__init__.py`**: `/api/system/version`, `/api/system/check-update` (`beta` / `stable` channels), `/api/system/download-update` (streaming + SHA-256 verification), and `/api/system/apply-update`.
- **`UpdateDialog.vue`**: Accessible from the bottom status bar version badge in `App.vue`.
