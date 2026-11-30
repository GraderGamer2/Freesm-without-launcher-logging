from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release
from audit import new_findings, scan_file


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


if __name__ == "__main__":
    unittest.main()
