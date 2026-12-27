"""Check the local candidate set, models and links. No network, add, commit or deployment."""
import ast
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote

ROOT=Path(__file__).resolve().parents[1]
APP='apps/procurement/senyuan/'
failures=[]


def git(*args):
    return subprocess.check_output(['git','-C',str(ROOT),*args]).decode()


def files():
    paths=git('ls-files','-z','--cached','--others','--exclude-standard')
    deleted=set(git('ls-files','-z','--deleted').split('\0'))
    return sorted(set(filter(None,paths.split('\0')))-deleted)


def check_ignore():
    samples=['agents/tender/sample.docx','agents/tender/skills/sy-tender-review/scripts/output.html',
             'runtime/tender/agent','config/guiji.env','extensions/weknora/proc.env','docker/test.ENV.bak','extensions/weknora/admin/login.txt',
             'scripts/clients.json','tests/access.token','extensions/weknora/admin/generated.json','docs/notes.DoCx','docs/sample.DOC','docs/example.XLSX','docs/example.CSV','tests/exports/test.json','scripts/key.PEM',
             'apps/procurement/senyuan/sy-query-terms.json','docs/credentials.json','scripts/.sy-query-provider',
             'tests/site.db-wal','docs/export.jsonl','tests/sample.SQL.gz','docker/key.KEY','apps/procurement/senyuan/test.PDF',
             'runtime/config/development.json','runtime/test','frameworks/frappe/setup.py','frameworks/weknora/go.mod','runtime/weknora/.env','runtime/weknora/admin/proc.env','frameworks/knowwork/package.json','.env','config.local.json','apps/procurement/.env.production','frappe/state/sites/tmp',
             'docs/sample.xlsx','docker/frappe/secrets/db_root','docker/frappe/sso/auth.key',
             'docker/knowwork/admin.json','extensions/knowwork/web/node_modules/dir/a.js',
             'apps/procurement/senyuan/private/file.txt','tests/sample.sql','docs/demo.pdf',
             'extensions/knowwork/web/dist/app.js','docs/site_config.json','docs/model.pem']
    for path in samples:
        if subprocess.run(['git','-C',str(ROOT),'check-ignore','-q','--no-index',path]).returncode!=0:
            failures.append('忽略规则未覆盖 '+path)
    tracked=git('ls-files','--cached','--ignored','--exclude-standard')
    if tracked.strip():
        failures.append('已有受忽略规则保护的文件被跟踪，请人工检查 git ls-files -ci --exclude-standard')


RULES={
    '私钥头': r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----',
    '服务凭据': r'(?<!\w)(?:sk-[\w-]{19,}|gh[pousr]_[\w-]{20,}|github_pat_[\w-]{15,}|AKIA[A-Z0-9]{16})',
    '内网地址':r'(?<![\d.])(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?!\d)',
    '登录实例':r'\b(?:lp|mcp|wc|chn|ch|ws|usr|user)_[a-f0-9]{10,}\b',
    '带认证的地址':r'https?://[^\s/@:]+:[^\s/@]+@',
    '凭据赋值':r"""(?i)\b(?:password|token_secret|client_secret|api[_-]?key|access_token|private_key|secret_key)\b["']?\s*[:=]\s*["'][^'"\s]{6,}["']""",
    '业务标识样例需脱敏':r'\b(?:WG|FZ|WX)\d{8,}\b',
    '本机绝对目录':r'(?<![\w])/(?:Users/[^/]+/|research/sy-agent/)',
}
def scan(rel,paths):
    f=ROOT/rel
    if f.is_symlink() or not f.is_file() or f.stat().st_size>2_000_000:
        failures.append('链接、缺失或文件过大 '+rel)
        return
    try:
        text=f.read_text()
    except UnicodeError:
        failures.append('二进制或编码不明 '+rel)
        return
    if '\x00' in text:
        failures.append('疑似二进制 '+rel)
    if f.suffix=='.py':
        ast.parse(text,filename=rel)
    if f.suffix=='.json':
        json.loads(text)
    for label,pattern in RULES.items():
        for item in re.finditer(pattern,text):
            failures.append('%s 第 %d 行发现%s'%(rel,text.count('\n',0,item.start())+1,label))
    if f.suffix=='.md':
        for path in re.findall(r'\[[^\]]*\]\(([^)\s]+)\)',text):
            if path.startswith(('#','https://','http://')):continue
            dest=(f.parent/unquote(path.split('#')[0])).resolve()
            if not dest.is_relative_to(ROOT) or not dest.exists():
                failures.append('无效文档链接 '+rel+' → '+path)
    if rel==APP+'www/procurement.html':
        for asset in re.findall(r'/assets/senyuan/([^"?#\s]+)',text):
            if APP+'public/'+asset not in paths:failures.append('未交付静态资源 '+asset)


def main():
    paths=files()
    from agent_snapshot import read as read_profile
    profile=read_profile()
    for name in profile:
        if 'agents/procurement/'+name not in paths:
            failures.append('助手快照被忽略，请检查文件名和忽略规则')
    expected_agents = {'agents/procurement/' + k for k in profile}
    expected_agents.update({
        'agents/tender/agent.json',
        'agents/tender/prompt.md',
        'agents/tender/skills/sy-tender-review/SKILL.md',
        'agents/tender/skills/sy-tender-review/scripts/word.py',
        'agents/tender/skills/sy-tender-review/scripts/extract.py',
        'agents/tender/skills/sy-tender-review/scripts/report.py',
        'agents/tender/skills/sy-tender-review/scripts/run.py',
        'agents/attendance/agent.json',
        'agents/attendance/prompt.md',
        'agents/attendance/skills/sy-paper/SKILL.md',
        'agents/attendance/skills/sy-dingtalk/SKILL.md',
        'agents/attendance/skills/sy-audit/SKILL.md',
    })
    actual_agents = {k for k in paths if k.startswith('agents/')}
    for path in sorted(expected_agents - actual_agents):
        failures.append('缺少助手交付文件 ' + path)
    for path in sorted(actual_agents - expected_agents):
        failures.append('助手交付清单外的文件 ' + path)
    check_ignore()
    required=['scripts/wk_api.py','scripts/wk_install.py','scripts/wk_views.sql.in','docker/weknora/compose.yaml.in','.env.example','manage','docker/dependencies.json','docker/frappe/Dockerfile','scripts/installer.py','scripts/images.py','scripts/provision.py','scripts/upstream.py','compose.yaml','frameworks/versions.json','README.md','.gitignore','config/project.example.json',
        'docker/frappe/compose.yaml.in','apps/apps.json','scripts/app_registry.py','scripts/new_app.py','scripts/dev_mode.py','scripts/site_backup.py',
        APP+'frontend/main.js',APP+'services/ledger.py',APP+'hooks.py', APP+'native_auth.py', APP+'agent.py',APP+'api.py',APP+'www/procurement.html',
        APP+'translations/zh.csv','apps/procurement/skills/sy-query/SKILL.md']
    required.extend(['scripts/agent_snapshot.py','scripts/agent_sync.py','scripts/agent_remote.py',
                     'scripts/provision.py','scripts/site_setup.py',
                     'scripts/instance.py','scripts/dotenv_sy.py','scripts/bootstrap_yaml.py','scripts/lifecycle.py'])
    from app_registry import check_app, git_rules, read_apps, render, validate_services
    apps=read_apps(ROOT/'apps')
    rules=(ROOT/'.gitignore').read_text()
    if rules != git_rules(rules,apps):
        failures.append('请检查 .gitignore 的应用目录与 apps/apps.json 是否一致')
    spec=render((ROOT/'docker/frappe/compose.yaml.in').read_text(),apps)
    validate_services(spec,apps)
    for folder, name in apps.items():
        app=ROOT/'apps'/folder
        required.extend(f'apps/{folder}/{rel}' for rel in check_app(app,name))
        if not any(path.startswith(f'apps/{folder}/{name}/public/') for path in paths):
            failures.append(f'{name}/public 缺少可以交付的文件，请保留 .gitkeep 或静态资源')
    required.extend('skills/sy-'+s+'/SKILL.md' for s in ['query','import','generate'])
    for path in required:
        if path not in paths:failures.append('缺少交付文件 '+path)
    for line in (ROOT/'.env.example').read_text().splitlines():
        key,sep,value=line.partition('=')
        if sep and key.strip() in {'FRAPPE_ADMIN_PASSWORD','WEKNORA_ADMIN_EMAIL','WEKNORA_ADMIN_PASSWORD','SILICONFLOW_API_KEY','DEEPSEEK_API_KEY','SY_CLIENT_IP','SY_SERVER_IP','SY_PROXY'} and value.strip():
            failures.append('示例配置必须留空 '+key.strip())
    for path in paths:
        scan(path,paths)
    defs=[p for p in paths if p.startswith(APP+'senyuan/doctype/') and p.endswith('.json')]
    data=[json.loads((ROOT/rel).read_text()) for rel in defs]
    names={d['name'] for d in data}
    for d in data:
        for f in d['fields']:
            if f['fieldtype'] in ['Link','Table'] and f.get('options','').startswith('SY ') and f['options'] not in names:
                failures.append('未知的关联对象 '+f['options'])
    touched=set()
    for path in ('scripts/wk_stack.py','docker/weknora/compile.sh','extensions/weknora/server.py',
                 'extensions/weknora/ops/members.py','extensions/weknora/frame/start.js',
                 'extensions/weknora/portal.py','extensions/weknora/frame/portal.js',
                 'extensions/weknora/frame/console.html','extensions/weknora/proxy.template',
                 'extensions/weknora/roles/procurement/role.json', 'tests/test_wk_portal.py',
                 APP+'wk_portal.py',APP+'public/agents.svg',
                 APP+'frontend/assistant/weknora.js',APP+'wk_membership.py',APP+'weknora.py'):
        if path not in paths:failures.append('缺少交付文件 '+path)
    if 'knowwork' in (ROOT/'compose.yaml').read_text().lower():
        failures.append('主服务仍引用旧助手')
    subprocess.run([sys.executable,'-B',str(ROOT/'scripts/schema.py'),'--check'],check=True)
    if failures:
        print(*failures,sep='\n')
        raise SystemExit(1)
    print('候选文件',len(paths),'Frappe 应用',len(apps),'采购 DocTypes',len(data),'字段',sum(len(d['fields']) for d in data),'上游修改点',len(touched))
    print('忽略样例、文件特征、文档链接、模型和资源检查通过。此扫描不能代替发布前人工审阅。')


if __name__=='__main__':
    main()
