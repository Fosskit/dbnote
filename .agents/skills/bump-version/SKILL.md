---
name: bump-version
description: >-
  Bump the DBNote version across all manifests, installers, and UI fallbacks,
  verify the build, commit, tag (v<version>), and push to origin to trigger a
  GitHub release. Use when the user asks to bump the version, cut a release,
  or tag and push a new version.
---

# Bump Version & Release Tag

Follow this procedure to bump **DBNote**'s version cleanly, verify the build, and push a release tag.

## 1. Determine Target Version

1. Inspect the current version and latest git tags:
   ```powershell
   git tag --sort=-v:refname | Select-Object -First 10
   ```
2. If the user did not specify an exact version:
   - Increment the current prerelease suffix (e.g., `0.2.0-beta.2` -> `0.2.0-beta.3`), or ask the user if switching channels (e.g., beta to stable `0.2.0`).
3. Compute the PEP 440 equivalent for `pyproject.toml`:
   - `0.2.0-beta.N` -> `0.2.0bN`
   - `0.2.0-alpha.N` -> `0.2.0aN`
   - `0.2.0-rc.N` -> `0.2.0rcN`
   - `0.2.0` -> `0.2.0`

## 2. Update All Version Locations

Update the version string in all of the following files (and search for any additional occurrences with `Select-String`):

- `pyproject.toml` (`version = "<pep440>"`)
- `frontend/package.json` (`"version": "<semver>"`)
- `backend/src/core/version.py` (`APP_VERSION = "<semver>"`)
- `packaging/windows/dbnote.iss` (`#define MyAppVersion "<semver>"`)
- `packaging/macos/build_dmg.sh` (`VERSION="${1:-<semver>}"`)
- `packaging/linux/build_linux.sh` (`VERSION="${1:-<semver>}"`)
- `frontend/src/App.vue` (fallback `systemInfo?.version || "<semver>"` in titlebar and Update status bar)

## 3. Verify Build

Run the frontend production build before committing:
```powershell
pnpm --dir frontend build
```
Ensure `vue-tsc --noEmit && vite build` exits with code `0`.

## 4. Commit, Tag & Push

Stage all changes, commit, create the `v<semver>` tag, and push both the branch and tag to `origin` (which triggers `.github/workflows/release.yml`):
```powershell
git add -A
git commit -m "chore: bump version to <semver>"
git tag "v<semver>"
git push origin main "v<semver>"
```
