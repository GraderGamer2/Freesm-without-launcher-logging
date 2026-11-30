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

from release import ASSET, FORK, GitHub, RELEASE_ASSETS, Release, STATE, previous_release, publication_tag, upstream_release

assets = Path(sys.argv[1]).resolve()
if sorted(file.name for file in assets.iterdir()) != sorted(RELEASE_ASSETS):
    sys.exit("The verified artifact has unexpected or missing assets")
checksummed = [line.split("  ", 1)[-1] for line in (assets / "SHA256SUMS").read_text().splitlines()]
if sorted(checksummed) != sorted(set(RELEASE_ASSETS) - {"SHA256SUMS"}):
    sys.exit("The checksum manifest does not cover exactly the verified assets")
subprocess.run(["sha256sum", "--check", "--strict", "SHA256SUMS"], cwd=assets, check=True)
upstream = {key: os.environ[key] for key in ("UPSTREAM_TAG", "UPSTREAM_COMMIT", "UPSTREAM_RELEASE_ID", "UPSTREAM_TAG_OBJECT")}
release = Release.from_record({
    "tag": upstream["UPSTREAM_TAG"], "id": int(upstream["UPSTREAM_RELEASE_ID"]),
    "commit": upstream["UPSTREAM_COMMIT"], "tag_object": upstream["UPSTREAM_TAG_OBJECT"],
    "published_at": os.environ["UPSTREAM_PUBLISHED_AT"], "official_image_bytes": int(os.environ["UPSTREAM_SIZE"]),
})
api = GitHub(os.environ["GH_TOKEN"])
current_upstream = upstream_release(api)
if (current_upstream.identity, current_upstream.tag_object) != (release.identity, release.tag_object):
    sys.exit("A different upstream release is now current. Recheck before publishing.")
revision = os.environ["FORK_REVISION"]
target = os.environ["GITHUB_SHA"]
try:
    tag = publication_tag(release, previous_release(api), os.environ["MODE"], revision)
except ValueError as error:
    sys.exit(str(error))
metadata = json.loads((assets / "build-info.json").read_text())
if metadata["fork_revision"] != revision or metadata["upstream"] != upstream:
    sys.exit("Build and publication revisions do not match")
if metadata["appimage_bytes"] != (assets / ASSET).stat().st_size:
    sys.exit("The AppImage size does not match verified build metadata")
encoded_tag = quote(tag, safe="")
current = api.call(f"/repos/{FORK}/releases/tags/{encoded_tag}", missing=True)
ref = api.call(f"/repos/{FORK}/git/ref/tags/{encoded_tag}", missing=True)
if ref is not None and (ref["object"]["type"], ref["object"]["sha"]) != ("commit", target):
    sys.exit("The existing fork tag does not point to the publication revision")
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
    f"Tested fork revision is `{revision}`. "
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
        gh("create", tag, "--draft", "--target", target,
           "--title", f"Freesm {tag} · unofficial Zen 3 fork", "--notes-file", file.name)
    else:
        gh("edit", tag, "--target", target, "--notes-file", file.name)
gh("upload", tag, *(str(assets / name) for name in RELEASE_ASSETS), "--clobber")
gh("edit", tag, "--draft=false", "--latest")
