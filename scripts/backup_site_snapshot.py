"""Run via the backend Python interpreter with a dedicated empty staging directory."""
import sys
from pathlib import Path


def capture(site, directory, full):
    import frappe
    from frappe.utils.backups import BackupGenerator

    dest = Path(directory).resolve(strict=True)
    if (dest.parent != Path("sites").resolve() or not dest.name.startswith(".sy-backup-")
            or any(dest.iterdir())):
        raise ValueError("临时目录异常")
    frappe.init(site=site, sites_path="sites")
    try:
        frappe.connect()
        if frappe.get_system_settings("encrypt_backup"):
            raise RuntimeError("本站已启用原生密文备份，请先配置并验证密文恢复流程")
        cfg = frappe.conf
        job = BackupGenerator(cfg.db_name, cfg.db_user, cfg.db_password, db_socket=cfg.db_socket,
                              db_host=cfg.db_host, db_port=cfg.db_port, db_type=cfg.db_type,
                              backup_path=str(dest), compress_files=full)
        job.get_backup(ignore_files=not full, force=True)
        paths = [job.backup_path_db, job.backup_path_conf]
        if full:
            paths.extend([job.backup_path_files, job.backup_path_private_files])
        if not all(Path(s).parent == dest and Path(s).is_file() and Path(s).stat().st_size for s in paths):
            raise ValueError("Frappe 输出不完整")
    finally:
        frappe.destroy()


if __name__ == "__main__":
    capture(sys.argv[1], sys.argv[2], sys.argv[3] == "full")
