"""Configure a freshly created workspace through KnowWork's authenticated API."""
import http.cookiejar
import io
import json
import secrets
import urllib.error
import urllib.request
import zipfile
from urllib.parse import urlsplit

from installer import CONFIG, KW, PRIVATE, ROOT, SSO, info, only_new, read, save, site


class LocalOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


class Client:
    def __init__(self):
        self.origin=info()['knowwork']
        self.host=urlsplit(self.origin).netloc
        self.base='http://127.0.0.1:'+str(urlsplit(self.origin).port)+'/api/'
        self.http=urllib.request.build_opener(urllib.request.ProxyHandler({}),
                      urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),LocalOnly())

    def __call__(self,path,data=None,method=None):
        raw=isinstance(data,bytes)
        content=data if raw or data is None else json.dumps(data).encode()
        headers={'Content-Type':'application/zip' if raw else 'application/json',
                 'Origin':self.origin,'Host':self.host,'Referer':self.origin+'/'}
        req=urllib.request.Request(self.base+path,data=content,headers=headers,method=method)
        try:
            with self.http.open(req,timeout=90) as resp:
                return json.loads(resp.read() or 'null')
        except urllib.error.HTTPError as e:
            # Never log the response body, model key, password, provider secret or login cookies.
            category=path.split('/')[2] if path.startswith('workspaces/') else path.split('/')[-1]
            raise ValueError(f'KnowWork 初始化 {category} 失败，HTTP {e.code}') from None


def account(api):
    path=KW/'admin.json'
    data=read(path)
    if not api('setup')['initialized']:
        reply=api('setup',{k:data[k] for k in ('email','password','name')})
        data.update(reply)
        save(path,data)
    api('auth/login',dict(email=data['email'],password=data['password']))
    if not data.get('workspace_id'):
        entries=api('workspaces')
        if isinstance(entries,dict):
            entries=entries.get('items',entries.get('workspaces',[]))
        if len(entries)!=1: raise ValueError('无法唯一确定初始化工作区')
        data['workspace_id']=entries[0]['id']
        save(path,data)
    return data


def models(api,d):
    if not d['DEEPSEEK_API_KEY']:
        print('未提供模型密钥，外部推理未启用。',flush=True)
        return
    providers=api('system/model-providers')
    provider=providers[0] if providers else api('system/model-providers',dict(
        name='DeepSeek 官方',base_url='https://api.deepseek.com/v1',api_key=d['DEEPSEEK_API_KEY']))
    if not provider.get('api_key_configured'):raise ValueError('模型密钥未保存')
    if not api('system/models'):
        api('system/models',dict(provider_id=provider['id'],alias='default',name=d['SY_MODEL'],
                                 context_length=131072,thinking='off'))


def channel(api,ws):
    path=KW/'channel.json'
    if not path.exists():
        items=api(ws+'channels')['items']
        if len(items)>1: raise ValueError('新工作区出现多条渠道，停止自动选择')
        item=items[0] if items else api(ws+'channels',dict(name='森远采购助手',platform='web',audience='member',
            settings={'answer_mode':'agent','auto_create':True},web=dict(title='森远采购助手',
            origins=[info()['frappe']],color='#326aea',greeting='可以查询采购进度、导入计划或根据计划生成台账。',
            starters=['今天新增的台账','还未生成台账的采购需求'])))
        if item['audience']!='member' or not item['enabled']:raise ValueError('必须使用已启用的成员渠道')
        save(path,api(ws+'channels/'+item['id']+'/web-secret',{}))
    data=read(path)
    item=data['channel']
    key=item['web']['web_key']
    only_new(PRIVATE/'sy-assistant.json',dict(secret=data['secret'],key=key,salt=secrets.token_hex(24)),0o600,1000)
    return {'channel':item['id'],'web_key':key}


def sso(api,admin):
    path=SSO/'provider.json'
    only_new(path,dict(secret=secrets.token_urlsafe(40),admin=admin['email']))
    cfg=read(path)
    host='https://sy-frappe-auth:8443'
    settings=dict(authorize_url=host+'/authorize',token_url=host+'/token',userinfo_url=host+'/userinfo',
                  client_id=cfg.get('client','pending'),scopes=['sy_knowwork_login'],token_auth='post',pkce=True,
                  userinfo_token='header',subject_path='message.sub',name_path='message.name',email_path='message.email',email_trusted=True)
    providers='system/login-providers'
    if not cfg.get('provider'):
        result=api(providers,dict(name='森远采购工作台',kind='oauth2',enabled=False,signup='known_only',
                                  config=settings,client_secret=cfg['secret']))
        cfg.update(provider=result['id'],callback=result['callback_url'])
        save(path,cfg)
    if cfg['callback']!=info()['knowwork']+'/api/auth/sso/'+cfg['provider']+'/callback':
        raise ValueError('单点登录回调地址与当前站点不符')
    cfg.update(site('client',secret=cfg['secret'],callback=cfg['callback']))
    save(path,cfg)
    save(PRIVATE/'kw-admin-binding.json',{k:cfg[k] for k in ('client','admin','provider')},0o600,1000)
    settings['client_id']=cfg['client']
    result=api(providers+'/'+cfg['provider'],dict(enabled=True,signup='known_only',config=settings,
                                                 client_secret=cfg['secret']),method='PATCH')
    if not result['enabled']:raise ValueError('登录提供方未启用')
    return dict(client=cfg['client'],sso_provider=cfg['provider'],oauth_callback=cfg['callback'])


def mcp(api,ws):
    path=ws+'mcp-servers'
    cfg=read(CONFIG)
    servers=[s for s in api(path) if s['name']=='syfrappe']
    if not servers:
        token=secrets.token_hex(32)
        site('discovery',token=token,enable=True)
        try:
            server=api(path,dict(name='syfrappe',title='森远采购',url=cfg['mcp_url'],auth='user_token',
                 tokenConfig={'header':'X-Sy-Member','prefix':''},token=token,toolLoading='eager'))
        finally:
            site('discovery',token=token,enable=False)
    else:
        server=servers[0]
    endpoint=path+'/'+server['id']
    if server['auth']!='user_token' or server['url']!=cfg['mcp_url'] or server['tokenConfig']['header']!='X-Sy-Member':
        raise ValueError('采购 MCP 服务配置冲突')
    for tool in server['tools']:
        policy='allow' if tool['rawName']=='call_method' else 'block'
        if tool['policy']!=policy or policy=='allow' and tool['group']!='read':
            patch={'policy':policy}
            if policy=='allow':patch.update(group='read')
            api(endpoint+'/tools/'+tool['name'],patch,method='PATCH')
    server=api(endpoint)
    if not server['enabled'] or [t['rawName'] for t in server['tools'] if t['policy']!='block']!=['call_method']:
        raise ValueError('MCP 工具清单不符合采购授权范围')
    return server['id']


def skills(api,ws):
    path=ws+'skills'
    current={s['name']:s for s in api(path)['skills']}
    for name in ('sy-query','sy-import','sy-generate'):
        item=current.get(name)
        if not item:
            data=io.BytesIO()
            with zipfile.ZipFile(data,'w',zipfile.ZIP_DEFLATED) as z:
                z.write(ROOT/'skills'/name/'SKILL.md','SKILL.md')
            item=api(path,data.getvalue())
        endpoint=path+'/'+item['id']
        if not item.get('publishedVersion'):
            api(endpoint+'/publish',{})
        if not item.get('enabled'):
            api(endpoint+'/enable',{})
    active={s['name'] for s in api(path)['skills'] if s['enabled'] and s['publishedVersion'] and not s.get('inactive')}
    if not {'sy-query','sy-import','sy-generate'}<=active:raise ValueError('采购技能未完整启用')


def provision(d):
    print('初始化成员渠道、管理员单点登录、MCP 和三项采购技能',flush=True)
    api=Client()
    admin=account(api)
    try:
        ws='workspaces/'+admin['workspace_id']+'/'
        models(api,d)
        cfg=read(CONFIG)
        cfg.update(workspace=admin['workspace_id'])
        cfg.update(channel(api,ws))
        cfg.update(sso(api,admin))
        cfg.update(server=mcp(api,ws))
        save(CONFIG,cfg)
        skills(api,ws)
    finally:
        api('auth/logout',{})
