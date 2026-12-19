"""Check mode transitions without using the server, a database, or live app files."""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import app_registry as reg  # noqa: E402
import dev_mode as dev  # noqa: E402


class ModeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        base = Path(scratch.name).resolve()
        self.root = base / "project"
        self.package = self.root / "apps/procurement/senyuan"
        self.models = self.package / "senyuan/doctype"
        self.models.mkdir(parents=True)
        (self.package / "modules.txt").write_text("Senyuan\n")
        (self.models.parent / "__init__.py").touch()
        (self.models / "__init__.py").touch()
        self.site = dev.config_path(self.root)
        self.site.parent.mkdir(parents=True)
        self.site.write_text('{"keep_setting":5}')
        self.apps = {"procurement": "senyuan"}
        self.template = (ROOT / "docker/frappe/compose.yaml.in").read_text()
        self.compose = self.root / "runtime/frappe/compose.yaml"
        self.compose.write_text(self.spec(self.root, self.apps))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def spec(self, root, apps, mode=None):
        raw = reg.live_compose(reg.render(self.template, apps), apps)
        return dev.with_dev_mounts(raw, root, apps, mode)

    def test_multiple_apps_and_worker_isolation(self):
        apps = reg.add_app(self.apps, "sy_trial")
        (self.package / "modules.txt").write_text("Senyuan\nQuality Check\n")
        original = self.spec(self.root, apps)
        active = self.spec(self.root, apps, True)
        reg.validate_services(active, apps, True)
        before, after = (yaml.safe_load(s)["services"] for s in (original, active))
        for service in before:
            if service != "backend":
                self.assertEqual(before[service], after[service])
        rw = [line for line in after["backend"]["volumes"] if line.endswith(":rw")]
        self.assertEqual(len(rw), 3)
        self.assertTrue(all(line.endswith("/doctype:rw") for line in rw))
        self.assertIn("/quality_check/doctype:", rw[1])
        self.assertIn("/sy_trial/sy_trial/sy_trial/doctype:", rw[2])
        # A newly scaffolded app has exactly the mounts predicted by its preview.
        folder = self.root / "apps/sy_trial/sy_trial"
        (folder / "sy_trial/doctype").mkdir(parents=True)
        (folder / "modules.txt").write_text("Sy Trial\n")
        self.assertEqual(active, self.spec(self.root, apps, True))

    def test_reject_escape_duplicate_and_symlink(self):
        for text in ("../../test", "Senyuan\nsenyuan", "quality/x", "..", ""):
            (self.package / "modules.txt").write_text(text)
            with self.assertRaises(ValueError):
                dev.doctype_mounts(self.root, self.apps)
        (self.package / "modules.txt").write_text("Not Allowed")
        (self.package / "not_allowed").symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            dev.doctype_mounts(self.root, self.apps)

    def test_reject_accidental_write_access(self):
        deploy = Mock(root=self.root)
        self.site.write_text('{"developer_mode":1}')
        ((src, dst),) = dev.doctype_mounts(self.root, self.apps)
        actual = {("backend", str(src), dst)}
        dev.validate_runtime(deploy, self.apps, actual)
        with self.assertRaises(ValueError):
            dev.validate_runtime(deploy, self.apps, actual | {("scheduler", str(src), dst)})
        with self.assertRaises(ValueError):
            dev.validate_runtime(deploy, self.apps, set())
        self.site.write_text('{"developer_mode":0}')
        with self.assertRaises(ValueError):
            dev.validate_runtime(deploy, self.apps, actual)

    def test_switch_and_repeat_without_site_side_effects(self):
        dep = Mock(root=self.root, compose=self.compose, apps=self.apps)
        before = self.compose.read_bytes()
        with (
            patch.object(dev, "live_spec", self.spec),
            patch.object(dev, "Permissions"),
            patch.object(dev, "reload_backend") as reload,
        ):
            for mode in (True, True, False, False):
                dev.switch(dep, mode, self.root.parent)
                self.assertEqual(dev.enabled(self.root), mode)
                self.assertEqual(json.loads(self.site.read_bytes())["keep_setting"], 5)
            self.assertEqual(reload.call_count, 2)
            self.assertEqual(self.compose.read_bytes(), before)

    def test_verify_error_restores_settings_and_mounts(self):
        dep = Mock(root=self.root, compose=self.compose, apps=self.apps)
        dep.verify.side_effect = RuntimeError("unexpected mount")
        originals = (self.site.read_bytes(), self.compose.read_bytes())
        with (
            patch.object(dev, "live_spec", self.spec),
            patch.object(dev, "Permissions") as permissions,
            patch.object(dev, "reload_backend") as reload,
        ):
            with self.assertRaisesRegex(RuntimeError, "unexpected mount"):
                dev.switch(dep, True, self.root.parent)
            self.assertEqual(reload.call_count, 2)
            permissions.return_value.undo.assert_called_once()
        self.assertEqual((self.site.read_bytes(), self.compose.read_bytes()), originals)

    @unittest.skipUnless(
        sys.platform == "linux" and shutil.which("setfacl") and os.getuid() != dev.FRAPPE_UID,
        "requires Linux ACL support and a separate site user",
    )
    def test_only_managed_acl_is_reversed(self):
        target = self.models / "__init__.py"
        before = target.stat().st_mode
        permissions = dev.Permissions(self.root, self.apps)
        permissions.apply(True)
        permissions.commit(True)
        self.assertIn(dev.ACCESS, os.listxattr(target))
        revoke = dev.Permissions(self.root, self.apps)
        revoke.apply(False)
        revoke.commit(False)
        self.assertEqual(before, target.stat().st_mode)
        self.assertNotIn(dev.ACCESS, os.listxattr(target))
        self.assertFalse(permissions.file.exists())
