"""Install only the bid reader in a separate, offline WeKnora Office sandbox."""
from pathlib import Path
import json
import subprocess
import sys
from agent_sync import api_client
from agent_remote import install, catalog, bundle
from instance import HOME, ROOT, save
from wk_stack import tags, command

AGENT='森远投标助手'
SKILL='sy-tender-review'
BOX='森远投标审读（Word 离线）'
IMAGE='sy-local/tender-office:v1'
DIR=ROOT/'agents/tender'
STATE=HOME/'tender'
GATE=ROOT/'extensions/weknora/guard/gate.py'
LIVE=HOME/'weknora/procurement/guard/gate.py'


def prepare():
    # Only the pinned DocReader dependency image is used. No build context, site data or network.
    base=tags()['docreader']
    subprocess.run(['docker','image','inspect',base],check=True,stdout=subprocess.DEVNULL)
    recipe=f"""FROM {base}
USER 0
WORKDIR /workspace
ENV HOME=/tmp
RUN mkdir -p /workspace/input /workspace/output /opt/weknora/tenant/skills && \\
    /app/.venv/bin/python -c "import lxml.etree" && soffice --version
HEALTHCHECK NONE
ENTRYPOINT []
CMD ["/bin/sh"]
"""
    subprocess.run(['docker','build','--network=none','--pull=false','-t',IMAGE,'-'],
                   input=recipe,text=True,check=True)
    if LIVE.read_bytes()!=GATE.read_bytes():
        if IMAGE.encode() not in GATE.read_bytes():
            raise ValueError('投标沙箱镜像未列入项目离线网关')
        save(LIVE,GATE.read_bytes(),0o644)
        subprocess.run([*command(),'restart','wk-skill-gate'],check=True)


def main(update=False):
    api=api_client()
    STATE.mkdir(mode=0o700,exist_ok=True)
    def upsert(key,route,name,payload):
        loc=STATE/key
        if not loc.exists():
            if any(x['name']==name for x in api.request(route)):
                raise ValueError('发现同名资源，请核对工作区和部署记录')
            item=api.request(route,dict(name=name,**payload))
            save(loc,item['id'])
        uid=loc.read_text().strip()
        if api.request(route+'/'+uid)['name']!=name:
            raise ValueError('本机记录与 WeKnora 名称不同，停止更新')
        return uid
    cfg=dict(sandbox_type='docker',network={'deny_egress_by_default':True},docker=dict(
        host='unix:///run/wkgate/docker.sock',image=IMAGE,cpu_limit=1,memory_limit_mb=1024,
        pids_limit=128,network_mode='none'))
    sandbox=upsert('word-sandbox','sandbox-configs',BOX,{'config':cfg})
    info=api.request('sandbox-configs/'+sandbox)['config']['docker']
    if info.get('network_mode')!='none' or info.get('image')!=IMAGE:
        raise ValueError('投标沙箱网络或镜像有变动')
    files={str(p.relative_to(DIR)):p.read_text() for p in (DIR/'skills'/SKILL).rglob('*') if p.suffix in ('.py','.md')}
    old=catalog(api,sandbox)[1].get(SKILL)
    if old and bundle(api,old)!=files and (not update or not (STATE/'installed').exists()):
        raise ValueError('后台和本机技能包不同，请先核对两端版本再显式更新')
    install(api,sandbox,files,expected={SKILL:True})
    status=catalog(api,sandbox)[0][SKILL]
    print(SKILL,status['status'],flush=True)
    save(STATE/'installed',status['bundle_sha256'])
    model=next(x['id'] for x in api.request('models') if x['name']=='deepseek-flash' and x['type']=='KnowledgeQA')
    conf=json.loads((DIR/'agent.json').read_text())
    conf.update(model_id=model,system_prompt=(DIR/'prompt.md').read_text(),selected_skills=[SKILL],sandbox_config_id=sandbox)
    desc='上传招标或磋商 Word。由模型逐页审读并选择原节，简报在对话中，原文节选下载为 Word。外部模型仅限获准资料。'
    data=dict(config=conf,description=desc,runnable_by_viewer=False)
    aid=upsert('agent','agents',AGENT,data)
    route='agents/'+aid
    live=api.request(route)
    if '--update-agent' in sys.argv:
        allowed={sandbox}
        if (STATE/'sandbox').exists():allowed.add((STATE/'sandbox').read_text().strip())
        c=live['config']
        if c.get('sandbox_config_id') not in allowed or c.get('selected_skills')!=[SKILL] or c.get('model_id')!=model:
            raise ValueError('原助手绑定已变动，请核对模型和技能')
        new={**c,**{k:conf[k] for k in ['system_prompt','sandbox_config_id','max_iterations']}}
        api.request(route,dict(name=AGENT,description=desc,avatar=live.get('avatar',''),config=new),'PUT')
        live=api.request(route)
    if live['config']['selected_skills']!=[SKILL] or live['config']['sandbox_config_id']!=sandbox:
        raise ValueError('后台绑定已变化，请核对投标助手配置')
    print(AGENT,'Word 沙箱已绑定')


if __name__=='__main__':
    if '--prepare' in sys.argv:prepare()
    else:main('--update-skill' in sys.argv)

