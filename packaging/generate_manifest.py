from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: generate_manifest.py <version> <artifacts_dir>", file=sys.stderr)
        sys.exit(1)

    version = sys.argv[1].lstrip("v")
    artifacts_dir = Path(sys.argv[2])
    platforms: dict[str, dict[str, str]] = {}

    for f in artifacts_dir.rglob("*"):
        if not f.is_file():
            continue
        low = f.name.lower()
        if low.endswith(".exe") and "setup" in low:
            platforms["windows"] = {"name": f.name, "sha256": sha256_file(f)}
        elif low.endswith(".dmg"):
            platforms["macos"] = {"name": f.name, "sha256": sha256_file(f)}
        elif low.endswith(".appimage") or low.endswith(".tar.gz"):
            platforms["linux"] = {"name": f.name, "sha256": sha256_file(f)}

    manifest = {"version": version, "platforms": platforms}
    out = artifacts_dir / "latest.json"
    out.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
