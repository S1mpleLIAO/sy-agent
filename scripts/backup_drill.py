"""Optional database restore checks, with disposable local images, storage and network."""
import gzip
import os
import secrets
import shutil
import subprocess
import time
from contextlib import contextmanager
from uuid import uuid4

from backup_store import check


def command(*args, **opts):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=opts.pop("timeout", 1800), **opts).stdout


@contextmanager
def temporary_database(flavor):
    postgres = flavor in ("postgres","weknora")
    from instance import project
    original = project()+("-postgres-1" if postgres else "-db-1")
    if flavor=="weknora":
        from instance import names
        original=names()[2]+"-postgres-1"
    image = command("docker", "inspect", "-f", "{{.Image}}", original).decode().strip()
    check(image.startswith("sha256:"), "找不到本机数据库镜像")
    name = "sy-drill-" + uuid4().hex
    volume = "/var/lib/postgresql/data" if postgres else "/var/lib/mysql"
    db = "POSTGRES_DB=knowwork" if postgres else "MARIADB_DATABASE=drill"
    if flavor=="weknora":db="POSTGRES_DB=postgres"
    var = "POSTGRES_PASSWORD" if postgres else "MARIADB_ROOT_PASSWORD"
    secret = secrets.token_urlsafe(32)
    env = dict(os.environ, **{var: secret, "MYSQL_PWD": secret})
    ident = command("docker", "run", "--pull=never", "-d", "--rm", "--network", "none",
                    "--name", name, "--memory", "3g", "--cpus", "2", "--pids-limit", "320",
                    "--tmpfs", volume + ":rw,nosuid,nodev,size=2g", "-e", var, "-e", db,
                    image, env=env).decode().strip()
    try:
        args = ["docker", "exec", "-i"]
        if not postgres:
            args += ["-e", "MYSQL_PWD"]
        args.append(ident)

        def run(*cmd, **opts):
            return command(*args, *cmd, env=env, **opts)

        probe = (["psql", "-U", "postgres", "-d", "knowwork", "-Atc", "SELECT 1"] if postgres
                 else ["mariadb", "-uroot", "-N", "drill", "-e", "SELECT 1"])
        if flavor=="weknora":probe[4]="postgres"
        for _ in range(90):
            try:
                # During image init a temporary daemon may already accept queries.
                pid = run("cat", "/proc/1/comm").strip()
                if pid in (b"postgres", b"mariadbd", b"mysqld") and run(*probe).strip() == b"1":
                    break
            except subprocess.CalledProcessError:
                pass
            time.sleep(1)
        else:
            raise RuntimeError("临时数据库启动超时")
        yield run, args, env
    finally:
        subprocess.run(["docker", "rm", "-f", "-v", ident], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45)


def restore_mariadb(dump):
    with temporary_database("mariadb") as (run, args, env):
        with gzip.open(dump, "rb") as sql, subprocess.Popen(
            [*args, "mariadb", "-uroot", "--binary-mode", "drill"], env=env,
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ) as proc:
            try:
                with proc.stdin:
                    shutil.copyfileobj(sql, proc.stdin, 1024 * 1024)
                check(proc.wait(timeout=1800) == 0, "Frappe 数据库恢复失败")
            finally:
                if proc.poll() is None:
                    proc.kill()
        result = run("mariadb", "-uroot", "-N", "drill", "-e",
                     "SELECT count(*) FROM information_schema.tables WHERE table_schema=DATABASE()")
        check(int(result) > 0, "恢复后未发现业务表")
        print("MariaDB 恢复通过，表数", int(result))


def restore_postgres(bundle, deploy):
    with temporary_database("postgres") as (run, _, _):
        run("psql", "-X", "-U", "postgres", "-d", "knowwork", "-v", "ON_ERROR_STOP=1", "-c",
            "CREATE ROLE knowwork_owner NOLOGIN; CREATE ROLE knowwork_app NOLOGIN;")
        script = (deploy / "postgres/backup/restore-db.sh").read_text()
        with (bundle / "database.dump").open("rb") as pg:
            counts = run("sh", "-c", script, stdin=pg)
        expected = (bundle / "database-counts.tsv").read_bytes().splitlines()
        check(expected and sorted(counts.splitlines()) == sorted(expected), "KnowWork 恢复行数不匹配")
        print("PostgreSQL 恢复通过，逐表行数一致，表数", len(expected))


def drill(kind, base, deploy):
    check(kind != "files", "附件快照没有数据库，请去掉 --database")
    if kind in ("all", "db", "frappe"):
        restore_mariadb(next((base / "frappe").glob("*-database.sql.gz")))
    if kind=="weknora" or (kind=="all" and (base/"weknora").is_dir()):
        with temporary_database("weknora") as (run,_,_):
            run("createdb","-U","postgres","-T","template0","wk_restore")
            with (base/"weknora/database.dump").open("rb") as f:
                run("pg_restore","--no-owner","--no-acl","--exit-on-error","-U","postgres","-d","wk_restore",stdin=f)
            count=run("psql","-U","postgres","-d","wk_restore","-Atc","SELECT count(*) FROM sessions")
            check(int(count)>=0,"未发现会话表")
            print("WeKnora 数据库恢复通过")
    elif kind in ("all", "knowwork"):
        restore_postgres(next((base / "knowwork").glob("knowwork-*")), deploy)
