#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import sys

workspace = Path(sys.argv[1])
release = workspace / "release"
appimage = release / "FreesmLauncher-Linux-x86_64.AppImage"
appdir = release / "AppDir"
tests = (workspace / "ctest-results.txt").read_text().splitlines()
info = {
    "upstream": {key: os.environ[key] for key in ("UPSTREAM_TAG", "UPSTREAM_COMMIT", "UPSTREAM_RELEASE_ID", "UPSTREAM_TAG_OBJECT")},
    "fork_revision": os.environ["GITHUB_SHA"],
    "compiler": subprocess.check_output(["g++", "--version"], text=True).splitlines()[0],
    "compiler_flags": json.loads((workspace / "build/flags.json").read_text()),
    "jvm_build_tool": subprocess.check_output(["javac", "-version"], text=True, stderr=subprocess.STDOUT).strip(),
    "qt": os.environ.get("QT_VERSION", "6.10.2"),
    "ctest": [line for line in tests if "tests passed" in line],
    "runtime_tested_arch": (workspace / "runtime-tested-arch").read_text().strip(),
    "runtime": ["startup with fresh and legacy settings", "persistent path trace", "migration", "updater-free AppImage contents"],
    "appimage_bytes": appimage.stat().st_size,
    "upstream_appimage_bytes": int(os.environ["UPSTREAM_SIZE"]),
    "largest_unpacked_files": sorted(
        ({"path": str(file.relative_to(appdir)), "bytes": file.stat().st_size}
         for file in appdir.rglob("*") if file.is_file() and not file.is_symlink()),
        key=lambda item: item["bytes"], reverse=True,
    )[:16],
}
(release / "build-info.json").write_text(json.dumps(info, indent=2) + "\n")
print(json.dumps(info, indent=2))
