"""Explicit install for the WeKnora attendance pilot. No Frappe API or shared procurement credentials."""

import json
import sys

from agent_remote import catalog
from agent_sync import api_client
from instance import HOME, ROOT, save
from wk_install import SANDBOX

base = ROOT / "agents/attendance"
state = HOME / "attendance"
names = ["sy-paper", "sy-dingtalk", "sy-audit"]
api = api_client()


def ensure(key, path, body):
    file = state / key
    if not file.exists():
        item = api.request(path, body)
        save(file, item["id"])
    return file.read_text().strip()


if "skills" in sys.argv:
    config = dict(
        sandbox_type="docker",
        docker=dict(
            host="unix:///run/wkgate/docker.sock",
            image=SANDBOX,
            cpu_limit=1,
            memory_limit_mb=1024,
            pids_limit=128,
            network_mode="none",
        ),
        network=dict(deny_egress_by_default=True),
    )
    sandbox = ensure("sandbox", "sandbox-configs", dict(name="森远考勤技能（离线）", config=config))
    import agent_remote

    files = {f"skills/{n}/SKILL.md": (base / "skills" / n / "SKILL.md").read_text() for n in names}
    agent_remote.install(api, sandbox, files, expected={k: True for k in names})
    print({k: v["status"] for k, v in catalog(api, sandbox)[0].items()})
if "connect" in sys.argv:
    sid = ensure(
        "service",
        "mcp-services",
        dict(
            name="森远考勤核对",
            description="按会话隔离的考勤原件核对",
            enabled=True,
            transport_type="http-streamable",
            url="http://wk-attendance:9012/mcp",
            auth_config={"auth_type": "bearer"},
            advanced_config=dict(timeout=180, retry_count=1, retry_delay=1),
        ),
    )
    path = "mcp-services/" + sid
    transport = api.request(path)["auth_config"]["auth_type"]
    if transport == "api_key":
        key = transport
    elif transport == "bearer":
        key = "token"
    else:
        raise KeyError(transport)
    api.request(path + "/credentials", {key: (state / "keys/token").read_text().strip()}, "PUT")
    for tool in ["sy_kq_photo", "sy_kq_ding", "sy_kq_report"]:
        api.request(
            path + "/tool-approvals/" + tool, dict(require_approval=False, enabled=True, risk="read"), "PUT"
        )
    print("MCP configured")
if "agent" in sys.argv:
    model = next(m["id"] for m in api.request("models") if m["name"] == "qwen4-max")
    settings = json.loads((base / "agent.json").read_text())
    settings.update(
        model_id=model,
        system_prompt=(base / "prompt.md").read_text(),
        mcp_services=[(state / "service").read_text().strip()],
        sandbox_config_id=(state / "sandbox").read_text().strip(),
        selected_skills=names,
    )
    body = dict(
        name="森远考勤审核助手",
        description="同一批上传出勤表照片与钉钉月度汇总。裁去身份栏后由优刻得 Qwen4 Max 整表识别和分段复读，按行号复核，下载审核表。仅供试点。",
        config=settings,
        runnable_by_viewer=False,
    )
    aid = ensure("agent", "agents", body)
    if "update" in sys.argv:
        api.request("agents/" + aid, body, "PUT")
    a = api.request("agents/" + aid)
    print(
        a["name"],
        a.get("runnable_by_viewer"),
        a["config"]["selected_skills"],
        a["config"]["mcp_selection_mode"],
    )
