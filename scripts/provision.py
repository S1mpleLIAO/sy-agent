"""Provision the native procurement assistant using the pinned WeKnora API."""
import json
import re
import subprocess

import installer as site
from instance import ROOT, info, save
import wk_stack as wk
from wk_api import initialize,authorize
from wk_install import ADMIN, SANDBOX, watcher

from agent_snapshot import MCP, TOOLS, read, parse, encode, require
from agent_remote import install, desired_agent, policy_apply, capture


def models(api,d):
    items=api.request('models') or []
    for name,kind,url,key in [
        ('BAAI/bge-m3','Embedding','http://wk-procure:9001/siliconflow/v1','SILICONFLOW_API_KEY'),
        (d['SY_MODEL'],'KnowledgeQA','https://api.deepseek.com/v1','DEEPSEEK_API_KEY')]:
        params=dict(base_url=url,provider='openai',api_key=d[key])
        if kind=='Embedding':
            params.update(embedding_parameters=dict(dimension=1024,truncate_prompt_tokens=8192))
        else:params.update(context_window=65536)
        match=next((x for x in items if x['name']==name and x['type']==kind),None)
        body=dict(name=name,display_name=name,type=kind,source='remote',parameters=params)
        model=match or api.request('models',body)
        save(ADMIN/kind,model['id'])

def connect(api,clients,mcp,policy):
    group=api.request('mcp-services') or []
    if isinstance(group,dict):group=group.get('services',[])
    svc=next((v for v in group if v['name']==mcp['name']),None)
    if not svc:
        auth=dict(auth_type='oauth',scopes=['mcp'],auth_server_metadata_url='http://wk-procure:9001/metadata',client_id=clients['mcp'][0])
        # Keep the connector reachable for personal OAuth and tool discovery during provisioning.
        svc=api.request('mcp-services',dict(mcp,enabled=True,transport_type='http-streamable',
                                             url=MCP,auth_config=auth))
    else:
        require(svc['url']==MCP and svc['auth_config']['auth_type']=='oauth','采购服务已被其他配置占用')
    sid=svc['id']
    path='mcp-services/'+sid
    save(ADMIN/'service',path)
    api.request(path+'/credentials',{'client_secret':clients['mcp'][1]},'PUT')
    password=json.loads((ADMIN/'generated.json').read_text())['PGPASSWORD']
    if not re.fullmatch('[a-f0-9]{64}',password) or not re.fullmatch('[a-zA-Z0-9-]+',sid):
        raise ValueError('连接器参数错误')
    sql=(ROOT/'scripts/wk_views.sql.in').read_text().format(pw=password,svc=sid)
    subprocess.run([*wk.command(),'exec','-T','postgres','psql','-U','postgres','-d','WeKnora','-v','ON_ERROR_STOP=1'],
                   input=sql,text=True,check=True,stdout=subprocess.DEVNULL)
    if clients['email'].lower()!=(ADMIN/'login.txt').read_text().splitlines()[0].lower():
        members='tenants/10000/members'
        email=clients['email']
        if not any(x['email'].lower()==email.lower() for x in api.request(members)['members']):
            try:api.request('system/admin/users/create',dict(email=email,username='sy-frappe-admin'))
            except ValueError:pass  # A retry may have completed user creation only.
            api.request(members,dict(email=email,role='admin'))
    user=authorize(path)
    user.request(path+'/metadata/refresh',{})
    tools=user.request(path+'/tools')
    if not all(name in json.dumps(tools) for name in TOOLS if policy[name]['enabled']):
        raise ValueError('MCP 工具不完整')
    policy_apply(api,path,policy)
    if not mcp['enabled']:
        api.request(path,{'enabled':False},'PUT')
    print('单点登录、个人授权及采购工具策略配置完成',flush=True)
    return sid


def skills(api,files):
    sid=ADMIN/'sandbox-id'
    if not sid.exists():
        config=dict(sandbox_type='docker',docker=dict(host='unix:///run/wkgate/docker.sock',image=SANDBOX,
            cpu_limit=1,memory_limit_mb=1024,pids_limit=128,network_mode='none'),network=dict(deny_egress_by_default=True))
        sandbox=api.request('sandbox-configs',dict(name='森远采购技能（离线）',config=config))
        save(sid,sandbox['id'])
    sandbox=sid.read_text()
    install(api,sandbox,files)
    return sandbox


def bootstrap_agent(api,d,clients,files):
    # Only called by the fresh-install path. Never replay this on an existing workspace.
    agent,mcp,policy=parse(files)
    model=agent['model'] if d['SY_MODEL']=='auto' else d['SY_MODEL']
    models(api,dict(d,SY_MODEL=model))
    svc=connect(api,clients,mcp,policy)
    sandbox=skills(api,files)
    body=desired_agent(files,(ADMIN/'KnowledgeQA').read_text(),svc,sandbox)
    path=ADMIN/'agent'
    assistant=api.request('agents/'+path.read_text(),body,'PUT') if path.exists() else api.request('agents',body)
    save(path,assistant['id'])
    service='mcp-services/'+svc
    save(wk.WK/'procurement/frame/settings.json',dict(tenant=10000,agent=assistant['id'],service=service),0o644)
    result=capture(api,('agents/'+assistant['id'],service,sandbox))
    expected={**files,'agent.json':encode(dict(agent,model=model))}
    require(result==expected,'新站助手与发布快照不符，未启用自动同步')
    from agent_sync import synchronize
    synchronize(result,accept=True)


def provision(d):
    print('配置 WeKnora 工作区、模型及采购授权',flush=True)
    meta=info()
    clients=site.site('clients',origin=meta['weknora'])
    require(clients['email'].strip().lower()!=(ADMIN/'login.txt').read_text().splitlines()[0].strip().lower(),
            '请为 WeKnora Owner 使用独立于 Frappe Administrator 的邮箱')
    save(ADMIN/'clients.json',clients)
    cfg=dict(frappe=meta['frappe'],weknora=meta['weknora'],assistant=False,upload_mb=10)
    if d['SY_PROXY']:cfg.update(https_proxy=d['SY_PROXY'])
    save(site.PRIVATE/'sy-settings.json',cfg,0o600,1000)
    site.compose('exec','-T','backend','bench','--site',site.SITE,'set-config','sy_weknora_origin',meta['weknora'])
    site.compose('exec','-T','backend','bench','--site',site.SITE,'clear-cache')
    site.up('frontend')
    api=initialize(d,clients)
    bootstrap_agent(api,d,clients,read())
    site.only_new(ADMIN/'managed-viewers.json',{})
    watcher()
