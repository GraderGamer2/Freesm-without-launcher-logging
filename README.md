# Freesm Launcher personal fork

Unofficial [Freesm Launcher](https://github.com/FreesmTeam/FreesmLauncher) AppImage for Debian 13 and the Ryzen 7 7735HS. Builds target Linux x86-64 and Zen 3. Download the AppImage manually from [GitHub Releases](https://github.com/GraderGamer2/Freesm-without-launcher-logging/releases/latest).

## Changes applied to every release build

- Remove launcher diagnostic logging, log files, and the launcher log viewer.
- Remove catpacks, including backgrounds, files, folders, menus, and settings.
- Remove the launcher updater, automatic update checks, and AppImage update metadata.
- Use American English only. Remove the language selector and translation downloads.
- Remove the snow effect and disable launcher UI animations, including animated progress indicators.

Minecraft keeps its live console, console history and overflow controls, game logs, and crash reports. Minecraft, mod, modpack, and Java downloads continue through the launcher.

## Data and migration

Run the AppImage normally. The first launch uses `~/.freesm_launcher/` and offers to copy a Freesm install from its original Qt data location when it finds one. Close the original Freesm instance before copying. To copy a portable or custom installation, point to the directory containing `freesmlauncher.cfg`.

```sh
./FreesmLauncher-Linux-x86_64.AppImage --migrate-from /path/to/original/FreesmLauncher
```

Migration requires an absent destination. Freesm copies into a private staging directory and promotes the copy only after a successful copy and configuration update. Existing data, including the original logs, stays at the source. The copy skips launcher diagnostics, catpacks, translation caches, and launcher updater data. Instance logs, worlds, accounts, and relative paths are copied. An absolute setting for a path inside the old root is rewritten to its copied location. External settings and symlink targets keep their configured meaning.

The launcher uses the instance's existing Minecraft working directory. It supplies per-instance Java home and temporary paths, plus child-process XDG and Mesa cache paths, under `.freesm-runtime/` inside the instance. Explicit JVM properties and launcher environment settings take precedence. Portable mode, `--dir`, `FREESMLAUNCHER_DATA_DIR`, custom paths, file-picker exports, and external Java runtimes retain their upstream behavior. The game can still reach files through explicit links and absolute paths. The process settings apply to ordinary game writes and do not impose filesystem isolation.

Qt IPC, the Wayland socket, OS credential services, and AppImage mounts use system locations. Initial migration temporarily stages the copy alongside the target so its directory rename can be atomic.

## Release maintenance

GitHub Actions schedules the checker every 30 minutes, at minutes 7 and 37 UTC. It reads the official latest published release and its signed annotated tag. It ignores builds and prereleases that GitHub has not marked stable, as well as versions older than the initial or most recently published stable release. When releases arrive close together, the official latest release takes priority. A change to an already published tag's identity is a failed check. Edits to release notes leave the release identity intact.

For a new official stable release, the build applies the full [patch series](patches/) and removes the [retired source and asset paths](policy/removed-launcher-paths.txt) before compilation. It audits the resulting source and checks the packaged AppImage before publishing. An incompatible upstream change blocks publication and opens one review issue for the release. Each GitHub release includes the patched source, upstream release identity, checksums, and build verification metadata.

Actions run history tracks dispatches and completed attempts. Verified release assets and blocking issues are durable records. A failed automatic attempt does not compile again at the next check. The checker can also run manually from the default branch. Use **Validate and package Freesm stable** in `retry` mode after repairing an unpublished release. Use `rebuild` mode for a CI artifact that leaves releases intact. The default rebuild targets the official current stable tag.

Use `refresh` to publish a tested fork revision of the current upstream stable version under `<upstream-tag>-fork-<12-character-build-revision>`. The checker uses the upstream identity recorded in the release notes. If the build passed and publishing failed, `reuse_build_run_id` can publish the original verified artifact while it is still available and the build inputs match. The tag points to the publishing commit on `main`. The release notes and `build-info.json` record the exact tested build revision. A change to `policy/manual-release.json` on `main` explicitly requests a single refresh. Manual refresh failures are visible in Actions and future official releases continue through the checker.

GitHub can delay scheduled Actions and disables public-repository schedules after 60 days of inactivity. Enable the checker from its Actions page and run it once to recover. This repository uses standard hosted runners. Build artifacts are kept for seven days. [Scheduling](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) · [Runner billing](https://docs.github.com/en/actions/concepts/billing-and-usage)

## Local build

Install GCC, CMake, Ninja, ccache, Qt 6.8 or newer, the upstream Linux build dependencies, JDK 17, strace and squashfs tooling. The GitHub build pins Qt 6.10.2 and records the compiler, flags and test profile. Run from the fork checkout.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/release.py check-source
bash scripts/prepare.sh 2.3.2 55874239421c2ed13be013008a9e1462824838c4 \
  9a32bcce8ebe3bc9422246994d37cbc8da46441b 55874239421c2ed13be013008a9e1462824838c4 "$PWD/out"
```

For a local AppImage build, set `QT_PLUGIN_PATH` to the installed Qt plugins directory. Set `UPSTREAM_TAG`, `UPSTREAM_COMMIT`, `UPSTREAM_RELEASE_ID`, `UPSTREAM_TAG_OBJECT`, `UPSTREAM_SIZE` and `GITHUB_SHA` from the upstream record and the fork commit. Run `bash scripts/build.sh "$PWD/out"`. CMake can also build the prepared `out/source` directly. Keep the compiler profile from `scripts/build.sh` for release builds.

[Logging review and patch maintenance](policy/launcher-logging.md) · [Roadmap](ROADMAP.md) · [Fork changelog](CHANGELOG.md)

FreesmLauncher, Prism Launcher, PolyMC and MultiMC retain their original copyright and license notices. The initial upstream baseline is Freesm 2.3.2. [Upstream source and releases](https://github.com/FreesmTeam/FreesmLauncher/releases/tag/2.3.2)
