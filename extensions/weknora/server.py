"""Internal, no public listener. No tokens logged."""
from urllib.parse import parse_qs
import requests, json,os
F=os.environ['SY_FRAPPE_ORIGIN']
G='http://wk-procure:9001'
def forward(path,data=None,bearer='',site=True):
    h={'Host':F.split('://',1)[1],'X-Frappe-Site-Name':'procurement.localhost','Accept':'application/json, text/event-stream'}
    if path=='/api/v2/mcp':h['X-Sy-WK']=os.environ['WK_SY_KEY']
    if bearer:h['Authorization']=bearer
    s=requests.Session();s.trust_env=False
    return s.request('POST' if data is not None else 'GET','http://backend:8000'+path,headers=h,timeout=45,allow_redirects=False,**({'json':data} if path=='/api/v2/mcp' else {'data':data}))
def app(env,start):
    def ret(result,code=200):
        payload=result if isinstance(result,bytes) else json.dumps(result,ensure_ascii=False).encode()
        start(str(code)+' '+('OK' if code<300 else 'Error'),[('Content-Type','application/json'),('Content-Length',str(len(payload))),('Cache-Control','no-store')])
        return [payload]
    path=env['PATH_INFO'];verb=env['REQUEST_METHOD']
    n=int(env.get('CONTENT_LENGTH') or '0')
    if n>1048576:return ret({},413)
    body=env['wsgi.input'].read(n)
    bearer=env.get('HTTP_AUTHORIZATION','')
    if path.startswith('/api/v1/sy-bid/'):
        import bid_reader
        return bid_reader.handle(env,start,ret)
    if path.startswith('/portal/'):
        from portal import handle
        return handle(env,ret)
    if path=='/health':return ret({'ok':True})
    modelverse = {
        '/modelverse/v1/embeddings': ('qwen3-embedding-8b', 'embeddings'),
        '/modelverse/v1/rerank': ('qwen3-reranker-8b', 'rerank'),
    }
    if path in modelverse and verb == 'POST':
        expected, endpoint = modelverse[path]
        try:
            data = json.loads(body)
        except ValueError:
            return ret({}, 400)
        if not bearer.startswith('Bearer ') or not isinstance(data, dict) or data.get('model') != expected:
            return ret({}, 403)
        try:
            r = requests.post('https://api.modelverse.cn/v1/' + endpoint, json=data,
                headers={'Authorization': bearer}, proxies={'https': os.environ.get('SY_EMBED_PROXY')},
                timeout=55, allow_redirects=False)
        except requests.RequestException:
            return ret({'error': '模型服务连接失败'}, 502)
        return ret(r.content, r.status_code)
    if path=='/siliconflow/v1/embeddings' and verb=='POST':
        if not bearer.startswith('Bearer ') or json.loads(body).get('model')!='BAAI/bge-m3':return ret({},403)
        r=requests.post('https://api.siliconflow.cn/v1/embeddings',data=body,
            headers={'Content-Type':'application/json','Authorization':bearer},
            proxies={'https':os.environ.get('SY_EMBED_PROXY')},timeout=60,allow_redirects=False)
        return ret(r.content,r.status_code)
    if path=='/metadata':
        r=forward('/.well-known/oauth-authorization-server')
        meta=r.json();meta['token_endpoint']=G+'/token';meta['authorization_endpoint']=F+'/api/method/frappe.integrations.oauth2.authorize'
        meta['issuer']=F
        return ret(meta)
    if path=='/token' and verb=='POST':
        d={k:v[0] for k,v in parse_qs(body.decode()).items()}
        if bearer.startswith('Basic '):
            import base64
            d['client_id'],d['client_secret']=base64.b64decode(bearer.split()[1]).decode().split(':',1)
        if d.get('grant_type') not in ['authorization_code','refresh_token']:return ret({},400)
        r=forward('/api/method/frappe.integrations.oauth2.get_token',d)
        return ret(r.content,r.status_code)
    if path=='/userinfo' and bearer.startswith('Bearer '):
        r=forward('/api/method/frappe.integrations.oauth2.openid_profile',None,bearer)
        if r.ok:
            from portal import reserved
            if reserved(r.json().get('email','')):return ret({},403)
        return ret(r.content,r.status_code)
    if path=='/mcp' and verb=='POST':
        from procurement_tools import dispatch
        return dispatch(json.loads(body),bearer,ret,forward)
    return ret({},404)
