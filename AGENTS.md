# Freesm fork maintenance

- Apply the numbered patches to the exact signed Freesm stable release chosen by the checker. Keep each patch focused and update the baseline only after reviewing upstream changes and retaining the audit coverage.
- Preserve Freesm's launcher features, loaders, account behavior, downloads, Qt plugins, networking and integrity checks. Preserve Minecraft's full live console, logs, JVM errors, crash reports and user-initiated log upload. Retain upstream licenses and attribution.
- Remove launcher-owned diagnostic sinks at source. Preserve failures, protocol output, operational state and side effects of logging expressions. Do not delete historical launcher logs or game data.
- Use `~/.freesm_launcher/` for default managed data. Preserve portable and explicit external paths. Keep migration explicit, atomic and nondestructive. Follow [the storage and logging review](policy/launcher-logging.md).
- Target Debian 13, GNOME Wayland and Ryzen 7 7735HS with an x86-64 AppImage. Preserve compatibility with upstream Java versions and game loaders. Validate GCC full LTO, Zen 3 tuning, packaging and runtime. Keep compiler hardening and record hardware and test limitations.
- Keep the 30-minute checker lightweight and read-only when current. No ordinary source push triggers compilation. Complete tests and preflight before the first full build. Rebuild once for an explicit request or after repairing a verified blocker. Keep failures deduplicated and retain previous releases.
- Treat unclassified logging, unexpected path management, patch conflicts and required check failures as release blockers. Run the source audit, tests and packaged runtime verification before publication.
