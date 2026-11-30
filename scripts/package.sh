#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
build=${1:?build directory}
source_dir=${2:?source directory}
destination=${3:?output directory}
tools=${4:?download directory}
appdir="$destination/AppDir"
image="$destination/FreesmLauncher-Linux-x86_64.AppImage"
appid=org.freesmlauncher.FreesmLauncher
qt_plugins=${QT_PLUGIN_PATH:?Qt plugins directory required}

mkdir -p "$tools" "$destination"
while read -r digest name url; do
    if [[ ! -f "$tools/$name" ]]; then
        curl --fail --silent --show-error --location --retry 3 --proto '=https' "$url" --output "$tools/$name.download"
        mv "$tools/$name.download" "$tools/$name"
    fi
    printf '%s  %s\n' "$digest" "$tools/$name" | sha256sum --check --strict
    chmod +x "$tools/$name"
done < "$root/policy/appimage-tools.tsv"

cmake --install "$build" --prefix "$appdir" --strip
# Match the runtime coverage of the official AppImage. These Qt SDK tools
# and optional backends are absent from the official 2.3.2 package.
shopt -s nullglob
runtime_plugins=()
for plugin in "$qt_plugins"/*/*.so; do
    case "${plugin#"$qt_plugins"/}" in
        designer/*|help/*|qmllint/*|qmlls/*|qmltooling/*|sqldrivers/*|printsupport/*|platformthemes/libqgtk3.so) continue ;;
    esac
    runtime_plugins+=("$plugin")
done
"$tools/sharun" lib4bin --hard-links --with-hooks --dst-dir "$appdir" "$appdir"/bin/* "${runtime_plugins[@]}"
# The packer retains the Qt installation path below shared/lib. Point Qt
# at the copy explicitly so distro Qt and the standalone Qt SDK both work.
offscreen=$(find "$appdir/shared/lib" -type f -path '*/platforms/libqoffscreen.so' -print -quit)
test -n "$offscreen"
plugins=$(dirname "$(dirname "$offscreen")")
qt_prefix=$(dirname "$plugins")
printf '[Paths]\nPrefix=../%s\nPlugins=%s\nQmlImports=qml\n' "${qt_prefix#"$appdir"/}" "${plugins##*/}" > "$appdir/bin/qt.conf"
cp "$tools/AppImageUpdate.AppImage" "$appdir/bin/"
mkdir -p "$appdir/share/licenses/FreesmLauncher"
cp "$source_dir/LICENSE" "$source_dir/docs/COPYING.md" "$appdir/share/licenses/FreesmLauncher/"
# Keep the upstream AppImage's deployment workarounds for sharun and portals.
printf '%s\n' 'FREESMLAUNCHER_DISABLE_GLVULKAN=1' 'QT_QPA_PLATFORMTHEME=xdgdesktopportal' >> "$appdir/.env"
ln -s "$appid.metainfo.xml" "$appdir/share/metainfo/$appid.appdata.xml"
ln -s "share/applications/$appid.desktop" "$appdir/$appid.desktop"
ln -s "share/icons/hicolor/256x256/apps/$appid.png" "$appdir/$appid.png"
mv "$appdir/sharun" "$appdir/AppRun"

env VERSION="${UPSTREAM_TAG:?official upstream tag}" APPIMAGE_EXTRACT_AND_RUN=1 "$tools/mkappimage" --comp zstd \
    --updateinformation 'gh-releases-zsync|GraderGamer2|Freesm-without-launcher-logging|latest|FreesmLauncher-Linux-x86_64.AppImage.zsync' \
    "$appdir" "$image"
test -s "$image" && test -s "$image.zsync"
