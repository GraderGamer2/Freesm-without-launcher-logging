#!/usr/bin/env python3
"""Fail if CMake did not actually compile and link the optimized launcher."""

import json
from pathlib import Path
import shlex
import subprocess
import sys

build = Path(sys.argv[1])
arch = sys.argv[2]
commands = json.loads((build / "compile_commands.json").read_text())
verified = {}
for name in ("Application.cpp", "GuiUtil.cpp", "MinecraftInstance.cpp"):
    entry = next(entry for entry in commands if Path(entry["file"]).name == name)
    flags = shlex.split(entry["command"])
    required = {"-march=" + arch, "-mtune=znver3", "-O3", "-DQT_NO_DEBUG_OUTPUT", "-DQT_NO_INFO_OUTPUT",
                "-ffunction-sections", "-fdata-sections", "-fstack-protector-strong", "-D_FORTIFY_SOURCE=2"}
    if required - set(flags) or not any(flag == "-flto" or flag.startswith("-flto=") for flag in flags):
        sys.exit(f"Required flags missing in {name}: {sorted(required - set(flags))}")
    if any(flag in flags for flag in ("-Ofast", "-ffast-math", "-march=native", "-flto=thin")):
        sys.exit(f"Unsafe or incorrect flags in {name}")
    verified[name] = [flag for flag in flags if flag in required or flag.startswith("-flto")]
targets = subprocess.check_output(["ninja", "-C", build, "-t", "targets", "all"], text=True)
if "freesmlauncher_updater" in targets.lower():
    sys.exit("The launcher updater is still a build target")
link = subprocess.check_output(["ninja", "-C", build, "-t", "commands", "freesmlauncher"], text=True).splitlines()[-1]
if "-flto" not in link or "-flto=thin" in link or "--gc-sections" not in link:
    sys.exit("Required full LTO or section collection missing in the launcher link command")
print(json.dumps(verified, indent=2))
