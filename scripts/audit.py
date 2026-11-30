#!/usr/bin/env python3
"""Compare logging and path-management call sites and check the applied patch."""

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


def inventory(root):
    results = []
    for name, path in tracked(root):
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


def check_applied(root):
    findings = []
    for path, line, rule, _ in inventory(root):
        if rule == "removed-launcher-logger":
            findings.append({"path": path, "line": line, "rule": rule})
    for name in ("launcher/ui/ViewLogWindow.cpp", "launcher/qtlogging.ini"):
        if (root / name).exists():
            findings.append({"path": name, "line": 1, "rule": "removed-launcher-logger"})
    checks = {
        "launcher/CMakeLists.txt": ["QT_NO_DEBUG_OUTPUT QT_NO_INFO_OUTPUT", "ui/pages/instance/OtherLogsPage.cpp"],
        "launcher/minecraft/launch/LauncherPartLaunch.cpp": ["GameRuntimePaths::prepare", "&LoggedProcess::log", "m_process.start("],
        "launcher/minecraft/MinecraftInstance.cpp": ["GameRuntimePaths::setDefaults", "setWorkingDirectory(gameRoot())"],
        "launcher/LauncherPaths.h": [".freesm_launcher"],
        "launcher/updater/prismupdater/PrismUpdater.cpp": ["installVerifiedAppImage("],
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
    current = inventory(args.source)
    findings = []
    for previous in args.compare:
        findings.extend(new_findings(inventory(previous), current))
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
