# Launcher logging and storage review

| Area | Behavior |
| --- | --- |
| Launcher app logger | Removed Qt message handler, log file rotation, writes, flushing, and the launcher's in-memory log model |
| Launcher updates | Remove the updater code, controls, executable and AppImage update metadata. Use GitHub Releases for launcher updates |
| Qt debug/info | Compiled out in launcher and file-linker sources. Qt's runtime rule also quiets normal debug and info from dynamic libraries |
| Qt warnings and failures | Preserve actionable warnings, critical errors, explicit fatal behavior and dialog paths. Review new uses of these outputs |
| Game launch | Preserve `LoggedProcess`, `LaunchTask`, `LogPage`, Java helpers, stdout and stderr, game log parsing and user-requested upload |
| Game log browsing | `OtherLogsPage` retains game logs and crash reports with upstream selection, reading, formatting and upload. Both console limits apply to game output |
| Qt and packaging helpers | Use Qt's regular sockets and OS integration. Package and verify the required Qt runtime plugins |
| Credentials and network | Preserve auth, storage permissions, HTTPS and TLS validation. Preserve upstream opt-in Discord presence and game log uploads |
| Runtime storage | Use the launcher's normal relative path resolution from the new root. Preserve custom paths and symlink semantics. Record temporary exceptions in the README |

The source review covers the launcher, file linker, Java helpers, bundled libraries and the pinned libnbtplusplus submodule. Upstream game console messages use Qt signals and the Java stdout/stderr protocol. Theme registration was moved out of diagnostic expressions before enabling the Qt compile-time guards.

Release gating compares the exact candidate against the reviewed source baseline and the last processed commit. The source lexer checks diagnostic APIs, suppressed Qt expressions with potential side effects, path resolvers, log paths, checked-out dependency content and packaging changes. An upstream change that matches a known suppressed Qt stream with ordinary arguments can proceed. Additional sinks, path changes, or patch mismatches require review. The patched tree is also checked for removed sinks and required game-log integrations. Effective compile and link commands and runtime traces verify the behavior the detector expects.

The post-patch audit also checks that catpacks, translation catalogs, launcher updater hooks and UI animations stay removed. Runtime verification covers isolated homes with fresh and legacy settings, a controlled Java game process, static progress widgets, and a migration fixture. Keep new rules narrowly scoped and include a regression fixture when a real issue is corrected.
