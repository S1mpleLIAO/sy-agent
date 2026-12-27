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
        for channel in ("dingtalk", "feishu", "wecom"):
            directory = self.src / channel
            directory.mkdir(parents=True)
            (directory / "factory.go").write_text(f"package {channel}\n")
        (self.src / "adapter.go").write_text("package im\n")
        for group in ("common", "attendance", "dingtalk", "tests", "patches"):
            (self.ext / group).mkdir(parents=True)
            if group != "patches":
                (self.ext / group / f"{group}.go").write_text("package im\n")
        self.patch = self.ext / "patches" / "hook.patch"
        self.patch.write_text("--- a/adapter.go\n+++ b/adapter.go\n@@ -1 +1,2 @@\n package im\n+// connected\n")
        self.pin = source_digest(self.src)
        (self.ext / "upstream.json").write_text(json.dumps({
            "required_channels": ["dingtalk"],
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

    def test_discovers_channel_packages_without_editing_manifest(self):
        for channel in ("wecom", "feishu"):
            directory = self.ext / channel
            directory.mkdir()
            (directory / "sy_files.go").write_text(f"package {channel}\n")
        out = self.tmp / "candidate"
        assemble(self.src, out, "testrev", self.ext)
        for channel in ("feishu", "wecom"):
            added = out / channel / "sy_files.go"
            self.assertTrue(added.is_file(), channel)
            self.assertEqual(added.read_text(), f"package {channel}\n")
        self.assertTrue((out / "dingtalk/dingtalk.go").is_file())
        self.assertFalse((out / "sy_files.go").exists())
        self.assertEqual(source_digest(self.src), self.pin)

    def test_reject_misspelled_channel(self):
        (self.ext / "feihsu").mkdir()
        (self.ext / "feihsu/sy_files.go").write_text("package feishu\n")
        with self.assertRaisesRegex(ValueError, "feihsu"):
            assemble(self.src, self.tmp / "bad", "testrev", self.ext)

    def test_reject_overwriting_discovered_channel_source(self):
        (self.ext / "wecom").mkdir()
        (self.ext / "wecom/factory.go").write_text("package wecom\n")
        with self.assertRaisesRegex(ValueError, "factory.go"):
            assemble(self.src, self.tmp / "collision", "testrev", self.ext)
        self.assertEqual(source_digest(self.src), self.pin)

    def test_reject_linked_channel(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "sy_files.go").write_text("package wecom\n")
        (self.ext / "wecom").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            assemble(self.src, self.tmp / "linked", "testrev", self.ext)

    def test_required_dingtalk_cannot_silently_disappear(self):
        shutil.rmtree(self.ext / "dingtalk")
        with self.assertRaisesRegex(ValueError, "dingtalk"):
            assemble(self.src, self.tmp / "missing", "testrev", self.ext)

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
        for directory in ("docker/weknora", "extensions/weknora/im", "extensions/weknora/im-runtime"):
            shutil.copytree(ROOT / directory, self.tmp / directory)
        (self.tmp / "scripts").mkdir()
        shutil.copyfile(ROOT / "scripts/im_overlay.py", self.tmp / "scripts/im_overlay.py")
        self.assertEqual(app_digest(), app_digest(self.tmp))
        channel = self.tmp / "extensions/weknora/im/feishu"
        channel.mkdir()
        file = channel / "sy_receipt.go"
        file.write_text("package feishu\n")
        added = app_digest(self.tmp)
        self.assertNotEqual(app_digest(), added)
        file.write_text("package feishu\n// updated\n")
        self.assertNotEqual(added, app_digest(self.tmp))
        shutil.rmtree(channel)
        self.assertEqual(app_digest(), app_digest(self.tmp))
        with (self.tmp / "extensions/weknora/im/dingtalk/sy_files.go").open("a") as f:
            f.write("// new version\n")
        self.assertEqual(app_digest(), app_digest(self.tmp))
        from im_overlay import plugin_digest
        self.assertNotEqual(plugin_digest(), plugin_digest(self.tmp))
        worker = self.tmp / "extensions/weknora/im-runtime/worker/change.go"
        worker.write_text("package main")
        self.assertEqual(app_digest(), app_digest(self.tmp))
        changed = plugin_digest(self.tmp)
        worker.unlink()
        self.assertNotEqual(changed, plugin_digest(self.tmp))
        wire = self.tmp / "extensions/weknora/im-runtime/wire/change.go"
        wire.write_text("package sywire")
        self.assertNotEqual(app_digest(), app_digest(self.tmp))
        self.assertNotEqual(changed, plugin_digest(self.tmp))

    def test_app_has_proxy_and_only_worker_has_real_dingtalk(self):
        from im_overlay import prepare_runtime
        runtime = self.tmp / "runtime"
        for sub in ("wire", "worker", "proxy"):
            (runtime / sub).mkdir(parents=True)
            (runtime / sub / (sub + ".go")).write_text("// " + sub)
        for mode in ("app", "worker", "test"):
            tree = self.tmp / mode
            assemble(self.src, tree, "testrev", self.ext)
            prepare_runtime(tree, mode, runtime)
            self.assertTrue((tree / "sywire/wire.go").is_file())
            self.assertEqual((tree / "dingtalk/proxy.go").exists(), mode == "app")
            self.assertEqual((tree / "dingtalk/dingtalk.go").exists(), mode != "app")
            self.assertEqual((tree / "syworker/worker.go").exists(), mode != "app")
            self.assertEqual((tree / "syproxy/proxy.go").exists(), mode == "test")
        self.assertEqual(source_digest(self.src), self.pin)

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
