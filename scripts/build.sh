#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
workspace=${1:?prepared workspace}
source_dir="$workspace/source"
release="$workspace/release"
tools="$workspace/tools"
gcc_flags='-mno-sse4a -mno-clzero -mno-mwaitx -mno-wbnoinvd'
export LC_ALL=C.UTF-8
export QT_QPA_PLATFORM=offscreen
export CCACHE_DIR=${CCACHE_DIR:-"$HOME/.cache/freesm-ccache"}
export CCACHE_MAXSIZE=350M
jobs=${BUILD_JOBS:-$(nproc)}
if (( jobs > 6 )); then jobs=6; fi

configure_build() {
    local arch=$1 build=$2 flags
    flags="-march=$arch -mtune=znver3 -ffunction-sections -fdata-sections"
    if [[ $arch == znver3 ]]; then flags="$flags $gcc_flags"; fi
    cmake -S "$source_dir" -B "$build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_JOB_POOLS=link=2 -DCMAKE_JOB_POOL_LINK=link \
        -DCMAKE_C_COMPILER=gcc -DCMAKE_CXX_COMPILER=g++ \
        -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
        "-DCMAKE_C_FLAGS=$flags" "-DCMAKE_CXX_FLAGS=$flags" \
        -DCMAKE_EXE_LINKER_FLAGS=-Wl,--gc-sections -DENABLE_LTO=ON -DBUILD_TESTING=ON \
        -DLauncher_ENABLE_JAVA_DOWNLOADER=ON -DLauncher_BUILD_ARTIFACT=Linux-Qt6 \
        -DLauncher_BUILD_PLATFORM='Unofficial Zen 3 fork'
    python3 "$root/scripts/verify-build.py" "$build" "$arch" > "$build/flags.json"
    cmake --build "$build" --parallel "$jobs"
}

# Check ISA features used by the Zen 3 profile. The four AMD-specific features
# above are explicitly disabled so Ice Lake and newer x86 runners can test it.
runner_arch=znver3
if ! python3 - <<'PY'
from pathlib import Path
flags = next(line.split(":", 1)[1].split() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("flags"))
required = "avx avx2 fma bmi1 bmi2 movbe abm rdseed adx aes pclmulqdq f16c fsgsbase clflushopt clwb pku rdpid sha_ni vaes vpclmulqdq xsavec xsaveopt xsaves"
raise SystemExit(0 if set(required.split()) <= set(flags) else 1)
PY
then
    runner_arch=x86-64
fi

configure_build znver3 "$workspace/build"
mkdir -p "$release"
if [[ $runner_arch == znver3 ]]; then
    test_build="$workspace/build"
    test_image="$release"
else
    test_build="$workspace/portable-build"
    test_image="$workspace/portable-package"
    configure_build x86-64 "$test_build"
fi

ctest --test-dir "$test_build" --output-on-failure --no-tests=error | tee "$workspace/ctest-results.txt"
bash "$root/scripts/package.sh" "$workspace/build" "$source_dir" "$release" "$tools"
if [[ "$test_image" != "$release" ]]; then
    bash "$root/scripts/package.sh" "$test_build" "$source_dir" "$test_image" "$tools"
fi
python3 "$root/scripts/smoke.py" "$test_image/FreesmLauncher-Linux-x86_64.AppImage"
printf '%s\n' "$runner_arch" > "$workspace/runtime-tested-arch"
# Generate corresponding source from the index, including the pinned submodule.
git -C "$source_dir" ls-files --recurse-submodules -z |
    tar -C "$source_dir" --null --verbatim-files-from --files-from=- -czf "$release/freesm-source.tar.gz"
python3 "$root/scripts/build-info.py" "$workspace"
(
    cd "$release"
    sha256sum FreesmLauncher-Linux-x86_64.AppImage FreesmLauncher-Linux-x86_64.AppImage.zsync freesm-source.tar.gz build-info.json > SHA256SUMS
    sha256sum --check --strict SHA256SUMS
)
