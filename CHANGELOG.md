# Fork changelog

## 2.3.2-fork-510f50889910

The published Linux x86-64 AppImage is 57,708,856 bytes and passed all 23 launcher tests and the packaged runtime checks. [Release and build metadata](https://github.com/GraderGamer2/Freesm-without-launcher-logging/releases/tag/2.3.2-fork-510f50889910)

- Removed catpack settings, menus, animation playback and bundled backgrounds. Removed the snow effect and disabled Qt widget effects and animated progress indicators.
- Fixed the launcher locale to American English and removed language selection and translation downloads.
- Removed the launcher updater, AppImage update metadata and zsync asset. Launcher updates are downloaded manually from GitHub Releases.
- Added source and package checks for the removed features to the existing stable release automation. Minecraft retains both console history controls and its separate game log files.

## Freesm 2.3.2 baseline

Upstream commit `55874239421c2ed13be013008a9e1462824838c4`, release ID `433107173`.

- Removed the launcher's diagnostic file creation, rotation, terminal mirroring, in-memory model and related viewer entries. Removed the updater's log sinks and retained update locks and result state.
- Added the default `~/.freesm_launcher/` data root, explicit migration and per-instance game runtime paths.
- Routed AppImage self-updates to fork releases and required an exact release asset URL, size and SHA-256 before atomic replacement.
- Added scheduled release detection, logging audit, duplicate suppression, packaging and release gates.
- Set the build to GCC `-O3`, `-march=znver3`, `-mtune=znver3` and full LTO. Retained stack protection and fortification.

The official Linux x86-64 AppImage is 113,049,912 bytes. Each verified release reports the fork image's actual size, effective flags and test results in `build-info.json`.

Local Debian 13 preflight passed 24 CTest cases, including the Java process and atomic updater fixture, and nine release and audit tests. The packaged build passed the isolated-home startup, protected historical logs, migration, Qt plugin and live update-check checks. The local runner blocked `ptrace`, so this preflight used filesystem snapshots. The hosted workflow runs the syscall trace. GNOME Wayland and authenticated gameplay remain hardware and account checks.

The local zstd AppImage with Qt 6.8.2 is 112,525,624 bytes. The test xz filesystem was about 11.1 MB smaller than the comparable zstd filesystem. Three local extraction runs had a median of 0.30 s for zstd and 1.07 s for xz. The release recipe keeps the upstream zstd choice. The GitHub build uses Qt 6.10.2, so the first hosted release size may differ.

## Packaging follow-up

The hosted 2.3.2 AppImage is 139,014,456 bytes and passed the release gates. Comparing its contents with the official image identified extra Qt SDK development tooling, SQL drivers, print support and the GTK 3 theme plugin. The launcher uses its widget, portal, image, Wayland and TLS plugins. Future builds omit the reviewed SDK-only additions while retaining the original runtime categories. The source audit flags new dependencies that could require reopening that choice.

The local packaging follow-up passed startup, migration and the network update check at 111,055,160 bytes with Debian Qt 6.8.2. The hosted release records its separate Ubuntu and Qt 6.10.2 measurements in its build metadata.
