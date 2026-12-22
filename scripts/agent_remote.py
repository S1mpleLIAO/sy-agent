"""Read and restore one purchasing workspace via WeKnora's native management APIs."""
from copy import deepcopy
import io
import json
import re
import time
import zipfile

from agent_snapshot import (MCP, MCP_OPTIONS, OPTIONS, encode, parse, require,
                            skill_name, skill_path)


def index(rows, key='name'):
    out={r[key]:r for r in rows}
    require(len(out)==len(rows), '配置名称或标识重复')
    return out


def ident(value):
    require(isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}',value),'资源标识无效')
    return value


def bindings():
    from wk_install import ADMIN
    from wk_stack import WK
    frame=json.loads((WK/'procurement/frame/settings.json').read_text())
    service=(ADMIN/'service').read_text().strip()
    agent=ident((ADMIN/'agent').read_text().strip())
    sandbox=ident((ADMIN/'sandbox-id').read_text().strip())
    require(service=='mcp-services/'+ident(service.split('/')[-1]) and
            frame['agent']==agent and frame['tenant']==10000 and frame['service']==service,
            '请检查嵌入页与采购助手、MCP 绑定')
    return 'agents/'+agent, service, sandbox


def bundle(api, item):
    base='skills/catalog/'+ident(item['id'])+'/files'
    files={}
    for entry in api.request(base):
        path=entry['path']
        if entry.get('is_dir'):
            continue
        rel=skill_path(item['name'],path)
        require(0<=entry['size']<=512000 and rel not in files and len(files)<100,'技能文件列表异常')
        obj=api.request(base+'/content',params={'path':path})
        require(obj['path']==path and obj['encoding']=='utf-8' and
                len(obj['content'].encode())==entry['size'],'技能含无法完整导出的文件')
        files[rel]=obj['content']
    return files


def catalog(api,sandbox):
    installed=index(api.request('sandbox-configs/'+ident(sandbox)+'/skills') or [])
    directory=index(api.request('skills/catalog') or [])
    return installed,directory


def package_files(api,sandbox,installed,directory):
    files={}
    for name, row in installed.items():
        skill_name(name)
        item=directory.get(name)
        require(item and row['status']=='ready' and item.get('bundle_sha256') and
                item['bundle_sha256']==row.get('bundle_sha256'),
                '技能目录与采购沙箱版本不一致，请先完成安装或升级')
        files.update(bundle(api,item))
    return files


def policy_of(api,service):
    rows=api.request(service+'/tool-approvals')
    return {name:{k:r[k] for k in ('require_approval','enabled','risk')}
            for name,r in index(rows,'tool_name').items()}


def take(api,refs):
    ap,service,sandbox=refs
    raw=api.request(ap)
    c=raw['config']
    svc=api.request(service)
    require(raw['tenant_id']==svc['tenant_id']==10000 and not raw['is_builtin'] and
            raw['id']==ap.split('/')[-1] and svc['id']==service.split('/')[-1],
            '采购工作区或助手不匹配')
    require(svc['url']==MCP and svc['transport_type']=='http-streamable' and
            svc['auth_config']['auth_type']=='oauth','采购连接器地址或认证方式已改变')
    required=[svc['id']] if c['mcp_selection_mode']=='selected' else []
    require((c.get('mcp_services') or [])==required,'绑定了其他 MCP 服务，需先配置可迁移的连接器')
    require(c.get('sandbox_config_id')==sandbox and not c.get('knowledge_bases')
            and not any(c.get(k) for k in ('rerank_model_id','vlm_model_id','asr_model_id','web_search_provider_id')),
            '存在额外模型、检索服务、知识库或其他沙箱，需先建立映射')
    known=OPTIONS | {'model_id','system_prompt','selected_skills','mcp_services','sandbox_config_id',
                     'knowledge_bases','rerank_model_id','vlm_model_id','asr_model_id','web_search_provider_id'}
    require(not any(c[k] for k in c.keys()-known),'助手新增了尚未映射的配置项')
    models=[r for r in api.request('models') if r['type']=='KnowledgeQA']
    require(c['model_id'] in index(models,'id'),'绑定的对话模型不存在')
    model=index(models,'id')[c['model_id']]['name']
    require(sum(m['name']==model for m in models)==1,'同名模型无法映射')
    installed,directory=catalog(api,sandbox)
    agent=dict(schema=1,name=raw['name'],description=raw.get('description',''),model=model,
               settings={k:c[k] for k in c.keys() & OPTIONS},
               skills=sorted(c.get('selected_skills') or []),
               installed={k:v['enabled'] for k,v in installed.items()})
    mcp={k:svc[k] for k in MCP_OPTIONS if k in svc}
    mcp.setdefault('description','')
    mcp.setdefault('usage_instructions','')
    mcp.setdefault('advanced_config',{})
    head={'agent.json':encode(agent),'prompt.md':c['system_prompt'],
          'mcp.json':encode(mcp),'approvals.json':encode(policy_of(api,service))}
    return head,installed,directory


def capture(api,refs):
    # Refuse mixed revisions even when the admin saves during a multi-file export.
    head,installed,directory=take(api,refs)
    files=package_files(api,refs[2],installed,directory)
    require((head,installed,directory)==take(api,refs),'读取时后台配置变化，请重试')
    files.update(head)
    parse(files)
    return files


def desired_agent(files,model_id,service_id,sandbox):
    agent=parse(files)[0]
    cfg=deepcopy(agent['settings'])
    cfg.update(system_prompt=files['prompt.md'],model_id=model_id,
               mcp_services=[service_id] if cfg['mcp_selection_mode']=='selected' else [],
               sandbox_config_id=sandbox,selected_skills=agent['skills'])
    return dict(name=agent['name'],description=agent['description'],config=cfg)


def policy_apply(api,service,policy,current=None):
    for name, row in sorted(policy.items()):
        if (current or {}).get(name)!=row:
            api.request(service+'/tool-approvals/'+name,row,'PUT')


def install(api,sandbox,files,expected=None):
    if expected is None:expected=parse(files)[0]['installed']
    base='sandbox-configs/'+ident(sandbox)+'/skills'
    installed,directory=catalog(api,sandbox)
    for name, enabled in sorted(expected.items()):
        prefix='skills/'+name+'/'
        package={p:content for p,content in files.items() if p.startswith(prefix)}
        item=directory.get(name)
        if not item or bundle(api,item)!=package:
            stream=io.BytesIO()
            with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
                for p,content in sorted(package.items()):
                    z.writestr(p[len(prefix):],content.encode())
            api.request('skills/catalog',files={'file':(name+'.zip',stream.getvalue(),'application/zip')})
            item=index(api.request('skills/catalog'))[name]
            require(bundle(api,item)==package,'技能目录回读与导入内容不符')
        old=installed.get(name)
        if not old or old.get('bundle_sha256')!=item['bundle_sha256']:
            result=api.request('skills/catalog/'+ident(item['id'])+'/install',dict(sandbox_config_ids=[sandbox]))
            require(not result.get('errors') and not result.get('failed'),'技能安装请求失败')
        elif old['status']=='failed':
            api.request(base+'/'+ident(old['id'])+'/reinstall',{})
        for _ in range(120):
            row=index(api.request(base) or []).get(name)
            if row and row.get('bundle_sha256')==item['bundle_sha256']:
                require(row['status']!='failed','技能安装失败，请查看后台')
                if row['status']=='ready':
                    if row['enabled']!=enabled:
                        api.request(base+'/'+ident(row['id']),dict(enabled=enabled),'PATCH')
                    break
            time.sleep(2)
        else:
            raise ValueError('技能安装超时，请查看后台')


def restore(api,refs,desired,live):
    """Explicit restore only. Never delete services or remove shared installations."""
    if desired==live:
        return
    target,mcp,rules=parse(desired)
    old,previous,policy=parse(live)
    ap,service,sandbox=refs
    require(not old['installed'].keys()-target['installed'].keys(),
            '恢复会卸载现有技能，请先在后台核对，不自动删除')
    models=[r for r in api.request('models') if r['type']=='KnowledgeQA' and r['name']==target['model']]
    require(len(models)==1,'目标站缺少唯一同名模型，请先在后台配置模型')
    require(capture(api,refs)==live,'后台已变化，请重新预览')
    if (old['installed']!=target['installed'] or
        any(live.get(k)!=v for k,v in desired.items() if k.startswith('skills/'))):
        install(api,sandbox,desired)
    if previous!=mcp:
        api.request(service,{k:v for k,v in mcp.items() if previous.get(k)!=v},'PUT')
    policy_apply(api,service,rules,policy)
    if target['settings']!=old['settings'] or target['skills']!=old['skills']:
        body=desired_agent(desired,models[0]['id'],service.split('/')[-1],sandbox)
        original=api.request(ap)
        body['avatar']=original.get('avatar','')
        # Omitted optional settings must reset to the server default during a rollback.
        other={k:v for k,v in original['config'].items() if k not in OPTIONS}
        body['config']={**other,**body['config']}
        api.request(ap,body,'PUT')
    else:
        patch={k:target[k] for k in ('name','description') if target[k]!=old[k]}
        if desired['prompt.md']!=live['prompt.md']:
            patch['system_prompt']=desired['prompt.md']
        if target['model']!=old['model']:
            patch['model_id']=models[0]['id']
        if patch:
            api.request(ap,patch,'PATCH')
    require(capture(api,refs)==desired,'恢复后出现差异，请检查版本与站点配置')
