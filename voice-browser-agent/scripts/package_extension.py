"""
Create a clean, installable Chrome MV3 extension ZIP for distribution.

Includes ONLY runtime extension files:
  manifest.json, background/, content/, shared/, sidepanel/, icons/
Excludes test-fixtures/, node_modules/, .venv/, .env, logs, and backend source.
Scans packaged files for accidental credential patterns.
"""
from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT_DIR = ROOT / "extension"
DIST_DIR = ROOT / "dist"
ZIP_PATH = DIST_DIR / "voice-browser-agent-extension.zip"
LANDING_ZIP_PATH = ROOT / "landing" / "downloads" / "voice-browser-agent-extension.zip"

INCLUDE_TOP = ("manifest.json", "background", "content", "shared", "sidepanel", "icons")
SECRET_PATTERNS = [
    re.compile(r"gsk_" + r"[A-Za-z0-9]{20,}"),
    re.compile(r"AIzaSy" + r"[A-Za-z0-9_-]{20,}"),
    re.compile(r"sb_secret_" + r"[A-Za-z0-9_-]{10,}"),
    re.compile("postgresql://" + "[^:]+:[^@]+@"),
]


def package_extension() -> Path:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()

    files_added = 0
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in INCLUDE_TOP:
            target = EXT_DIR / name
            if not target.exists():
                raise FileNotFoundError(f"Required extension path missing: {target}")
            if target.is_file():
                _scan_and_write(zf, target, target.relative_to(EXT_DIR))
                files_added += 1
            else:
                for p in sorted(target.rglob("*")):
                    if p.is_file() and p.name != ".DS_Store":
                        _scan_and_write(zf, p, p.relative_to(EXT_DIR))
                        files_added += 1

    LANDING_ZIP_PATH.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ZIP_PATH, LANDING_ZIP_PATH)
    print(f"Packaged {files_added} files -> {ZIP_PATH} (and {LANDING_ZIP_PATH})")
    return ZIP_PATH


def _scan_and_write(zf: zipfile.ZipFile, src: Path, arcname: Path) -> None:
    if src.suffix.lower() in {".js", ".json", ".html", ".css"}:
        text = src.read_text(encoding="utf-8", errors="ignore")
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                raise RuntimeError(f"Potential secret detected in extension file: {arcname}")
    zf.write(src, arcname=str(arcname).replace("\\", "/"))


if __name__ == "__main__":
    package_extension()
