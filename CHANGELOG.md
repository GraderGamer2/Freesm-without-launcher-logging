# Fork changelog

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
