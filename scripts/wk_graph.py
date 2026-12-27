"""Optional native GraphRAG service for the existing WeKnora stack."""
from instance import HOME, save
import secrets

BASE = HOME / "weknora" / "admin"
IMAGE = "m.daocloud.io/docker.io/library/neo4j@sha256:155c8aad10d5c838bc3bbc476c0418779086547822acb214ec5e3d49ba336907"

def enabled():
    return (BASE / "graph.env").is_file()

def prepare():
    """Generate the two service-specific environment files only once."""
    if enabled():
        if not (BASE / "neo4j.env").exists():
            raise ValueError("图谱配置不完整，请恢复原凭据")
        return
    if (BASE / "neo4j.env").exists():
        raise ValueError("已有图谱凭据，请恢复 graph.env")
    key = secrets.token_hex(32)
    save(BASE / "neo4j.env", "NEO4J_AUTH=neo4j/" + key + "\n")
    save(BASE / "graph.env", "NEO4J_ENABLE=true\nNEO4J_URI=bolt://neo4j:7687\nNEO4J_USERNAME=neo4j\nNEO4J_PASSWORD=" + key + "\n")

def attach(data):
    services = data["services"]
    if not enabled():
        if "neo4j" in services:
            raise ValueError("缺少 graph.env，请先恢复图谱配置")
        return
    if not (BASE / "neo4j.env").is_file():
        raise ValueError("缺少 neo4j.env")
    data.setdefault("volumes", {})["neo4j-data"] = {}
    services["neo4j"] = {
        "image": IMAGE, "networks": ["isolated"], "restart": "unless-stopped",
        "volumes": ["neo4j-data:/data"], "env_file": ["./admin/neo4j.env"],
        "cpus": 2, "mem_limit": "3g", "stop_grace_period": "60s",
        "environment": {
            "NEO4J_PLUGINS": '["apoc"]',
            "NEO4J_server_memory_heap_initial__size": "512m",
            "NEO4J_server_memory_heap_max__size": "1g",
            "NEO4J_server_memory_pagecache_size": "512m",
            "NEO4J_dbms_usage__report_enabled": "false",
            "NEO4J_server_http_enabled": "false",
        },
        "healthcheck": {
            "test": ["CMD-SHELL", "bash -c 'exec 3<>/dev/tcp/127.0.0.1/7687'"],
            "start_period": "45s", "interval": "12s", "timeout": "5s", "retries": 6,
        },
        "logging": {"driver": "json-file", "options": {"max-size": "12m", "max-file": "3"}},
    }
    app = services["app"]
    app["environment"] = [v for v in app.get("environment", []) if not v.startswith("NEO4J_")]
    files = app.setdefault("env_file", [])
    if "./admin/graph.env" not in files:
        files.append("./admin/graph.env")
    app.setdefault("depends_on", {})["neo4j"] = {"condition": "service_healthy"}
