#!/usr/bin/env python3
"""Compare logging and data paths, then verify the patched launcher policy."""

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

NATIVE = {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".mm"}
SOURCE = NATIVE | {".java", ".py", ".sh", ".qml", ".cmake", ".nix", ".in"}
TOKEN = re.compile(
    r'/\*[\s\S]*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|'
    r'[A-Za-z_][A-Za-z_0-9]*|(?:\+\+|--|<<|>>|::|==|!=|<=|>=|[-+*/%|&^]=)|[^\s]'
)
DEBUG = {"qDebug", "qCDebug", "qInfo", "qCInfo"}
ERRORS = {"qWarning", "qCWarning", "qCritical", "qCCritical", "qFatal", "qCFatal"}
SINKS = {
    "QMessageLogger", "qInstallMessageHandler", "qSetMessagePattern", "setFilterRules", "syslog", "openlog",
    "fprintf", "fputs", "printf", "puts", "cout", "cerr", "clog", "ofstream", "fopen", "LogManager",
    "LoggerFactory", "logUpdate", "spdlog", "glog", "log4cplus", "crashpad", "sentry", "telemetry", "analytics",
    "setStandardOutputFile", "setStandardErrorFile", "FileHandler", "RotatingFileHandler",
    "LOG_DEBUG", "LOG_INFO", "LOG_WARN", "LOG_ERROR", "g_log", "g_warning", "loguru", "logback",
}
PATHS = {
    "QStandardPaths", "QTemporaryDir", "QTemporaryFile", "QSettings", "QNetworkDiskCache",
    "temp_directory_path", "mkstemp", "mkdtemp", "tempPath", "homePath", "qputenv", "setCurrent",
}
QT_SDK_MODULES = {
    "QtSql", "QtHelp", "QtDesigner", "QtPrintSupport", "Sql", "PrintSupport",
    "QHelpEngine", "QHelpEngineCore", "QPrinter", "QPrintDialog", "QPrintPreviewDialog", "libqgtk3",
}
FORBIDDEN = {"appDebugOutput", "m_updateLogPath", "logUpdate", "clearUpdateLog", "ViewLogWindow", "actionViewLog", "actionViewLogsFolder"}
REMOVED_PATHS = (Path(__file__).resolve().parents[1] / "policy/removed-launcher-paths.txt").read_text().splitlines()
REMOVED_FEATURES = {
    "launcher-updater": re.compile(
        r"AppImageUpdate|Sparkle|\.zsync\b|--updateinformation|Launcher_(?:BUILD|ENABLE)_UPDATER|"
        r"Launcher_BUILD_ARTIFACT|UPDATER_GITHUB_REPO|(?:_updater(?:\.exe)?|updater/|ExternalUpdater|UpdateAvailableDialog)\b|"
        r"actionCheckUpdate|autoUpdateCheckBox|triggerUpdateCheck|updateSettingsBox|\bself.?updat(?:e|er)\b", re.I
    ),
    "launcher-catpacks": re.compile(
        r"catpacks?|CatPainter|BackgroundCat|CatOpacity|CatFit|catPreview|actionCAT\b|\bTheCat\b|backgrounds\.qrc", re.I
    ),
    "launcher-locale": re.compile(
        r"TranslationsModel|Language(?:SelectionWidget|Page|WizardPage)|QTranslator|installTranslator|"
        r"Launcher_TRANSLATION|\bi18n\.prismlauncher\.org\b|UseSystemLocale|QLocale::system\s*\(|"
        r"\bMUI_LANGUAGE\s+\"(?!English\")|\bxml:lang=|(?:Name|Comment|Keywords)\[[a-z_@-]+\]=", re.I
    ),
    "launcher-animation": re.compile(
        r"snowflake|snowCheckBox|currentSnowChanged|setPaintSnow|registerSetting\(\s*\"Snow\"|"
        r"\b(?:QMovie|Q(?:Abstract|Property|Variant|Parallel|Sequential)[A-Za-z]*Animation[A-Za-z]*|"
        r"(?:Number|Color|Property|Sequential|Parallel|Smoothed|Spring)Animation|AnimatedImage)\b|"
        r"setAnimated\(\s*true\s*\)|name=\"animated\"\s*>\s*<bool>true</bool>|"
        r"<animate(?:Motion|Transform)?\b|@keyframes\b", re.I
    ),
}
PURE_ACCESSORS = {
    "arg", "toUtf8", "toLatin1", "toString", "absolutePath", "absoluteFilePath", "canonicalFilePath", "isEmpty",
    "isValid", "size", "count", "length", "constData", "error", "errorString", "value", "fileName", "host", "url",
    "data", "path", "name", "type", "qPrintable", "qUtf8Printable", "number", "get", "getUid", "fromLatin1",
    "fromUtf8", "QString", "QStringLiteral", "tr", "contains", "join", "entryCount", "first", "last", "isEnabled",
}
MUTATION = {"=", "+=", "-=", "*=", "/=", "%=", "|=", "&=", "++", "--"}


def tracked(root):
    raw = subprocess.check_output(["git", "-C", root, "ls-files", "--recurse-submodules", "-z"])
    for raw_name in raw.split(b"\0"):
        if not raw_name:
            continue
        name = raw_name.decode()
        path = root / name
        if path.is_file() and not path.is_symlink():
            yield name, path


def tokens(text):
    line = 1
    preceding = 0
    for match in TOKEN.finditer(text):
        line += text.count("\n", preceding, match.start())
        word = match[0]
        if not word.startswith(("/*", "//")):
            yield word, line
        line += word.count("\n")
        preceding = match.end()


def context(code, start):
    result = []
    depth = 0
    for word, _ in code[start:]:
        if depth == 0 and word in {";", "{", "}"}:
            break
        result.append(word)
        if word in {"(", "["}:
            depth += 1
        if word in {")", "]"}:
            depth -= 1
        if depth < 0 or len(result) >= 160:
            break
    return tuple(result)


def scan_file(name, text):
    code = list(tokens(text))
    native = Path(name).suffix in NATIVE
    for index, (word, line) in enumerate(code):
        rule = None
        if word in DEBUG:
            expr = context(code, index)
            calls = {part for part, following in zip(expr, expr[1:]) if following == "("}
            if (not native or not name.startswith("launcher/") or set(expr) & MUTATION or calls - DEBUG - PURE_ACCESSORS):
                rule = "review-qt-debug-expression"
        elif word in ERRORS | SINKS:
            rule = "diagnostic-call"
        elif word in QT_SDK_MODULES or word.startswith(("QSql", "QDesigner")):
            rule = "qt-runtime-dependency"
        elif word in PATHS or word.startswith(("XDG_CONFIG", "XDG_DATA", "XDG_CACHE", "XDG_STATE")):
            rule = "data-path"
        elif word in {"getenv", "qgetenv", "qEnvironmentVariable", "getProperty"} and any(
            part.strip('"') in {"HOME", "TMPDIR", "APPDATA", "LOCALAPPDATA", "user.home", "java.io.tmpdir"}
            for part in context(code, index)
        ):
            rule = "data-path"
        elif word.startswith('"') and re.search(r'\.(?:log|dmp)(?:[."/]|\\)', word, re.I):
            rule = "diagnostic-path"
        elif word.startswith('"') and re.search(r'(?:\.minecraft|/\.local/share|/\.config|/\.cache|user\.home|java\.io\.tmpdir)', word):
            rule = "data-path"
        if rule:
            yield name, line, rule, context(code, index)
        if word in FORBIDDEN:
            yield name, line, "removed-launcher-logger", (word,)


def retired_path(name):
    return any(name.startswith(path) if path.endswith("/") else name == path for path in REMOVED_PATHS)


def inventory(root, omit_retired=False):
    results = []
    for name, path in tracked(root):
        if omit_retired and retired_path(name):
            continue
        if path.suffix in SOURCE or path.name in {"CMakeLists.txt", ".gitmodules", "vcpkg.json", "vcpkg-configuration.json"}:
            results.extend(scan_file(name, path.read_text(errors="replace")))
        if name.startswith(".github/actions/") or name in {".gitmodules", "vcpkg.json", "vcpkg-configuration.json"}:
            for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
                if re.search(r'log|telemetry|analytics|sentry|cache|dependencies|https?://', line, re.I):
                    results.append((name, number, "dependency-or-packaging", (line.strip(),)))
    return results


def new_findings(before, after):
    previous = Counter((path, rule, expr) for path, _, rule, expr in before)
    for path, line, rule, expr in after:
        key = path, rule, expr
        if previous[key]:
            previous[key] -= 1
        else:
            yield {"path": path, "line": line, "rule": rule}


def scan_launcher_features(name, text):
    for rule, pattern in REMOVED_FEATURES.items():
        if name == "launcher/FreesmDataMigration.cpp" and rule == "launcher-catpacks":
            # Old installs keep their own files. A migration skips the retired directory.
            text_to_check = text.replace('name == "catpacks"', "")
        else:
            text_to_check = text
        for match in pattern.finditer(text_to_check):
            yield {"path": name, "line": text_to_check.count("\n", 0, match.start()) + 1, "rule": rule}


def launcher_feature_findings(root):
    for name, path in tracked(root):
        if retired_path(name):
            yield {"path": name, "line": 1, "rule": "retired-path"}
            continue
        if not (name in {"CMakeLists.txt", "CMakePresets.json"} or
                name.startswith(("launcher/", "buildconfig/", "program_info/", "cmake/", "nix/", ".github/"))):
            continue
        if path.suffix.lower() in {".qm", ".po", ".mo", ".apng", ".gif", ".mng", ".lottie"}:
            yield {"path": name, "line": 1, "rule": "retired-launcher-asset"}
        if path.suffix in SOURCE | {".ui", ".qrc", ".qss", ".svg", ".yml", ".yaml", ".json", ".txt"}:
            yield from scan_launcher_features(name, path.read_text(errors="replace"))


def check_applied(root):
    findings = []
    for path, line, rule, _ in inventory(root):
        if rule == "removed-launcher-logger":
            findings.append({"path": path, "line": line, "rule": rule})
    for name in ("launcher/ui/ViewLogWindow.cpp", "launcher/qtlogging.ini"):
        if (root / name).exists():
            findings.append({"path": name, "line": 1, "rule": "removed-launcher-logger"})
    findings.extend(launcher_feature_findings(root))
    checks = {
        "launcher/CMakeLists.txt": ["QT_NO_DEBUG_OUTPUT QT_NO_INFO_OUTPUT", "ui/pages/instance/OtherLogsPage.cpp"],
        "launcher/minecraft/launch/LauncherPartLaunch.cpp": ["GameRuntimePaths::prepare", "&LoggedProcess::log", "m_process.start("],
        "launcher/minecraft/MinecraftInstance.cpp": ["GameRuntimePaths::setDefaults", "setWorkingDirectory(gameRoot())"],
        "launcher/LauncherPaths.h": [".freesm_launcher"],
        "launcher/Application.cpp": ["QLocale::setDefault(QLocale(QLocale::English, QLocale::UnitedStates));",
                                     "QApplication::setEffectEnabled(Qt::UI_General, false);"],
        "launcher/ui/themes/HintOverrideProxyStyle.cpp": ["SH_Widget_Animation_Duration", "SH_Widget_Animate"],
        "launcher/launch/LaunchTask.cpp": ["->setMaxLines(getConsoleMaxLines(", "->setStopOnOverflow(shouldStopOnConsoleOverflow("],
    }
    for name, markers in checks.items():
        target = root / name
        if not target.is_file() or any(marker not in target.read_text() for marker in markers):
            findings.append({"path": name, "line": 1, "rule": "required-integration"})
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--compare", type=Path, action="append", default=[])
    parser.add_argument("--applied", action="store_true")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    findings = []
    if args.compare:
        current = inventory(args.source, omit_retired=True)
        for previous in args.compare:
            findings.extend(new_findings(inventory(previous, omit_retired=True), current))
    if args.applied:
        findings.extend(check_applied(args.source))
    findings = [dict(items) for items in sorted({tuple(item.items()) for item in findings})]
    args.report.write_text(json.dumps(findings, indent=2) + "\n")
    if findings:
        for item in findings[:100]:
            print(f"{item['path']}:{item['line']}: {item['rule']}")
        sys.exit(f"{len(findings)} potential regressions require review")
    print(f"Audited {sum(1 for _ in tracked(args.source))} tracked files, including pinned submodule content.")


if __name__ == "__main__":
    main()
