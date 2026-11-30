from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release
from audit import inventory, launcher_feature_findings, new_findings, scan_file, scan_launcher_features


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.baseline = release.Release.from_record(release.BASELINE)
        self.next_release = replace(self.baseline, id=1234567890, tag="2.4.0", commit="1" * 40)
        self.github = Mock()

    def test_stable_order_does_not_downgrade(self):
        self.assertEqual(release.decision(self.baseline, None), "new")
        self.assertEqual(release.decision(self.baseline, self.baseline), "published")
        self.assertEqual(release.decision(self.baseline, self.next_release), "older")
        with self.assertRaises(ValueError):
            release.version("2.4.0-beta")
        with self.assertRaises(ValueError):
            release.decision(replace(self.baseline, commit="2" * 40), self.baseline)

    def test_previous_release_supports_legacy_and_manual_download_assets(self):
        for extra in ([], [release.ASSET + ".zsync"]):
            with self.subTest(extra=extra):
                self.github.call.return_value = {
                    "tag_name": self.baseline.tag,
                    "body": "<!-- freesm-fork:" + json.dumps(asdict(self.baseline)) + " -->",
                    "assets": [{"name": asset} for asset in [*release.RELEASE_ASSETS, *extra]],
                }
                self.assertEqual(release.previous_release(self.github), self.baseline)
        self.github.call.return_value["assets"].pop(0)
        with self.assertRaises(ValueError):
            release.previous_release(self.github)

    def test_previous_release_supports_fork_revision(self):
        tag = release.fork_release_tag(self.baseline, "a" * 40)
        self.assertEqual(tag, self.baseline.tag + "-fork-" + "a" * 12)
        self.github.call.return_value = {
            "tag_name": tag,
            "body": "<!-- freesm-fork:" + json.dumps(asdict(self.baseline)) + " -->",
            "assets": [{"name": asset} for asset in release.RELEASE_ASSETS],
        }
        self.assertEqual(release.previous_release(self.github), self.baseline)
        self.github.call.return_value["tag_name"] = self.baseline.tag + "-unexpected"
        with self.assertRaises(ValueError):
            release.previous_release(self.github)

    @patch.object(release, "output")
    @patch.object(release, "upstream_release")
    @patch.object(release, "previous_release")
    def test_refresh_with_or_without_previous_release(self, previous, upstream, output):
        previous.return_value = upstream.return_value = self.baseline
        args = SimpleNamespace(mode="refresh", tag=self.baseline.tag, release_id="", commit="",
                               reuse_build_run_id="", run_number=5)
        with patch.dict(os.environ, {"GITHUB_SHA": "a" * 40}):
            self.github.call.side_effect = [None, {"verification": {"verified": True}}]
            release.plan(self.github, args)
            self.assertEqual(output.call_args.kwargs["publish"], "true")
            output.reset_mock()
            self.github.call.side_effect = [{"draft": False}]
            release.plan(self.github, args)
            output.assert_not_called()
            previous.return_value = None
            self.github.call.side_effect = [None, {"verification": {"verified": True}}]
            release.plan(self.github, args)
            self.assertEqual(output.call_args.kwargs["publish"], "true")
            previous.return_value = self.next_release
            with self.assertRaisesRegex(ValueError, "state older"):
                release.plan(self.github, args)

    def test_publication_after_previous_release_disappears(self):
        revision = "a" * 40
        expected = release.fork_release_tag(self.baseline, revision)
        self.assertEqual(release.publication_tag(self.baseline, self.baseline, "refresh", revision), expected)
        self.assertEqual(release.publication_tag(self.baseline, None, "refresh", revision), expected)
        with self.assertRaisesRegex(ValueError, "state older"):
            release.publication_tag(self.baseline, self.next_release, "refresh", revision)
        with self.assertRaisesRegex(ValueError, "state published"):
            release.publication_tag(self.baseline, self.baseline, "auto", revision)

    @patch.object(release, "output")
    @patch.object(release, "upstream_release")
    @patch.object(release, "previous_release")
    @patch.object(release, "reusable_build")
    def test_publish_retry_keeps_the_tested_revision(self, build, previous, upstream, output):
        previous.return_value = None
        upstream.return_value = self.baseline
        build.return_value = "b" * 40
        args = SimpleNamespace(mode="refresh", tag=self.baseline.tag, release_id="", commit="",
                               reuse_build_run_id="12345", run_number=5)
        self.github.call.side_effect = [None, {"verification": {"verified": True}}]
        with patch.dict(os.environ, {"GITHUB_SHA": "a" * 40, "GITHUB_REF_NAME": "main"}):
            release.plan(self.github, args)
        build.assert_called_once_with(self.github, "12345", "main")
        result = output.call_args.kwargs
        self.assertEqual((result["build"], result["publish"], result["fork_revision"], result["reuse_build_run_id"]),
                         ("false", "true", "b" * 40, "12345"))

    @patch.object(release.subprocess, "check_output", return_value="")
    @patch.object(release.subprocess, "run")
    def test_reusable_build_requires_successful_matching_build(self, git_check, git_diff):
        build = {"path": f".github/workflows/{release.WORKFLOW}", "status": "completed",
                 "head_repository": {"full_name": release.FORK}, "head_branch": "main", "head_sha": "b" * 40}
        job = {"name": "build", "conclusion": "success"}
        artifact = {"name": "freesm-verified", "expired": False}
        self.github.call.return_value = build
        self.github.pages.side_effect = [[job], [artifact]]
        self.assertEqual(release.reusable_build(self.github, "12345", "main"), "b" * 40)
        git_check.assert_called_once()
        git_diff.return_value = "patches/0001-changed.patch\n"
        self.github.pages.side_effect = [[job], [artifact]]
        with self.assertRaisesRegex(ValueError, "Build inputs changed"):
            release.reusable_build(self.github, "12345", "main")
        self.github.pages.side_effect = [[job], [dict(artifact, expired=True)]]
        with self.assertRaisesRegex(ValueError, "unexpired"):
            release.reusable_build(self.github, "12345", "main")
        self.github.pages.side_effect = [[dict(job, conclusion="failure")]]
        with self.assertRaisesRegex(ValueError, "no successful build"):
            release.reusable_build(self.github, "12345", "main")

    @patch.object(release, "upstream_release")
    @patch.object(release, "previous_release")
    def test_no_change_performs_no_writes(self, previous, upstream):
        previous.return_value = upstream.return_value = self.baseline
        release.check(self.github, "main")
        self.github.call.assert_not_called()
        self.github.pages.assert_not_called()

    @patch.object(release, "upstream_release")
    @patch.object(release, "previous_release")
    def test_dispatch_once(self, previous, upstream):
        previous.return_value = self.baseline
        upstream.return_value = self.next_release
        self.github.pages.return_value = []
        release.check(self.github, "main")
        self.github.call.assert_called_once()
        self.assertEqual(self.github.call.call_args.kwargs["data"]["inputs"]["commit"], self.next_release.commit)

        self.github.reset_mock()
        self.github.pages.return_value = [{
            "display_title": f"Freesm {self.next_release.identity} auto {self.next_release.tag}", "status": "completed"
        }]
        release.check(self.github, "main")
        self.github.call.assert_not_called()

    @patch.object(release, "upstream_release")
    @patch.object(release, "previous_release")
    def test_issue_remembers_blocked_release(self, previous, upstream):
        previous.return_value = self.baseline
        upstream.return_value = self.next_release
        marker = release.BLOCK.format(identity=self.next_release.identity, kind="audit", fingerprint="0123456789ab")
        self.github.pages.side_effect = [[], [{"body": marker}]]
        release.check(self.github, "main")
        self.github.call.assert_not_called()

    def test_report_deduplicates(self):
        args = SimpleNamespace(tag=self.next_release.tag, identity=self.next_release.identity,
                               kind="audit", run_id=123, findings=None)
        self.github.pages.return_value = []
        release.report(self.github, args)
        self.github.call.assert_called_once()
        record = self.github.call.call_args.kwargs["data"]
        self.assertIn(self.next_release.identity, record["body"])
        self.github.reset_mock()
        self.github.pages.return_value = [record]
        release.report(self.github, args)
        self.github.call.assert_not_called()


class PublishTests(unittest.TestCase):
    def test_reused_build_tags_the_publishing_commit(self):
        candidate = release.Release.from_record(release.BASELINE)
        upstream = {"UPSTREAM_TAG": candidate.tag, "UPSTREAM_COMMIT": candidate.commit,
                    "UPSTREAM_RELEASE_ID": str(candidate.id), "UPSTREAM_TAG_OBJECT": candidate.tag_object}
        revision, target = "a" * 40, "b" * 40
        env = {**upstream, "UPSTREAM_PUBLISHED_AT": candidate.published_at,
               "UPSTREAM_SIZE": str(candidate.official_image_bytes), "FORK_REVISION": revision, "GITHUB_SHA": target,
               "MODE": "refresh", "GH_TOKEN": "test"}
        api = Mock()
        api.call.return_value = None
        commands = []
        run = subprocess.run

        def capture_gh(command, **kwargs):
            if command[0] == "gh":
                commands.append(command)
                return subprocess.CompletedProcess(command, 0)
            return run(command, **kwargs)

        with TemporaryDirectory() as scratch:
            assets = Path(scratch)
            (assets / release.ASSET).write_bytes(b"appimage")
            (assets / "freesm-source.tar.gz").write_bytes(b"source")
            (assets / "build-info.json").write_text(json.dumps({
                "fork_revision": revision, "upstream": upstream, "appimage_bytes": 8,
                "upstream_appimage_bytes": candidate.official_image_bytes, "runtime_tested_arch": "x86-64",
            }))
            contents = subprocess.check_output(["sha256sum", *sorted(set(release.RELEASE_ASSETS) - {"SHA256SUMS"})], cwd=assets)
            (assets / "SHA256SUMS").write_bytes(contents)
            with (patch.dict(os.environ, env), patch.object(sys, "argv", ["publish.py", scratch]),
                  patch.object(release, "GitHub", return_value=api), patch.object(release, "upstream_release", return_value=candidate),
                  patch.object(subprocess, "run", side_effect=capture_gh)):
                runpy.run_path(str(release.ROOT / "scripts/publish.py"), run_name="__main__")
        self.assertEqual([entry[2] for entry in commands], ["create", "upload", "edit"])
        create = commands[0]
        self.assertEqual(create[3], release.fork_release_tag(candidate, revision))
        self.assertEqual(create[create.index("--target") + 1], target)


class LoggingAuditTests(unittest.TestCase):
    def test_compile_time_known_output(self):
        name = "launcher/new/feature.cpp"
        source = 'qCDebug(category) << "working" << value.toString();'
        self.assertEqual(list(scan_file(name, source)), [])

    def test_unknown_sink_and_side_effect(self):
        name = "launcher/new/feature.cpp"
        changes = list(scan_file(name, 'qDebug() << initializeLogin();\nstd::ofstream report("trace.log");'))
        result = list(new_findings([], changes))
        self.assertEqual({item["rule"] for item in result},
                         {"review-qt-debug-expression", "diagnostic-call", "diagnostic-path"})

    def test_inventory_ignores_line_moves_and_comments(self):
        source = 'qWarning() << "failure";'
        name = "launcher/network.cpp"
        initial = scan_file(name, source)
        moved = scan_file(name, '\n/* qWarning ignored */\n\n' + source)
        self.assertEqual(list(new_findings(initial, moved)), [])

    def test_new_qt_sdk_runtime_dependency_needs_review(self):
        found = list(scan_file("launcher/new/feature.cpp", '#include <QSqlDatabase>'))
        self.assertTrue(any(item[2] == "qt-runtime-dependency" for item in found))

    def test_new_path_resolvers_need_review(self):
        result = list(scan_file("launcher/cache.cpp", 'return QStandardPaths::writableLocation(QStandardPaths::CacheLocation);'))
        self.assertTrue(result)
        self.assertTrue(all(item[2] == "data-path" for item in result))


class LauncherFeatureAuditTests(unittest.TestCase):
    def test_retirement_audits_known_paths_and_reintroduced_features(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            subprocess.run(["git", "init", "-q", root], check=True)
            for name, text in {
                "launcher/updater/ChangedUpstream.cpp": 'std::ofstream out("updater.log");',
                "launcher/ui/Alternate.cpp": "QPropertyAnimation effect;\nQTranslator translator;",
                "launcher/resources/alternate.qm": "catalog fixture",
            }.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            subprocess.run(["git", "-C", root, "add", "."], check=True)
            self.assertTrue(inventory(root))
            self.assertFalse(inventory(root, omit_retired=True))
            self.assertEqual({finding["rule"] for finding in launcher_feature_findings(root)},
                             {"retired-path", "retired-launcher-asset", "launcher-animation", "launcher-locale"})

    def test_keeps_minecraft_updates_and_log_controls(self):
        findings = scan_launcher_features("launcher/ui/pages/instance/ModPage.cpp",
                                          "ResourceUpdateDialog updates;\ngetConsoleMaxLines(settings);")
        self.assertEqual(list(findings), [])
        findings = scan_launcher_features("launcher/ui/MainWindow.ui", '<action name="actionCheckUpdate"/>')
        self.assertEqual([item["rule"] for item in findings], ["launcher-updater"])


if __name__ == "__main__":
    unittest.main()
