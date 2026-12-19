"""Small live-site simulation. No Docker, network, secrets or real site files in these tests."""

import contextlib
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import app_registry as reg  # noqa: E402
import new_app as na  # noqa: E402

BASE = {"procurement": "senyuan"}
TEMPLATE = (ROOT / "docker/frappe/compose.yaml.in").read_text()


def site_spec(_, apps):
    return reg.live_compose(reg.render(TEMPLATE, apps), apps)


class RegistryCases(unittest.TestCase):
    def test_unique_names(self):
        for bad in (
            "../sy",
            "",
            "Sy_Item",
            "1name",
            "my-app",
            "sy__parts",
            "data",
            "sys",
            "frappe",
            "class",
            "procurement",
            "senyuan",
            "token_test",
            "x" * 65,
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                reg.add_app(BASE, bad)
        with self.assertRaises(ValueError):
            reg.unique_pairs([("procurement", "senyuan"), ("purchase", "senyuan")])
        with self.assertRaises(ValueError):
            reg.unique_pairs([("procurement", "senyuan"), ("procurement", "sy_qa")])

    def test_title_is_independent_of_package(self):
        self.assertEqual(na.display_name("sy_qa", "样例模块"), "样例模块")
        self.assertEqual(na.display_name("sy_qa", None), "Sy Qa")
        for bad in ("", "x\nz", "name/alias", " 质量", "12"):
            with self.assertRaises(ValueError):
                na.display_name("sy_qa", bad)

    def test_multiple_apps_and_all_consumers(self):
        apps = reg.add_app(reg.add_app(BASE, "sy_one"), "sy_two")
        portable = reg.render(TEMPLATE, apps)
        reg.validate_services(portable, apps)
        live = reg.live_compose(portable, apps)
        reg.validate_services(live, apps, live=True)
        for service in reg.SERVICES:
            volumes = yaml.safe_load(live)["services"][service]["volumes"]
            self.assertEqual(len([v for v in volumes if "../../apps/" in v]), 9)
        with self.assertRaises(ValueError):
            reg.validate_services(live.replace("sy_two.pth:ro", "sy_two.pth:rw", 1), apps, live=True)
        with self.assertRaises(ValueError):
            reg.render(TEMPLATE.replace(reg.MARK, "", 1), apps)

    def test_ignore_allowlist_is_repeatable(self):
        original = (ROOT / ".gitignore").read_text()
        rules = reg.git_rules(original, reg.add_app(BASE, "sy_example"))
        self.assertEqual(rules.count("!/apps/sy_example/"), 1)
        self.assertEqual(reg.git_rules(rules, BASE), reg.git_rules(original, BASE))
        self.assertIn("**/.env", rules)

    def test_bench_registration_preserves_others(self):
        raw = b"frappe\nsenyuan\nprevious"
        new = na.append_bench(raw, "sy_example")
        self.assertEqual(new, raw + b"\nsy_example\n")
        self.assertEqual(na.append_bench(new, "sy_example"), new)
        with self.assertRaises(ValueError):
            na.append_bench(new + b"sy_example\n", "sy_example")
        with self.assertRaises(ValueError):
            na.append_bench(b"frappe\n", "sy_example")


class DeploymentCases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.tmp = base / "tmp"
        self.tmp.mkdir()
        root = base / "project"
        (root / "apps").mkdir(parents=True)
        (root / "apps/apps.json").write_text(json.dumps(BASE))
        (root / ".gitignore").write_text(reg.git_rules((ROOT / ".gitignore").read_text(), BASE))
        fr = root / "runtime/frappe"
        (fr / "state/sites").mkdir(parents=True)
        (fr / "state/sites/apps.txt").write_bytes(b"frappe\nsenyuan\n")
        spec = site_spec(root, BASE)
        (fr / "compose.yaml").write_text(spec)
        self.d = na.Deployment(
            root,
            ["docker", "compose", "-p", yaml.safe_load(spec)["name"], "-f", str(root / "compose.yaml")],
        )
        self.before = {
            p: p.read_bytes() for p in (self.d.registry, self.d.ignore, self.d.compose, self.d.bench)
        }
        self.dest = root / "apps/sy_example"
        self.d.installed = Mock(return_value=["frappe", "senyuan"])
        self.d.bench_cmd = Mock()
        self.d.backup_site = Mock()
        self.d.converge = Mock()
        self.d.verify = Mock()
        self.enterContext(patch.object(na, "live_spec", site_spec))
        self.enterContext(patch.object(na, "scaffold", self.fake_scaffold))
        self.compose_config = self.enterContext(patch.object(na.subprocess, "run"))
        self.enterContext(contextlib.redirect_stdout(StringIO()))

    def fake_scaffold(self, out, name, *_):
        app = out / name
        app.mkdir(parents=True)
        (app / "sentinel").write_text("sample")
        return app

    def execute(self, preview=False):
        self.d.create("sy_example", None, self.tmp, Mock(), preview=preview)

    def assert_unchanged(self):
        for path, content in self.before.items():
            self.assertEqual(path.read_bytes(), content, path.name)
        self.assertFalse(self.dest.exists())

    def test_preview_does_not_install(self):
        self.execute(True)
        self.compose_config.assert_called_once()
        self.d.bench_cmd.assert_not_called()
        self.d.backup_site.assert_not_called()
        self.d.converge.assert_not_called()
        self.assert_unchanged()

    def test_compose_drift_is_preserved(self):
        self.d.compose.write_text("name: different\n")
        with self.assertRaisesRegex(ValueError, "Compose"):
            self.execute()
        self.assertEqual(self.d.compose.read_text(), "name: different\n")
        self.d.bench_cmd.assert_not_called()
        self.d.backup_site.assert_not_called()
        self.compose_config.assert_not_called()

    def test_backup_no_retention_or_overwrite(self):
        from site_backup import publish

        old = self.tmp / "old.sql.gz"
        old.write_bytes(b"keep")
        src = self.tmp / "staging"
        src.mkdir()
        (src / "fresh.sql.gz").write_bytes(b"new")
        (src / "fresh.json").write_bytes(b"{}")
        publish(src, self.tmp)
        (src / "fresh.sql.gz").unlink()
        (src / "fresh.sql.gz").write_bytes(b"changed")
        with self.assertRaises(FileExistsError):
            publish(src, self.tmp)
        self.assertEqual(old.read_bytes(), b"keep")
        self.assertEqual((self.tmp / "fresh.sql.gz").read_bytes(), b"new")

    def test_backup_failure_leaves_files_alone(self):
        self.d.backup_site.side_effect = RuntimeError("backup failed")
        with self.assertRaisesRegex(RuntimeError, "backup failed"):
            self.execute()
        self.assert_unchanged()
        self.d.converge.assert_not_called()

    def test_rollback_before_database_install(self):
        self.d.verify.side_effect = RuntimeError("mount failure")
        with self.assertRaisesRegex(RuntimeError, "mount failure"):
            self.execute()
        self.assert_unchanged()
        self.assertEqual(self.d.converge.call_count, 2)
        self.d.backup_site.assert_called_once_with()

    def test_keep_code_after_install_started(self):
        self.d.bench_cmd.side_effect = RuntimeError("site error")
        with self.assertRaisesRegex(RuntimeError, "site error"):
            self.execute()
        self.assertTrue((self.dest / "sentinel").is_file())
        self.assertIn("sy_example", reg.read_apps(self.dest.parent))
        self.assertEqual(self.d.bench.read_text().splitlines().count("sy_example"), 1)
        self.assertEqual(self.d.converge.call_count, 1)
        self.assertIn("sy_example", self.d.compose.read_text())
