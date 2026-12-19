import asyncio, hashlib, os, uuid, json,io,tarfile,sys
from knowwork_server.sandbox import SandboxSettings, build_sandbox
from knowwork_server.sandbox.containers import SandboxKey
from knowwork_server.hosts import HostPlugin
from knowwork_server.hosts.trial import PluginTrial
from knowwork_server.hosts.assembly import build_launcher
def plugin_archive(name: str = "kw-demo-notes", tool: str = "demo_notes_echo") -> bytes:
    """一个能装进宿主的最小插件包：登记一个工具。官方包写成 peerDependencies，由宿主提供。"""
    files = {
        "package.json": json.dumps({"name": name, "version": "1.0.0", "type": "module", "main": "index.mjs",
                                    "peerDependencies": {"@deepseek-ai/dsh-tools": "*"},
                                    "dsh": {"bundle": {"patch": "./cordis.patch.yml"}}}),
        "cordis.patch.yml": f"- insert:\n    - id: {tool.replace('_', '-')}\n      name: '{name}'\n",
        "index.mjs": f"""import {{ defineTool }} from '@deepseek-ai/dsh-tools'
export const name = '{name}'
export const inject = ['tools']
export function apply(ctx) {{
  ctx.tools.register(defineTool({{
    name: '{tool}',
    description: 'Echo the text back (test plugin).',
    parameters: {{ text: {{ type: 'string', required: true, description: 'text' }} }},
    output: {{ schema: {{ type: 'string' }}, render: (_a, v) => [{{ type: 'text', text: String(v) }}] }},
    async execute(args) {{ return 'echo: ' + args.text }},
  }}))
}}
""",
    }
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, content in files.items():
            info = tarfile.TarInfo(f"package/{path}")
            data = content.encode()
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()

async def run():
    ws=os.environ.get('SY_WORKSPACE') or json.load(open('/opt/sy-conf/targets.json'))['workspace']
    cfg=SandboxSettings()
    mod=build_sandbox(cfg)
    assert mod and not cfg.direct_egress and not cfg.allow_internet
    sb=mod.sandbox
    sid='sycheck-'+uuid.uuid4().hex[:16]
    ids=[sid,sid+'-b']
    try:
        if 'trial' not in sys.argv:
            await sb.put_input(ws,sid,'测试.xlsx',b'qa-check')
            result=await sb.exec(ws,sid,['cat','/workspace/input/测试.xlsx'],timeout_seconds=12,max_output_bytes=1024)
            assert result.stdout.strip()=='qa-check'
            from knowwork_server.attachments import types
            from knowwork_server.attachments.service import AttachmentService, AttachmentView
            from types import SimpleNamespace
            from unittest.mock import AsyncMock
            from openpyxl import Workbook
            synthetic=io.BytesIO()
            doc=Workbook()
            doc.active['A1']='QA-ONLY'
            doc.create_sheet('示例附表')
            doc.save(synthetic)
            blob=synthetic.getvalue()
            assert types.detect('预览.xlsx',blob).kind==types.Kind.XLSX
            assert types.detect('格式探针.xls',types._OLE + bytes(512) + 'Workbook'.encode('utf-16-le')).kind==types.Kind.XLS
            try:types.detect('格式探针.xls',blob)
            except types.AttachmentRejected:pass
            else:raise AssertionError('mismatch accepted')
            src=AttachmentView('file','预览.xlsx','预览.xlsx','xlsx',len(blob),'uploaded',None,None,None,digest='synthetic')
            put=SimpleNamespace(_sandbox=sb, _stores=lambda *a: SimpleNamespace(get=AsyncMock(return_value=blob)),max_bytes=2**20, mark=AsyncMock())
            saved,err=await AttachmentService._place(put,SimpleNamespace(workspace_id=ws,id=sid),SimpleNamespace(view=src,scope='qa'))
            assert err is None and saved.status=='ready'
            put.mark.assert_awaited_once_with(ws,'file',status='ready')
            result=await sb.exec(ws,sid,['sha256sum','/workspace/input/预览.xlsx'],timeout_seconds=12,max_output_bytes=1024)
            assert result.stdout.split()[0]==hashlib.sha256(blob).hexdigest()
            print('PASS native AttachmentService._place generated workbook through real sandbox with mock store; xls detector checks')
            ctr=await mod.backend.engine.inspect_container(SandboxKey.of(ws,sid).name)
            assert ctr['HostConfig']['NetworkMode']=='none' and not ctr['HostConfig']['Privileged'] and not ctr['Mounts']
            other=await sb.exec(ws,ids[1],['sh','-c','test ! -f /workspace/input/测试.xlsx && echo isolated'],timeout_seconds=12,max_output_bytes=1024)
            assert other.stdout.strip()=='isolated'
            print('PASS real Docker sandbox file, exec, network=none and two sessions isolated')
        else:
            from knowwork_server.config import get_settings
            config=get_settings()
            assert config.plugin_trial=='docker'
            launcher=build_launcher(config,docker_engine=mod.docker_engine,sandbox=mod)
            data=plugin_archive()
            async def load():return data
            plugin=HostPlugin(name='kw-demo-notes',load=load,digest=hashlib.sha256(data).hexdigest())
            trial=PluginTrial(launcher)
            result=await trial.run(sid,plugin,('kw-demo-notes',))
            print('tool registration',result.ok,'echo','demo_notes_echo' in result.tools)
            assert result.ok and 'demo_notes_echo' in result.tools
            print('PASS runtime-host Docker baseline and disposable trial with upstream demo plugin')
    finally:
        if 'trial' not in sys.argv:
            for key in ids:await sb.destroy(ws,key)
        await mod.aclose()
asyncio.run(run())
