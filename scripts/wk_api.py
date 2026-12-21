"""First owner setup and real Frappe login. Do not persist browser tokens."""
import base64
import json
import subprocess
from urllib.parse import parse_qs,urlsplit,urljoin

import requests

from instance import HOME, info, save
from wk_install import ADMIN, start, render
import wk_stack as wk

def session():
    s=requests.Session()
    s.trust_env=False
    return s

class API:
    def __init__(self,origin):
        self.origin=origin
        self.base=origin+'/api/v1/'
        self.token=None
        self.site_cookies=None

    def request(self,path,body=None,method=None,**kwargs):
        method=method or ('POST' if body is not None or 'files' in kwargs else 'GET')
        headers={'Authorization':'Bearer '+self.token} if self.token else {}
        response=session().request(method,self.base+path,json=body,headers=headers,timeout=120,
                                   allow_redirects=False,cookies=self.site_cookies,**kwargs)
        if not response.ok or response.is_redirect:
            raise ValueError(f'WeKnora {method} {path} 错误 {response.status_code}')
        data=response.json() if response.content else {}
        return data.get('data',data) if isinstance(data,dict) else data

    def owner(self,register=False):
        email,password=(ADMIN/'login.txt').read_text().splitlines()[:2]
        args=dict(email=email,password=password)
        if register:
            try:
                self.request('auth/register',dict(args,username='sy-owner'))
            except ValueError:
                # Interrupted after registration? Only the original credentials may resume.
                self.request('auth/login',args)
        auth=self.request('auth/login',args)
        self.token=auth['token']
        if int(auth['user']['tenant_id'])!=10000:
            raise ValueError('采购工作区与角色映射不一致')
        return self

def initialize(d,clients):
    ready=ADMIN/'owner-created'
    if not ready.exists():
        render(d,clients,bootstrap=True)
        # Registration is never exposed on the published frontend port.
        start('wk-procure','wk-skill-gate','app')
        cid=subprocess.check_output([*wk.command(),'ps','-q','app'],text=True).strip()
        ip=subprocess.check_output(['docker','inspect','-f','{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}',cid],text=True).strip()
        API('http://'+ip+':8080').owner(register=True)
        save(ready,'ok\n')
    render(d,clients)
    start()
    api=API(info()['weknora'])
    config=api.request('auth/config')
    if config.get('registration_mode') in ('self_serve',None):
        raise ValueError('公开注册仍开启')
    return api.owner()

def redirect(s,url):
    allowed={info()['frappe'],info()['weknora']}
    for _ in range(9):
        u=urlsplit(url)
        if u.scheme+'://'+u.netloc not in allowed:raise ValueError('登录重定向地址异常')
        if u.fragment:
            return parse_qs(u.fragment)
        r=s.get(url,allow_redirects=False,timeout=30)
        if not r.is_redirect:raise ValueError('登录跳转失败 '+u.path+' '+str(r.status_code))
        url=urljoin(url,r.headers['Location'])
    raise ValueError('登录重定向次数过多')

def authorize(service,username='Administrator',password=None):
    m=info()
    s=session()
    r=s.post(m['frappe']+'/api/method/login',data=dict(usr=username,
        pwd=password or (HOME/'frappe/secrets/administrator').read_text().strip()),timeout=25)
    if not r.ok:raise ValueError('Frappe 认证失败')
    api=API(m['weknora'])
    result=redirect(s,api.base+'auth/oidc/start')
    if 'oidc_result' not in result:raise ValueError('单点登录回调失败')
    auth=json.loads(base64.urlsafe_b64decode(result['oidc_result'][0]+'==='))
    api.token=auth['token']
    api.site_cookies=s.cookies
    if not any(int(x['tenant_id'])==10000 for x in auth.get('memberships',[])):
        raise ValueError('账号没有采购工作区权限')
    path=service+'/oauth/'
    if not api.request(path+'status')['authorized']:
        link=api.request(path+'authorize-url',dict(redirect_uri=api.base+'mcp-oauth/callback'))
        redirect(s,link['authorization_url'])
    if not api.request(path+'status')['authorized']:raise ValueError('个人 MCP 授权未生效')
    return api
