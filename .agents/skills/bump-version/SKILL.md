---
name: bump-version
description: >-
  Bump the DBNote version across all manifests, installers, and UI fallbacks,
  verify the build, and create the local git tag (v<version>) without committing
  or pushing. Use when the user asks to bump or prepare a version.
---

# Bump Version (Prepare Only)

Follow this procedure to bump **DBNote**'s version across the codebase and verify the build without committing, tagging, or pushing.

## 1. Determine Target Version

1. Inspect the current version and latest git tags:
   ```powershell
   git tag --sort=-v:refname | Select-Object -First 10
   ```
2. If the user did not specify an exact version:
   - Increment the current prerelease suffix (e.g., `0.2.0-beta.3` -> `0.2.0-beta.4`), or ask the user if switching channels (e.g., beta to stable `0.2.0`).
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

Run the frontend production build:
```powershell
pnpm --dir frontend build
```
Ensure `vue-tsc --noEmit && vite build` exits with code `0`.

## 4. Create Local Tag (No Commit / Push)

Create the local tag for the bumped version, and do **not** run `git commit` or `git push`:
```powershell
git tag "v<semver>"
```
Report the updated files, created tag, and `git status` summary so the user can review, commit, and push when ready.
