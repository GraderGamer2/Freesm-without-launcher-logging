#!/usr/bin/env python3
"""Check package contents, startup and migration with isolated Freesm data."""
import argparse
import os
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path

RETIRED_DIRECTORIES = ("catpacks", "translations", "updates")


def environment(home):
    env = os.environ.copy()
    for key in ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "APPIMAGE", "APPDIR", "FREESMLAUNCHER_DATA_DIR", "QT_LOGGING_RULES", "LC_ALL"):
        env.pop(key, None)
    env.update({
        "HOME": str(home), "XDG_DATA_HOME": str(home / "xdg-data"), "XDG_CACHE_HOME": str(home / "xdg-cache"),
        "XDG_CONFIG_HOME": str(home / "xdg-config"), "XDG_STATE_HOME": str(home / "xdg-state"),
        "QT_QPA_PLATFORM": "offscreen", "APPIMAGE_EXTRACT_AND_RUN": "1", "LANG": "de_DE.UTF-8", "LANGUAGE": "de",
    })
    return env


def run(command, *, env, cwd, acceptable=(0,), limit=90):
    result = subprocess.run(command, env=env, cwd=cwd, text=True, capture_output=True, timeout=limit)
    if result.returncode not in acceptable:
        raise RuntimeError(f"{command[0]} exited with {result.returncode}\n{result.stdout}\n{result.stderr}")
    return result


def trace(command, file):
    return ["strace", "-f", "-yy", "-s", "1024", "-e", "trace=%file", "-o", str(file), *map(str, command)]


def inspect_trace(file, home, data):
    for line in file.read_text(errors="replace").splitlines():
        if not re.search(r"\b(?:creat|mkdir(?:at)?|rename(?:at2?)?|link(?:at)?|symlink(?:at)?|unlink(?:at)?|open(?:at2?)?)\(", line):
            continue
        if re.search(r"\bopen(?:at2?)?\(", line) and not re.search(r"O_(?:WRONLY|RDWR|CREAT|TRUNC|TMPFILE)", line):
            continue
        cwd = re.search(r"AT_FDCWD<([^>]+)>", line)
        for raw in re.findall(r'"([^"\\]+)"', line):
            path = Path(raw)
            if not path.is_absolute() and cwd:
                path = Path(cwd[1]) / path
            if not path.is_absolute():
                continue
            path = Path(os.path.normpath(path))
            if path.is_relative_to(home) and not path.is_relative_to(data):
                raise AssertionError(f"App wrote outside its data root: {line}")
            if path.is_relative_to(data) and (path.suffix == ".log" or path.is_relative_to(data / "logs")):
                raise AssertionError(f"Launcher touched a diagnostic log: {line}")
            if any(path.is_relative_to(data / name) for name in RETIRED_DIRECTORIES):
                raise AssertionError(f"Launcher wrote retired feature data: {line}")


def startup(app, tmp, protected=False, syscall_trace=True):
    home = tmp / ("legacy-home" if protected else "fresh-home")
    home.mkdir()
    data = home / ".freesm_launcher"
    env = environment(home)
    if protected:
        logs = data / "logs"
        logs.mkdir(parents=True)
        (logs / "FreesmLauncher-0.log").write_text("historical log\n")
        logs.chmod(0o500)
        (data / "freesmlauncher.cfg").write_text(
            "[General]\nLanguage=de\nUseSystemLocale=true\nSnow=true\nTheCat=true\nBackgroundCat=legacy\n"
        )
        # Existing installs can have updater state from an earlier version.
        (data / ".prism_launcher_update.lock").write_text("legacy lock\n")
        for name in RETIRED_DIRECTORIES:
            (data / name).mkdir()
            (data / name / "legacy").write_text(name)
    command = [app, "--alive"]
    trace_file = tmp / (home.name + ".trace")
    if syscall_trace:
        command = trace(command, trace_file)
    output = tmp / (home.name + ".output")
    with output.open("wb") as stream:
        proc = subprocess.Popen(command, cwd=tmp, env=env,
                                stdout=stream, stderr=stream, start_new_session=True)
        try:
            for _ in range(300):
                if (data / "live.check").exists():
                    break
                if proc.poll() is not None:
                    raise RuntimeError(output.read_text(errors="replace"))
                time.sleep(0.1)
            else:
                raise RuntimeError("Launcher never reached its startup marker: " + output.read_text(errors="replace"))
            # Allow the account, instance, theme and wizard startup to continue.
            time.sleep(2)
            if proc.poll() is not None:
                raise RuntimeError(output.read_text(errors="replace"))
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=10)
            if protected:
                logs.chmod(0o700)
    if syscall_trace:
        inspect_trace(trace_file, home, data)
    assert set(home.iterdir()) == {data}, f"Unexpected files in the isolated home: {list(home.iterdir())}"
    if protected:
        assert sorted(file.name for file in logs.iterdir()) == ["FreesmLauncher-0.log"]
        assert (logs / "FreesmLauncher-0.log").read_text() == "historical log\n"
        assert (data / ".prism_launcher_update.lock").read_text() == "legacy lock\n"
        for name in RETIRED_DIRECTORIES:
            assert list((data / name).iterdir()) == [data / name / "legacy"]
            assert (data / name / "legacy").read_text() == name
    else:
        assert not (data / "logs").exists()
        for name in RETIRED_DIRECTORIES:
            assert not (data / name).exists()
    return env


def migration(app, tmp):
    home = tmp / "migration-home"
    home.mkdir()
    data = home / ".freesm_launcher"
    old = tmp / "legacy-freesm"
    custom = old / "instances with spaces"
    game = custom / "example" / ".minecraft"
    (game / "logs").mkdir(parents=True)
    (game / "saves" / "world").mkdir(parents=True)
    (game / "logs" / "latest.log").write_text("game log\n")
    (game / "saves" / "world" / "level.dat").write_bytes(b"world fixture")
    (game / "world-link").symlink_to("saves/world")
    (old / "logs").mkdir()
    (old / "logs" / "FreesmLauncher-0.log").write_text("old launcher log")
    for name in RETIRED_DIRECTORIES:
        (old / name).mkdir()
        (old / name / "legacy").write_text(name)
    (old / "accounts.json").write_text('{"accounts":[]}')
    (old / "freesmlauncher.cfg").write_text(f"[General]\nConfigVersion=1.3\nInstanceDir={custom}\nJavaPath=/external/jdk/bin/java\n")
    (game.parent / "instance.cfg").write_text(f"[General]\nJavaPath={old}/java/path/bin/java\n")
    env = environment(home)
    run([app, "--migrate-from", old], cwd=tmp, env=env)
    new_game = data / game.relative_to(old)
    assert (new_game / "logs/latest.log").read_text() == "game log\n"
    assert (new_game / "saves/world/level.dat").read_bytes() == b"world fixture"
    assert (new_game / "world-link").readlink() == Path("saves/world")
    assert (data / "accounts.json").read_text() == (old / "accounts.json").read_text()
    assert f"InstanceDir={data / custom.relative_to(old)}" in (data / "freesmlauncher.cfg").read_text()
    assert "JavaPath=/external/jdk/bin/java" in (data / "freesmlauncher.cfg").read_text()
    assert f"JavaPath={data}/java/path/bin/java" in (new_game.parent / "instance.cfg").read_text()
    assert old.is_dir() and (old / "logs/FreesmLauncher-0.log").is_file()
    assert not (data / "logs").exists()
    for name in RETIRED_DIRECTORIES:
        assert (old / name / "legacy").read_text() == name
        assert not (data / name).exists()
    run([app, "--migrate-from", old], cwd=tmp, env=env, acceptable=(1,))


def inspect_package(app, tmp, env):
    embedded = run(["readelf", "--string-dump=.upd_info", app], cwd=tmp, env=env)
    assert not re.search(r"^\s*\[\s*[0-9a-f]+\]", embedded.stdout, re.M), "AppImage carries update metadata"
    run([app, "--appimage-extract"], cwd=tmp, env=env)
    extracted = tmp / "squashfs-root"
    for name in ("libqoffscreen.so", "libqxcb.so", "libqopensslbackend.so", "NewLaunch.jar", "JavaCheck.jar"):
        assert list(extracted.rglob(name)), f"Packaged AppImage is missing {name}"
    assert any(list(extracted.rglob(name)) for name in ("libqwayland.so", "libqwayland-generic.so")), "Missing Wayland plugin"
    for path in extracted.rglob("*"):
        assert not re.search(r"_updater|AppImageUpdate|catpacks?", path.name, re.I), f"Retired asset in AppImage: {path}"
        assert path.suffix.lower() not in {".qm", ".po", ".mo", ".zsync", ".gif", ".apng"}, f"Retired asset in AppImage: {path}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("appimage", type=Path)
    parser.add_argument("--snapshot-only", action="store_true", help="Local preflight when ptrace is unavailable")
    args = parser.parse_args()
    app = args.appimage.resolve()
    with tempfile.TemporaryDirectory(prefix="freesm-smoke-") as path:
        tmp = Path(path)
        env = startup(app, tmp, syscall_trace=not args.snapshot_only)
        startup(app, tmp, protected=True, syscall_trace=not args.snapshot_only)
        migration(app, tmp)
        inspect_package(app, tmp, env)
    print("AppImage contents, startup, historical files, data root and migration checks passed.")
    if args.snapshot_only:
        print("Local preflight inspected filesystem snapshots.")


if __name__ == "__main__":
    main()
