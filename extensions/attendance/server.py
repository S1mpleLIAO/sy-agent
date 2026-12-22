import hmac
import json
import os
import re
import secrets
import shutil
import threading
import time
import traceback
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

import ding
import paper

ROOT = Path("/attendance")
SECRET = Path("/keys/token").read_text().strip()
origin = os.environ["ORIGIN"]
locks = defaultdict(threading.Lock)


def field(t, desc):
    return {"type": t, "description": desc}


def tool(name, desc, **fields):
    return dict(
        name="sy_kq_" + name,
        description=desc,
        inputSchema=dict(type="object", properties=fields, additionalProperties=False),
        annotations=dict(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
    )


tools = [
    tool("photo", "技能01。内网读取本会话最新一批考勤照片并用 Qwen4 Max 整表、分段与局部复读，自动裁去身份栏。无需传参。"),
    tool(
        "ding",
        "技能02。解析本会话最新一批钉钉Excel和纸表，返回人员覆盖、部门差异、启用日期及合并排班候选。无需传参。",
    ),
    tool(
        "report",
        "技能03。沿用本批已明确规则生成可下载待复核工作簿，不能审批或写回。没有新规则请传空对象。",
        mapping=field(
            "string", "纸表全局行号=钉钉Excel行号，逗号分隔，如 10=13。只用于单份Excel且人工指明。"
        ),
        activation=field("string", "已确认打卡启用日，纸表行号=当月日，如 10=27。"),
        sign_once=field("string", "长期出差仅签到的纸表行号，如 3,4"),
        normal_rows=field("string","已确认正常出勤的纸表行号/日号组合，逗号分隔，跨部门或部分人员时使用。整组替换，空串撤销。"),
        normal_days=field("string", "仅限单部门全员已明确确认正常出勤的日号，逗号分隔，空串撤销"),
        dept_ok=field("boolean", "仅用户明确认可本批部门别名时传true"),
        corrections=field(
            "string", "纸表行号/日号=标记，逗号分隔，如 4/25=+8.5,2/8=A。只传明确核实的修改。"
        ),
    ),
]


def sendfile(p, data):
    t = p.with_suffix(".tmp")
    t.write_text(json.dumps(data, ensure_ascii=False))
    t.replace(p)


def batch(root, suffix):
    for d in sorted(root.glob("batch-*"), reverse=True):
        fs = sorted(d.glob("*." + suffix))
        if fs:
            return fs
    return []


def load(fs, parse):
    values = []
    for f in fs:
        cache = Path(str(f) + (".kq-v4-local.json" if parse is ding.parse else ".kq-v3-qwen4-max.json"))
        if not cache.exists():
            sendfile(cache, parse(f))
        values.append(json.loads(cache.read_text()))
    return values


def execute(sid, op, args):
    import audit

    if op not in {item["name"] for item in tools}:
        raise ValueError("未知的考勤操作")
    root = ROOT / sid
    if not (root / "owner").is_file():
        raise ValueError("请在当前会话上传出勤表照片和钉钉月度汇总")
    with locks[sid]:
        os.utime(root, None)
        pics = batch(root, "photo")
        books = batch(root, "xlsx")
        if not pics:
            raise ValueError("尚缺纸表照片")
        pages = load(pics, paper.paper)
        for page, path in zip(pages, pics):
            page["photo_path"] = path
        people = audit.people(pages)
        if op == "sy_kq_photo":
            return dict(
                月份=sorted({p["month"] for p in pages}),
                纸表页数=len(pages),
                纸表人数=len(people),
                局部复读格=sum(len(z) for p in pages for z in p["zoom"]),
                双读疑格=sum(
                    paper.flagged(a[k], b[k]) for p in pages for a, b in zip(p["a"], p["b"]) for k in a
                ),
                下一步="继续调用 sy_kq_ding",
            )
        if not books:
            raise ValueError("尚缺钉钉原始月度汇总xlsx")
        records = []
        for i, rows in enumerate(load(books, ding.parse), 1):
            for r in rows:
                r["book"] = i
                records.append(r)
        if len({p["month"] for p in pages} | {r["month"] for r in records}) != 1:
            raise ValueError("本批年月不一致，请分会话上传")
        rev = "-".join(f.parent.name for f in [pics[0], books[0]])
        rulefile = root / (rev + ".rules")
        rules = json.loads(rulefile.read_text()) if rulefile.exists() else {}
        if op == "sy_kq_ding":
            return audit.preview(people, records, rules)
        if op != "sy_kq_report":
            raise ValueError("无此工具")
        updated = audit.update(rules, args, people, records)
        rid = secrets.token_hex(16)
        summary = audit.report(root / (rid + ".xlsx"), people, records, updated)
        if pics != batch(root, "photo") or books != batch(root, "xlsx"):
            raise ValueError("文件已更换，请按最新一批重新核对")
        sendfile(rulefile, updated)
        sendfile(root / (rid + ".rev"), rev)
        summary["下载"] = "[下载考勤审核结果（待复核）](" + origin + "/sy-audit/" + sid + "/" + rid + ")"
        return summary


def safe(path):
    return bool(re.fullmatch("[A-Za-z0-9_-]{8,100}", path))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, obj, code=200, ctype="application/json"):
        data = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            return self.reply({"ok": True})
        m = re.fullmatch("/api/v1/sy-audit/([a-zA-Z0-9_-]{8,100})/([a-f0-9]{32})", self.path)
        if not m:
            return self.reply({}, 405)
        sid, rid = m.groups()
        root = ROOT / sid
        try:

            def get(path):
                req = Request(
                    "http://app:8080/api/v1/" + path,
                    headers={
                        "Authorization": self.headers.get("Authorization", ""),
                        "X-Tenant-ID": "10000",
                    },
                )
                with build_opener(ProxyHandler({})).open(req, timeout=6) as r:
                    data = json.load(r)
                    return data.get("data", data)

            user = get("auth/me")["user"]
            if user["id"] != (root / "owner").read_text() or get("sessions/" + sid)["id"] != sid:
                raise PermissionError()
            rev = "-".join(f.parent.name for f in [batch(root, "photo")[0], batch(root, "xlsx")[0]])
            if json.loads((root / (rid + ".rev")).read_text()) != rev:
                raise PermissionError()
            payload = (root / (rid + ".xlsx")).read_bytes()
        except Exception:
            return self.reply({}, 403)
        return self.reply(payload, 200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def do_POST(self):
        # Both WeKnora static credential transports use our private service secret.
        bearer = self.headers.get("Authorization", "").encode()
        api_key = self.headers.get("X-API-Key", "").encode()
        if self.path != "/mcp" or not (
            hmac.compare_digest(bearer, ("Bearer " + SECRET).encode())
            or hmac.compare_digest(api_key, SECRET.encode())
        ):
            return self.reply({}, 401)
        n = int(self.headers.get("Content-Length", "0"))
        if not 0 < n < 50000:
            return self.reply({}, 400)
        x = json.loads(self.rfile.read(n))

        def ret(data):
            return self.reply(dict(jsonrpc="2.0", id=x.get("id"), result=data))

        method = x.get("method", "")
        if method == "initialize":
            return ret(
                dict(
                    protocolVersion=x["params"]["protocolVersion"],
                    capabilities={"tools": {}},
                    serverInfo=dict(name="senyuan-kaoqin", version="3.0"),
                )
            )
        if method.startswith("notifications/"):
            return self.reply(b"", 202)
        if method == "ping":
            return ret({})
        if method == "tools/list":
            return ret({"tools": tools})
        if method in ("resources/list", "prompts/list"):
            return ret({method.split("/")[0]: []})
        if method != "tools/call":
            return self.reply(
                dict(jsonrpc="2.0", id=x.get("id"), error=dict(code=-32601, message="unknown method"))
            )

        def content(o, fail=False):
            return ret(
                dict(isError=fail, content=[dict(type="text", text=json.dumps(o, ensure_ascii=False))])
            )

        args = x["params"].get("arguments") or {}
        ctx = args.pop("_sy_context", {}) or {}
        sid = ctx.get("session", "")
        if not isinstance(sid, str) or not safe(sid) or not ctx.get("message"):
            return content("仅限已登录的考勤助手会话", True)
        try:
            return content(execute(sid, x["params"]["name"], args))
        except ValueError as e:
            return content(
                str(e)
                if re.fullmatch(r"[一-龥A-Za-z0-9，。、： ]{2,100}", str(e)) and re.match("[一-龥]", str(e))
                else "文件或参数格式无效，请核实原件",
                True,
            )
        except Exception as e:
            print(
                type(e).__name__,
                [(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(e.__traceback__)][-5:],
            )
            return content("核对失败，请检查报表格式或联系管理员", True)


def expire():
    while True:
        for d in ROOT.iterdir():
            if d.is_dir() and safe(d.name) and time.time() - d.stat().st_mtime > 7 * 86400:
                with locks[d.name]:
                    if d.exists() and time.time() - d.stat().st_mtime > 7 * 86400:
                        shutil.rmtree(d)
        time.sleep(3600)


if __name__ == "__main__":
    threading.Thread(target=expire, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 9012), Handler).serve_forever()
