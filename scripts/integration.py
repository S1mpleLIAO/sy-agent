"""Generate the non-secret Frappe integration file and the restricted Python extension mapping."""
import json, re, sys, os
from pathlib import Path as P
from urllib.parse import urlsplit
def read(path):
    data=json.loads(P(path).read_text())
    for k in ('frappe','weknora' if 'weknora' in data else 'knowwork'):
        u=urlsplit(data[k])
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.path or u.query or u.fragment or not re.fullmatch(r'[a-zA-Z0-9.-]+',u.hostname):raise ValueError(k)
        _=u.port
    if not (type(data['upload_mb'])==int and 1<=data['upload_mb']<=10 and type(data['assistant'])==bool):raise ValueError('upload/assistant')
    if 'weknora' in data:return data
    if not data['mcp_url'].startswith('https://') or not data['mcp_url'].endswith('/api/v2/mcp'):raise ValueError('MCP URL')
    for key in ('workspace','channel','server','web_key','sso_provider','client'):
        if not re.fullmatch(r'[-~\w.]+',data[key]):raise ValueError(key)
    if data['oauth_callback']!=data['knowwork']+'/api/auth/sso/'+data['sso_provider']+'/callback':raise ValueError('callback')
    from ipaddress import IPv4Address
    IPv4Address(data['client_ip'])
    if type(data['sandbox'])!=bool or data['sandbox_internet'] is not False or data['plugin_trial'] not in ('docker','off'):raise ValueError('sandbox or plugin_trial')
    return data
def render(path,target):
    data=read(path)
    target.mkdir(exist_ok=True,parents=True)
    keys=('frappe','weknora','assistant','upload_mb') if 'weknora' in data else (
        'frappe','knowwork','web_key','assistant','upload_mb','client')
    out={key:data[key] for key in keys}
    proxy=os.environ.get("SY_HTTPS_PROXY", "")
    if proxy:
        u=urlsplit(proxy)
        if u.scheme not in ("http","https") or not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ValueError("SY_HTTPS_PROXY")
        out["https_proxy"]=proxy
    (target/'sy-settings.json').write_text(json.dumps(out,indent=2))
    (target/'sy-settings.json').chmod(0o600)
    if 'weknora' in data:return
    mapping={key:data[key] for key in ('workspace','channel','server')}
    (target/'targets.json').write_text(json.dumps(dict(mapping,url=data['mcp_url']),indent=2))
    (target/'targets.json').chmod(0o644)
    print('PASS generated Frappe settings and extension mapping')
if __name__=='__main__':render(P(sys.argv[1]),P(sys.argv[2]))
