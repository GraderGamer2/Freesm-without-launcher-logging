# Roadmap

## Initial baseline

- Maintain the patches against Freesm 2.3.2 at `55874239421c2ed13be013008a9e1462824838c4`.
- Gate builds on signed tags, known dependency endpoints, patch application, source audit, compilation, tests and AppImage checks. Apply the feature removals and verify the result on every upstream stable release.
- Record the delivered AppImage size and build results in the release metadata.

## Verification limits

- The Java fixture exercises the game process path handling, console and exit status. Real Minecraft login and Cleanroom or Forge sessions require a usable account and game installation.
- Headless Qt starts with the offscreen plugin. The AppImage includes the normal Wayland and TLS plugins. A real GNOME Wayland session on a Radeon 680M is a separate check.
- A compatible hosted CPU can run the Zen 3 build. On an older runner the runtime checks exercise a portable build and the release metadata records that architecture.
- Static checks depend on the set of identified logging and data-path mechanisms. New dependencies, arbitrary mod writes, and prebuilt Qt or OS behavior need runtime coverage or review.

## Later measurements

Capture comparable startup and AppImage results for `-O2`, `-O3`, and size-focused builds on the intended machine before selecting a different optimization level. Consider profile-guided optimization after a representative startup and instance-management profile is available.
