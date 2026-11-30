#!/usr/bin/env python3
"""Publish only the numbered assets approved by the read-only build job."""
from dataclasses import asdict
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
from urllib.parse import quote

from release import FORK, GitHub, RELEASE_ASSETS, Release, STATE, decision, fork_release_tag, previous_release, upstream_release

assets = Path(sys.argv[1]).resolve()
if sorted(file.name for file in assets.iterdir()) != sorted(RELEASE_ASSETS):
    sys.exit("The verified artifact has unexpected or missing assets")
subprocess.run(["sha256sum", "--check", "--strict", "SHA256SUMS"], cwd=assets, check=True)
release = Release.from_record({
    "tag": os.environ["UPSTREAM_TAG"], "id": int(os.environ["UPSTREAM_RELEASE_ID"]),
    "commit": os.environ["UPSTREAM_COMMIT"], "tag_object": os.environ["UPSTREAM_TAG_OBJECT"],
    "published_at": os.environ["UPSTREAM_PUBLISHED_AT"], "official_image_bytes": int(os.environ["UPSTREAM_SIZE"]),
})
api = GitHub(os.environ["GH_TOKEN"])
current_upstream = upstream_release(api)
if (current_upstream.identity, current_upstream.tag_object) != (release.identity, release.tag_object):
    sys.exit("A different upstream release is now current. Recheck before publishing.")
refresh = os.environ.get("MODE") == "refresh"
expected_state = "published" if refresh else "new"
if decision(release, previous_release(api)) != expected_state:
    sys.exit("The verified release does not match the requested publication mode")
publication_tag = fork_release_tag(release, os.environ["GITHUB_SHA"]) if refresh else release.tag
metadata = json.loads((assets / "build-info.json").read_text())
if metadata["fork_revision"] != os.environ["GITHUB_SHA"] or metadata["upstream"]["UPSTREAM_COMMIT"] != release.commit:
    sys.exit("Build and publication revisions do not match")
current = api.call(f"/repos/{FORK}/releases/tags/{quote(publication_tag, safe='')}", missing=True)
marker = "<!-- freesm-fork:" + json.dumps(asdict(release), separators=(",", ":")) + " -->"


def gh(*args):
    subprocess.run(["gh", "release", *args, "--repo", FORK], check=True)


size = metadata["appimage_bytes"]
baseline = metadata["upstream_appimage_bytes"]
test_arch = metadata["runtime_tested_arch"]
notes = (
    f"Unofficial Linux x86-64 AppImage for the Ryzen 7 7735HS. Based on [Freesm {release.tag}]"
    f"(https://github.com/FreesmTeam/FreesmLauncher/releases/tag/{release.tag}) at `{release.commit}`.\n\n"
    f"AppImage size is **{size:,} bytes**. The official asset is {baseline:,} bytes. "
    f"Packaged runtime checks ran with the `{test_arch}` build. Check `build-info.json` for flags and results.\n\n"
    "Launcher data defaults to `~/.freesm_launcher/`. Minecraft logs and console output are preserved. "
    "Download launcher updates manually from GitHub Releases. "
    f"Fork revision: `{metadata['fork_revision']}`. "
    "The SHA-256 checksums and corresponding source accompany the AppImage.\n\n"
    + marker + "\n"
)
if current is not None:
    match = STATE.search(current["body"] or "")
    if not current["draft"] or not match or Release.from_record(json.loads(match[1])).identity != release.identity:
        sys.exit("The existing release or draft does not belong to this upstream release")
    if {asset["name"] for asset in current["assets"]} - set(RELEASE_ASSETS):
        sys.exit("The existing draft contains unexpected release assets")
with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8") as file:
    file.write(notes)
    file.flush()
    if current is None:
        gh("create", publication_tag, "--draft", "--target", os.environ["GITHUB_SHA"],
           "--title", f"Freesm {publication_tag} · unofficial Zen 3 fork", "--notes-file", file.name)
    else:
        gh("edit", publication_tag, "--notes-file", file.name)
gh("upload", publication_tag, *(str(assets / name) for name in RELEASE_ASSETS), "--clobber")
gh("edit", publication_tag, "--draft=false", "--latest")
