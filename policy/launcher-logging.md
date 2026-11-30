# Launcher logging and storage review

| Area | Behavior |
| --- | --- |
| Launcher app logger | Removed Qt message handler, log file rotation, writes, flushing, and the launcher's in-memory log model |
| Updater | Removed file logging and progress traces. Retained required operational lock, success, failure, and backup state plus CLI status and errors |
| Qt debug/info | Compiled out in launcher, file-linker, and updater sources. Qt's runtime rule also quiets normal debug and info from dynamic libraries |
| Qt warnings and failures | Preserve actionable warnings, critical errors, explicit fatal behavior and dialog paths. Review new uses of these outputs |
| Game launch | Preserve `LoggedProcess`, `LaunchTask`, `LogPage`, Java helpers, stdout and stderr, game log parsing and user-requested upload |
| Game log browsing | `OtherLogsPage` retains game logs and crash reports with upstream selection, reading, formatting and upload |
| Qt and packaging helpers | Use Qt's regular sockets and OS integration. Do not run AppImageUpdate during in-app updates. Its bundled binary and zsync metadata remain available to external update tools |
| Credentials and network | Preserve auth, storage permissions, HTTPS and TLS validation. Preserve upstream opt-in Discord presence and game log uploads |
| Runtime storage | Use the launcher's normal relative path resolution from the new root. Preserve custom paths and symlink semantics. Record temporary exceptions in the README |

The 2.3.2 source review covers the launcher, updater, file linker, Java helpers, bundled libraries and the pinned libnbtplusplus submodule. Upstream game console messages use Qt signals and the Java stdout/stderr protocol, independent of the launcher log sinks. Theme registration was moved out of diagnostic expressions before enabling the Qt compile-time guards.

Release gating compares the exact candidate against the reviewed source baseline and the last processed commit. The source lexer checks diagnostic APIs, suppressed Qt expressions with potential side effects, path resolvers, log paths, checked-out dependency content and packaging changes. An upstream change that matches a known suppressed Qt stream with ordinary arguments can proceed. Additional sinks, path changes, or patch mismatches require review. The patched tree is also checked for removed sinks and required game-log integrations. Effective compile and link commands and runtime traces verify the behavior the detector expects.

This audit cannot see every potential log mechanism in source or prebuilt dependencies. Runtime verification covers an isolated home, startup and the update check plus a controlled Java game process and migration fixture. Keep new rules narrowly scoped and include a regression fixture when a real issue is corrected.
