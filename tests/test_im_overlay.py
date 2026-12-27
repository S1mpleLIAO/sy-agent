"""Check the IM integration at build time without running services or accessing a site."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from im_overlay import IM, app_digest, assemble, source_digest


class OverlayTests(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.tmp = Path(box.name)
        self.src, self.ext = self.tmp / "original", self.tmp / "extension"
        (self.src / "dingtalk").mkdir(parents=True)
        (self.src / "adapter.go").write_text("package im\n")
        for group in ("common", "attendance", "dingtalk", "tests", "patches"):
            (self.ext / group).mkdir(parents=True)
            if group != "patches":
                (self.ext / group / f"{group}.go").write_text("package im\n")
        self.patch = self.ext / "patches" / "hook.patch"
        self.patch.write_text("--- a/adapter.go\n+++ b/adapter.go\n@@ -1 +1,2 @@\n package im\n+// connected\n")
        self.pin = source_digest(self.src)
        (self.ext / "upstream.json").write_text(json.dumps({
            "revision": "testrev", "im_sha256": self.pin, "patches": [self.patch.name]
        }))

    def test_only_temporary_copy_changes(self):
        for name in ("first", "second"):
            out = self.tmp / name
            assemble(self.src, out, "testrev", self.ext)
            self.assertIn("// connected", (out / "adapter.go").read_text())
            self.assertTrue((out / "dingtalk/dingtalk.go").is_file())
            self.assertTrue((out / "attendance.go").is_file())
            self.assertEqual(source_digest(self.src), self.pin)
        self.assertEqual(source_digest(self.tmp / "first"), source_digest(self.tmp / "second"))

    def test_reject_upstream_changes_and_missing_patch(self):
        out = self.tmp / "candidate"
        with self.assertRaises(ValueError):
            assemble(self.src, out, "upgrade", self.ext)
        (self.src / "extra.go").touch()
        with self.assertRaises(ValueError):
            assemble(self.src, out, "testrev", self.ext)
        (self.src / "extra.go").unlink()
        self.patch.unlink()
        with self.assertRaises(ValueError):
            assemble(self.src, out, "testrev", self.ext)
        self.assertFalse((out / "attendance.go").exists())

    def test_no_overwrite_or_self_copy(self):
        with self.assertRaises(ValueError):
            assemble(self.src, self.src / "copy", "testrev", self.ext)
        (self.ext / "common/adapter.go").touch()
        with self.assertRaises(ValueError):
            assemble(self.src, self.tmp / "try", "testrev", self.ext)
        self.assertEqual(source_digest(self.src), self.pin)

    def test_version_pins_and_image_digest(self):
        lock = json.loads((ROOT / "frameworks/versions.json").read_text())["weknora"]
        pin = json.loads((IM / "upstream.json").read_text())
        self.assertEqual(lock["revision"], pin["revision"])
        self.assertEqual(pin["patches"], sorted(f.name for f in (IM / "patches").glob("*.patch")))
        for directory in ("docker/weknora", "extensions/weknora/im"):
            shutil.copytree(ROOT / directory, self.tmp / directory)
        (self.tmp / "scripts").mkdir()
        shutil.copyfile(ROOT / "scripts/im_overlay.py", self.tmp / "scripts/im_overlay.py")
        self.assertEqual(app_digest(), app_digest(self.tmp))
        with (self.tmp / "extensions/weknora/im/dingtalk/sy_files.go").open("a") as f:
            f.write("// new version\n")
        self.assertNotEqual(app_digest(), app_digest(self.tmp))

    def test_real_overlay_when_upstream_present(self):
        source = ROOT / "frameworks/weknora/internal/im"
        if not source.exists():
            self.skipTest("no local framework checkout")
        pin = json.loads((IM / "upstream.json").read_text())
        out = self.tmp / "im"
        assemble(source, out, pin["revision"])
        self.assertEqual(source_digest(source), pin["im_sha256"])
        self.assertIn("collectAndSendIMArtifacts", (out / "service.go").read_text())
        self.assertIn("SendFile", (out / "dingtalk/sy_files.go").read_text())
        self.assertIn("handleAttendanceMaterial", (out / "sy_attendance.go").read_text())
        self.assertTrue((out / "dingtalk/sy_delivery_test.go").exists())
