"""Render the new installation only. Private values never enter build contexts."""
import json
import os
import re
import secrets
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from instance import ROOT, HOME, info, project, names, save
from images import dependency, inspect, run
from topology import image
import wk_stack as wk

ADMIN=wk.WK/'admin'
SANDBOX='wechatopenai/weknora-sandbox:v0.9.1'
DIGEST='sha256:d4d564067b8b299ab2bac887fed0223d3ae1b1f9e303c4f3f114a29f5e64281f'

def prepare_images(services):
    for name in ('postgres','redis'):
        ref=services[name]['image']
        if inspect(ref) is None:run('docker','pull',ref)
    if inspect(SANDBOX) is None:
        ref='m.daocloud.io/docker.io/wechatopenai/weknora-sandbox@'+DIGEST
        if inspect(ref) is None:run('docker','pull',ref)
        run('docker','tag',ref,SANDBOX)
    if not any(x.endswith('@'+DIGEST) for x in inspect(SANDBOX)):
        raise ValueError('技能沙箱镜像与锁定摘要不符')

def env(path,values):
    if any('\n' in v or '\r' in v or '$' in v for v in values.values()):
        raise ValueError('环境配置含非法字符')
    save(path,''.join(k+'='+v+'\n' for k,v in values.items()))

def render(d,clients,bootstrap=False):
    m=info()
    web,url=m['frappe'],m['weknora']
    bridge='http://wk-procure:9001'
    cfg=yaml.safe_load((wk.BUILD/'compose.yaml.in').read_text())
    cfg['name']=names()[2]
    cfg['networks']['business']['name']=names()[0]
    services=cfg['services']
    prepare_images(services)
    services['frontend']['ports']=[urlsplit(url).netloc+':80']
    for key in ('wk-procure','wk-skill-gate'):
        services[key]['image']=image()
    gate=services['wk-skill-gate']
    gate['group_add']=[str(Path('/var/run/docker.sock').stat().st_gid)]
    gate['environment']={'SY_GATE_INSTANCE':m['id']}
    socket=ADMIN/'run'
    socket.mkdir(exist_ok=True,mode=0o700)
    os.chown(socket,1000,1000)
    secrets_path=ADMIN/'generated.json'
    if not secrets_path.exists():
        if (wk.WK/'.env').exists():raise ValueError('缺少原初始化密钥，禁止重新生成')
        save(secrets_path,{k:secrets.token_hex(16 if k=='SYSTEM_AES_KEY' else 32)
            for k in ('SYSTEM_AES_KEY','SYSTEM_SIGNING_KEY','JWT_SECRET','DB_PASSWORD','REDIS_PASSWORD','GRPC_AUTH_TOKEN','PGPASSWORD')})
    keys=json.loads(secrets_path.read_text())
    proxy=d['SY_PROXY']
    env(ADMIN/'proc.env',dict(WK_SY_KEY=clients['shared'],PGPASSWORD=keys.pop('PGPASSWORD'),
        SY_FRAPPE_ORIGIN=web,SY_EMBED_PROXY=proxy))
    allow=['wk-procure',d['SY_SERVER_IP'],'api.deepseek.com','api.siliconflow.cn','api.modelverse.cn',
           'api.dingtalk.com','oapi.dingtalk.com']
    if proxy:allow.append(urlsplit(proxy).hostname)
    env(wk.WK/'.env',dict(keys,WEKNORA_BOOTSTRAP_SYSTEM_ADMIN_EMAIL=d['WEKNORA_ADMIN_EMAIL'] if bootstrap else '',GIN_MODE='release',TZ='Asia/Shanghai',AUTO_MIGRATE='true',AUTO_RECOVER_DIRTY='false',
        APP_HOST='app',APP_PORT='8080',FRONTEND_PORT=d['SY_WEKNORA_PORT'],DOCREADER_ADDR='docreader:50051',
        DOCREADER_TRANSPORT='grpc',DB_DRIVER='postgres',DB_HOST='postgres',DB_PORT='5432',DB_USER='postgres',
        DB_NAME='WeKnora',STREAM_MANAGER_TYPE='redis',REDIS_ADDR='redis:6379',REDIS_DB='0',REDIS_PREFIX='stream:',
        STORAGE_TYPE='local',LOCAL_STORAGE_BASE_DIR='/data/files',RETRIEVE_DRIVER='postgres',OLLAMA_OPTIONAL='true',
        CONCURRENCY_POOL_SIZE='2',LOG_LEVEL='WARNING',DEFAULT_LOCALE='zh-CN',WEKNORA_LANGUAGE='zh-CN',
        FRONTEND_BASE_URL=url,DISABLE_REGISTRATION='false' if bootstrap else 'true',
        WEKNORA_AUTH_COMPLEX_PASSWORD_ENABLED='true',WEKNORA_TENANT_SELF_SERVICE_CREATION_ENABLED='false',
        WEKNORA_AUTH_DEFAULT_TENANT_MODE='create_personal' if bootstrap else 'tenantless',
        OLLAMA_BASE_URL='http://127.0.0.1:11434',OIDC_AUTH_ENABLE='true',OIDC_AUTH_PKCE_ENABLED='true',
        OIDC_AUTH_ISSUER_URL=web,OIDC_AUTH_AUTHORIZATION_ENDPOINT=web+'/api/method/frappe.integrations.oauth2.authorize',
        OIDC_AUTH_PROVIDER_DISPLAY_NAME='森远工作台',OIDC_AUTH_TOKEN_ENDPOINT=bridge+'/token',
        OIDC_AUTH_USER_INFO_ENDPOINT=bridge+'/userinfo',OIDC_AUTH_DISCOVERY_URL=bridge+'/metadata',
        OIDC_AUTH_CLIENT_ID=clients['openid'][0],OIDC_AUTH_CLIENT_SECRET=clients['openid'][1],OIDC_AUTH_SCOPES='openid',
        SSRF_WHITELIST=','.join(allow),HTTPS_PROXY=proxy,
        NO_PROXY='localhost,127.0.0.1,postgres,redis,docreader,wk-procure,'+d['SY_SERVER_IP']))
    save(wk.WK/'compose.yaml',yaml.safe_dump(cfg,sort_keys=False,width=420))
    wk.reconcile()

def start(*services):
    run(*wk.command(),'up','-d','--no-build','--pull','never','--wait','--wait-timeout','300',*services)

def watcher():
    if project()+'-backend-1' not in (wk.WK/'procurement/ops/members.py').read_text():
        raise ValueError('成员同步实例不匹配')
    name=project()+'-wk-members'
    folder=Path('/etc/systemd/system')
    if not re.fullmatch(r'/[a-zA-Z0-9_./-]+',str(ROOT)):
        raise ValueError('自动同步服务要求安装目录仅含英文、数字、点、下划线和短横线')
    for ext,body in {
        'service':f"""[Service]
Type=oneshot
WorkingDirectory={wk.WK}/procurement
UMask=0077
ExecStart=/usr/bin/python3 -B ops/members.py
TimeoutStartSec=90
NoNewPrivileges=true
""",
        'path':f"""[Path]
PathChanged={HOME}/frappe/state/sites/procurement.localhost/private/wk-members.changed
[Install]
WantedBy=multi-user.target
""",
        'timer':"""[Timer]
OnActiveSec=2min
OnUnitInactiveSec=5min
AccuracySec=10s
[Install]
WantedBy=timers.target
"""}.items():
        path=folder/(name+'.'+ext)
        text='# sy-agent '+info()['id']+'\n'+body
        if path.exists() and path.read_text()!=text:raise ValueError('成员同步服务名冲突')
        save(path,text,0o644)
    run('systemctl','enable','--no-reload','--now',name+'.path',name+'.timer')
    run('systemctl','start',name+'.service')
