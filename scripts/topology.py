"""Adapt the pinned Frappe compose template to the existing single-host deployment."""
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

def image():
    from instance import project
    lock = json.loads((ROOT/'frameworks/versions.json').read_text())['frappe']
    return f"{project()}/frappe:source-{lock['version']}-{lock['revision'][:12]}"

def compact(raw):
    doc = yaml.safe_load(raw)
    services = doc['services']
    frontend = services['frontend']
    backend = services['backend']
    expected = {'websocket':['node','/home/frappe/frappe-bench/apps/frappe/socketio.js'],
                'queue-short':['bench','worker','--queue','short,default'],
                'queue-long':['bench','worker','--queue','long,default,short'],
                'scheduler':['bench','schedule']}
    for key, command in expected.items():
        service = services.pop(key)
        if service['image'] != frontend['image'] or service['command'] != command:
            raise ValueError(f"请复核 {key} 与分组启动命令")
    from instance import names,project
    network,login,_=names()
    doc['name'] = project()
    doc['networks']['sy-login']['name'] = login
    doc['networks']['frappe-net'] = {'name':network,'external':True}
    cache = services.pop('redis-cache')
    redis = services['redis-queue']
    if cache['image'] != redis['image']:
        raise ValueError('两个 Redis 版本不一致')
    for s in services.values():
        networks = s.setdefault('networks', {})
        networks['frappe-net'] = networks.pop('default', {}) or {}
    redis['networks']['frappe-net']['aliases'] = ['redis-cache']
    redis.update(user='redis',init=True,command=['sh','/opt/sy/redis.sh'],stop_grace_period='45s')
    redis['volumes'] = [*redis['volumes'],'../../docker/frappe/redis.sh:/opt/sy/redis.sh:ro']
    redis['healthcheck'] = dict(test=['CMD-SHELL','redis-cli ping | grep -qx PONG && redis-cli -p 6380 ping | grep -qx PONG'],interval='5s',timeout='4s',retries=12)
    backend['depends_on'] = {k:v for k,v in backend['depends_on'].items() if k!='redis-cache'}
    frontend['depends_on'].pop('websocket')
    frontend['environment']['SOCKETIO'] = '127.0.0.1:9000'
    frontend['networks']['frappe-net']['aliases'] = ['websocket']
    frontend['volumes'] = [*frontend['volumes'],'../../docker/group.py:/opt/sy/group.py:ro']
    frontend.update(init=True,stop_grace_period='45s',command=['env/bin/python','-B','/opt/sy/group.py','frappe'])
    frontend['healthcheck']['test'][-1] += ";import socket;socket.create_connection(('127.0.0.1',9000),timeout=3).close()"
    backend['image'] = frontend['image'] = image()
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
