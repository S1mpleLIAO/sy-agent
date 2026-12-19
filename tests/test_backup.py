"""Synthetic files only. Never call the running site, docker or a network target."""
import contextlib
import gzip
import hashlib
import io
import json
import sys
import tarfile
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import backup_ops as ops
from backup_store import Store, TZ, due, expiry, mirror


def fake_package(kind, base):
    def archive(path):
        with tarfile.open(path, "w:gz" if path.suffix == ".tgz" else "w") as out:
            info = tarfile.TarInfo("sample")
            info.size = 3
            out.addfile(info, io.BytesIO(b"xyz"))
    f = base / "frappe"
    f.mkdir()
    (f / "test-database.sql.gz").write_bytes(gzip.compress(b"SELECT 1;"))
    (f / "test-site_config_backup.json").write_text('{"db_type":"fake"}')
    if kind == "db":
        return
    archive(f / "test-private-files.tgz")
    archive(f / "test-files.tgz")
    archive(base / "system.tar")
    k = base / "knowwork" / "knowwork-sample"
    k.mkdir(parents=True)
    for name in ["host-data.tar", "files.tar", "secrets.tar"]:
        archive(k / name)
    for name in ["database.dump", "database-counts.tsv", "database-meta.tsv", "manifest.txt", "env"]:
        (k / name).write_bytes(b"PGDMP-test")
    checks = [hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name for p in k.iterdir()]
    (k / "SHA256SUMS").write_text("\n".join(checks) + "\n")


class BackupTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name)
        self.s = Store(self.path / "snapshots")
        self.now = datetime(2026, 12, 20, 3, 0, tzinfo=TZ)

    def save(self, kind="all", mode="manual", when=None):
        return self.s.publish(kind, mode, when or self.now, fake_package, ops.validate)

    def test_restore_and_corruption(self):
        item = self.save()
        dest = self.path / "copy"
        self.s.restore_to(item["id"], dest, ops.validate)
        self.assertEqual(dest.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(ValueError):
            self.s.restore_to(item["id"], dest, ops.validate)
        (self.s.root / item["id"] / "payload/system.tar").write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            self.s.verify(item["id"])
        with self.assertRaises(ValueError):
            self.s.verify("../outside")

    def test_invalid_package_not_visible(self):
        def incomplete(kind, base):
            fake_package(kind, base)
            (base / "knowwork/knowwork-sample/env").write_bytes(b"changed")
        with self.assertRaises(Exception):
            self.s.publish("all", "scheduled", self.now, incomplete, ops.validate)
        self.assertFalse(list(self.s.root.iterdir()))

    def test_retention(self):
        past = self.now - timedelta(hours=73)
        old = self.save("db", "scheduled", past)
        manual = self.save("db", "manual", past)
        upgrade = self.save("db", "upgrade", past)
        foreign = self.s.root / "pre-release"
        foreign.mkdir()
        self.s.expire(self.save("db", "scheduled"))
        self.assertTrue(foreign.exists())
        names = [i["id"] for i in self.s.records()]
        self.assertIn(manual["id"], names)
        self.assertIn(upgrade["id"], names)
        self.assertNotIn(old["id"], names)
        self.assertEqual((expiry("frappe", self.now) - self.now).days, 84)
        self.assertEqual((expiry("knowwork", self.now.replace(day=2)) - self.now.replace(day=2)).days, 30)
        self.assertEqual(expiry("frappe", self.now.replace(day=1)).year, 2027)

    def test_incremental(self):
        s = self.path / "live"
        s.mkdir()
        (s / "a").write_bytes(b"1")
        (s / "b").write_bytes(b"2")
        prior = self.path / "first"
        mirror(s, prior)
        (s / "a").write_bytes(b"3")
        new = self.path / "second"
        mirror(s, new, prior)
        self.assertTrue((new / "b").samefile(prior / "b"))
        self.assertFalse((new / "a").samefile(prior / "a"))
        self.assertEqual((prior / "a").read_bytes(), b"1")
        (s / "c").symlink_to(s / "b")
        with self.assertRaises(ValueError):
            mirror(s, self.path / "bad")

    def test_switch_and_schedule(self):
        with patch.object(ops, "STORE", self.s), patch.object(ops, "collect") as collector:
            with contextlib.redirect_stdout(io.StringIO()):
                ops.operate(SimpleNamespace(action="backup-run-due", dry_run=False),
                            {"schedule_enabled": False})
            collector.assert_not_called()
            self.assertFalse(self.s.root.exists())
        scheduled = [{"kind": k, "mode": "scheduled", "time": self.now.isoformat()} for k in ops.TYPES]
        self.assertFalse(list(due(self.now, scheduled)))
        self.assertEqual(list(due(self.now + timedelta(minutes=15), scheduled)), ["files"])
        self.assertEqual(list(due(self.now + timedelta(hours=1), scheduled)), ["files", "db"])
        self.assertEqual(list(due(self.now.replace(hour=1), [])), ["files", "db", "frappe"])

    def test_remote_is_unimplemented(self):
        config = self.path / "config.json"
        config.write_text(json.dumps(dict(schedule_enabled=True, remote=dict(enabled=True))))
        with patch.object(ops, "CONFIG", config), self.assertRaises(ValueError):
            ops.settings()
