#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-0.2.0-beta.2}"
mkdir -p dist-installers

# PyInstaller produces dist/DBNote.app (when --windowed on macOS) or dist/DBNote
APP_PATH="dist/DBNote.app"
if [ ! -d "$APP_PATH" ]; then
  APP_PATH="dist/DBNote"
fi

DMG_OUT="dist-installers/DBNote-${VERSION}-macos.dmg"
hdiutil create -volname "DBNote ${VERSION}" -srcfolder "$APP_PATH" -ov -format UDZO "$DMG_OUT"
echo "Created $DMG_OUT"
