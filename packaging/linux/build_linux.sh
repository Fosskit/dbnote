#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-0.2.0-beta.3}"
mkdir -p dist-installers

if [ -f packaging/assets/dbnote.png ] && [ -d dist/DBNote ]; then
  cp packaging/assets/dbnote.png dist/DBNote/dbnote.png
fi

OUT_TAR="dist-installers/DBNote-${VERSION}-linux-x86_64.tar.gz"
tar -C dist -czf "$OUT_TAR" DBNote
echo "Created $OUT_TAR"
