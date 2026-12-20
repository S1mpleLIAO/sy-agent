"""Local snapshot storage. Only published, scheduled snapshots participate in expiry."""
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")
LABEL = "sy-agent/backup/v1"
TYPES = ("all", "frappe", "weknora", "knowwork", "db", "files")
ID = re.compile(r"\d{8}T\d{6}-(?:all|frappe|weknora|knowwork|db|files)-[0-9a-f]{10}")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def regular_files(base):
    check(base.is_dir() and not base.is_symlink(), "目录异常")
    for folder, dirs, names in os.walk(base, onerror=raise_error):
        for name in sorted(dirs + names):
            path = Path(folder) / name
            mode = path.lstat().st_mode
            check(stat.S_ISDIR(mode) or stat.S_ISREG(mode), "不支持符号链接或特殊文件")
            if stat.S_ISREG(mode):
                yield path


def raise_error(exc):
    raise exc


def private(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(not path.is_symlink() and path.stat().st_uid == os.getuid(), "目录属主不符")
    check(path.stat().st_mode & 0o077 == 0, "备份目录权限须为 0700")
    return path


def inventory(base):
    return {p.relative_to(base).as_posix(): [p.stat().st_size, digest(p)]
            for p in regular_files(base)}


def mirror(source, target, previous=None):
    """Link unchanged files into a separately restorable private tree."""
    target.mkdir(mode=0o700, parents=True)
    for src in regular_files(source):
        rel = src.relative_to(source)
        before = src.stat()
        dest = target / rel
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        prior = previous / rel if previous else None
        if (prior and prior.is_file() and not prior.is_symlink()
                and prior.stat().st_size == before.st_size and digest(src) == digest(prior)):
            os.link(prior, dest)
        else:
            shutil.copyfile(src, dest)
            dest.chmod(0o600)
        after = src.stat()
        check((before.st_ino, before.st_size, before.st_mtime_ns) ==
              (after.st_ino, after.st_size, after.st_mtime_ns), "采集期间附件发生变化，请重试")


def period(kind, now):
    day = now.strftime("%Y%m%d")
    if kind == "files":
        return day + f"{now.hour:02}{now.minute // 15}"
    if kind == "db":
        return day + f"{now.hour:02}"
    return day


def expiry(kind, when):
    if kind in ("db", "files"):
        return when + timedelta(hours=72)
    days = 30
    if when.weekday() == 6:
        days = 84
    if when.day == 1:
        return when.replace(year=when.year + 1)
    return when + timedelta(days=days)


def due(now, records):
    for kind, hour in [("files", 0), ("db", 0), ("frappe", 1), ("weknora", 2)]:
        if now.hour < hour:
            continue
        if not any(r["kind"] == kind and r["mode"] == "scheduled"
                   and period(kind, datetime.fromisoformat(r["time"])) == period(kind, now)
                   for r in records):
            yield kind


class Store:
    def __init__(self, directory):
        self.root = Path(directory)

    def record(self, name):
        check(ID.fullmatch(name), "无效的备份编号")
        base = self.root / name
        meta = base / "manifest.json"
        check(not self.root.is_symlink() and not base.is_symlink()
              and not meta.is_symlink() and meta.is_file(), "找不到备份清单")
        item = json.loads(meta.read_text())
        stamp = datetime.fromisoformat(item["time"])
        check(item["format"] == LABEL and item["id"] == name
              and item["mode"] in ("manual", "scheduled", "upgrade")
              and item["kind"] in TYPES and stamp.utcoffset() == timedelta(hours=8)
              and name.startswith(stamp.strftime("%Y%m%dT%H%M%S-") + item["kind"] + "-")
              and bool(item["files"]), "备份清单不匹配")
        return item

    def records(self):
        if not self.root.exists():
            return []
        check(not self.root.is_symlink(), "存储目录不能是软链接")
        return [self.record(p.name) for p in sorted(self.root.iterdir(), reverse=True)
                if ID.fullmatch(p.name)]

    def verify(self, name, base=None):
        item = self.record(name)
        data = base if base is not None else self.root / name / "payload"
        check(inventory(data) == item["files"], "文件缺失、非预期或摘要不匹配")
        return item

    def publish(self, kind, mode, now, collect, validate):
        check(kind in TYPES and mode in ("manual", "scheduled", "upgrade"), "不支持的备份类型")
        private(self.root)
        name = now.strftime("%Y%m%dT%H%M%S-") + kind + "-" + uuid4().hex[:10]
        stage = Path(tempfile.mkdtemp(prefix=".partial-", dir=self.root))
        try:
            base = private(stage / "payload")
            collect(kind, base)
            for path in regular_files(base):
                path.chmod(0o600)
            validate(kind, base)
            entries = inventory(base)
            check(entries, "空快照")
            item = dict(format=LABEL, id=name, time=now.isoformat(), mode=mode,
                        kind=kind, files=entries)
            manifest = stage / "manifest.json"
            manifest.write_text(json.dumps(item, ensure_ascii=False, indent=2) + "\n")
            manifest.chmod(0o600)
            check(inventory(base) == entries, "写入校验失败")
            stage.rename(self.root / name)
            return item
        finally:
            if stage.exists():
                shutil.rmtree(stage)

    def expire(self, fresh):
        current = self.verify(fresh["id"])
        if current["mode"] != "scheduled":
            return
        now = datetime.fromisoformat(current["time"])
        for item in self.records():
            if (item["mode"] != "scheduled" or item["kind"] != current["kind"]
                    or expiry(item["kind"], datetime.fromisoformat(item["time"])) > now):
                continue
            path = self.root / item["id"]
            if {p.name for p in path.iterdir()} != {"manifest.json", "payload"}:
                continue
            self.verify(item["id"])
            trash = self.root / (".expired-" + item["id"])
            path.rename(trash)
            shutil.rmtree(trash)

    def restore_to(self, name, destination, validate):
        item = self.verify(name)
        dest = Path(destination)
        check(not dest.resolve().is_relative_to(self.root.resolve()), "不能恢复至备份库内部")
        check(not dest.exists() and not dest.is_symlink() and dest.parent.is_dir(),
              "恢复目标须为已有父目录下的全新目录")
        dest.mkdir(mode=0o700)
        try:
            shutil.copytree(self.root / name / "payload", dest / "payload")
            self.verify(name, dest / "payload")
            validate(item["kind"], dest / "payload")
        except BaseException:
            shutil.rmtree(dest)
            raise
        return item
