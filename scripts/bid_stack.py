"""Optional manager-only upload worker reusing the pinned DocReader runtime."""
from pathlib import Path
import hashlib
import json
import os
import re
from instance import ROOT,HOME,save


def enabled():
    return (HOME/'bid-jobs/settings.json').is_file()


def attach(data,image):
    if not enabled():
        data['services'].pop('wk-bid',None)
        return
    jobs=HOME/'bid-jobs'
    settings=json.loads((jobs/'settings.json').read_text())
    kb=settings['kb']
    if not re.fullmatch(r'[a-f0-9-]{36}',kb) or not re.fullmatch(r'deepseek-[\w.-]+',settings['model']):
        raise ValueError('核对历史投标库 ID 与 DeepSeek 模型名称')
    exports=HOME/'bid-exports'
    for folder in (jobs,exports):
        if json.loads((folder/'index.json').read_text())['kb']!=kb:raise ValueError('原文清单未对应入库目录')
    backend=ROOT/'extensions/weknora/bids'
    libs=['bid_sections.py','bid_library.py']
    files=sorted(backend.glob('*.py'))+[ROOT/'scripts'/x for x in libs]
    stamp=hashlib.sha256(b''.join(p.read_bytes() for p in files)).hexdigest()
    proxy=next((line.partition('=')[2].strip('"') for line in (HOME/'weknora/.env').read_text().splitlines()
                if line.startswith('HTTPS_PROXY=')),'')
    # No site passwords, Docker socket or database credentials in the worker.
    save(jobs/'model.key',(HOME/'config/deepseek.key').read_bytes(),0o600,1000)
    data['services']['wk-procure'].setdefault('environment',[])
    env=data['services']['wk-procure']['environment']
    if isinstance(env,list):
        env[:]=[e for e in env if not e.startswith('SY_BID_KB=')]+['SY_BID_KB='+kb]
    else:env['SY_BID_KB']=kb
    data['services']['wk-bid']=dict(image=image,user='1000:0',working_dir='/worker',init=True,
        entrypoint=['/app/.venv/bin/python','-B','/worker/server.py'],restart='unless-stopped',
        environment={'BID_KB':kb,'BID_MODEL':settings['model'],'BID_MODEL_KEY':'/jobs/model.key',
                     'BID_PROXY':proxy,'PYTHONPATH':'/lib-bid','HOME':'/tmp','LANG':'C.UTF-8'},
        networks=['isolated'],read_only=True,cap_drop=['ALL'],security_opt=['no-new-privileges:true'],
        tmpfs=['/tmp:rw,nosuid,size=768m'],pids_limit=150,mem_limit='4g',cpus=2,
        labels={'io.senyuan.config-version':stamp},
        volumes=['../bid-jobs:/jobs','../bid-exports:/exports','../../extensions/weknora/bids:/worker:ro']+
                ['../../scripts/'+x+':/lib-bid/'+x+':ro' for x in libs],
        healthcheck={'test':['CMD','/app/.venv/bin/python','-c',
                             "import urllib.request;urllib.request.urlopen('http://127.0.0.1:9014/health',timeout=3)"],
                     'interval':'12s','timeout':'5s','retries':5,'start_period':'5s'})

