"""Optional internal companion for WeKnora. Activate only on provisioned sites."""

import hashlib

from instance import HOME, ROOT, project


def attach(data, origin):
    directory = HOME / "attendance"
    if not (directory / "keys/token").is_file():
        return
    import os

    jobs = directory / "jobs"
    jobs.mkdir(mode=0o700, exist_ok=True)
    os.chown(jobs, 1000, 1000)
    jobs.chmod(0o700)
    area = ROOT / "extensions/attendance"
    svc = data["services"]
    variant = hashlib.sha256(
        b"".join(f.read_bytes() for f in sorted(area.glob("*.py")) if f.name != "check.py")
    ).hexdigest()
    svc["wk-attendance"] = dict(
        image=project() + "/attendance:1",
        networks=["isolated"],
        restart="unless-stopped",
        labels={"io.senyuan.attendance": variant},
        read_only=True,
        tmpfs=["/tmp:rw,noexec,nosuid,size=100m"],
        security_opt=["no-new-privileges:true"],
        volumes=[
            "../../extensions/attendance:/service:ro",
            "../attendance/jobs:/attendance",
            "../attendance/keys/token:/keys/token:ro",
            "../../config/ucloud.env:/keys/ucloud:ro",
        ],
        environment=[
            "ORIGIN=" + origin,
            "https_proxy=${HTTPS_PROXY:-}",
            "NO_PROXY=localhost,app,127.0.0.1",
        ],
        mem_limit="2g",
        cpus=3,
        pids_limit=200,
    )
    a = svc["app"]
    a["volumes"] = [v for v in a["volumes"] if ":/attendance" not in str(v)] + [
        "../attendance/jobs:/attendance"
    ]
    env = a["environment"]
    env[:] = [v for v in env if not v.startswith("SY_ATTENDANCE_AGENT=")]
    agent = directory / "agent"
    if agent.exists():
        env.append("SY_ATTENDANCE_AGENT=" + agent.read_text().strip())
    for i, v in enumerate(env):
        if v.startswith("SSRF_WHITELIST=") and "wk-attendance" not in v:
            env[i] = v + ",wk-attendance"
