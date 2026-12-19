"""Run inside the backend. Create a site backup without running Bench's retention cleanup."""

import os
from pathlib import Path
import sys
import tempfile


def publish(source, target):
    files = list(source.iterdir())
    if len(files) != 2 or any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in files):
        raise ValueError("备份缺少数据库或站点配置，未执行安装")
    if any((target / p.name).exists() for p in files):
        raise FileExistsError("有同名备份，请稍后重新执行")
    for p in files:
        p.chmod(0o600)
        # A name collision must never overwrite an existing backup.
        os.link(p, target / p.name)


def backup(site):
    import frappe
    from frappe.utils.backups import BackupGenerator, get_backup_path

    frappe.init(site=site, sites_path="sites")
    try:
        frappe.connect()
        cfg = frappe.conf
        target = Path(get_backup_path()).resolve()
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Use the native dump generator only. The scheduled wrapper also prunes historical backups.
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".app-backup-") as tmp:
            job = BackupGenerator(
                cfg.db_name,
                cfg.db_user,
                cfg.db_password,
                db_socket=cfg.db_socket,
                db_host=cfg.db_host,
                db_port=cfg.db_port,
                db_type=cfg.db_type,
                backup_path=tmp,
            )
            job.get_backup(ignore_files=True, force=True)
            publish(Path(tmp), target)
    finally:
        frappe.destroy()


if __name__ == "__main__":
    backup(sys.argv[1])
