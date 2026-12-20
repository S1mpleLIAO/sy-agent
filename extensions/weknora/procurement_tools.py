"""Expose named tools only. Treat every model argument and attachment as untrusted."""
import base64, json, re, sys
import psycopg2
from pathlib import Path

def obj(**props):
    return dict(type='object',properties={k:dict(type=t) for k,t in props.items()},additionalProperties=False)

def tool(name,description,schema,required=()):
    schema['required']=list(required)
    write=name.startswith('confirm_')
    return dict(name=name,description=description,inputSchema=schema,annotations=dict(
        title=description.split('。')[0],readOnlyHint=not write,destructiveHint=write,idempotentHint=False,openWorldHint=False))

def seq(item):
    return dict(type='array',items=item)

q=obj(scope='string',filters='object',by='string',start='string',end='string',group='string',mode='string',
    page='integer',limit='integer',show='array',extension='object',keyword='string',include_cancel='boolean')
q['properties']['scope']['enum']=['plan','ledger','fields']
imp=obj(show_all='boolean')
imp['properties']['filenames']=seq(dict(type='string'))
imp['properties']['selections']=seq(obj(filename='string',sheet='string',src='string'))
choice=obj(n='integer',vendor='string',link='string',reviewed='boolean',separate='boolean',reason='string',
           over='boolean',close='boolean',extension='object')
choice['properties']['split']=seq(obj(vendor='string',qty='string'))
plan=obj(no='string',add_supplier='boolean')
plan['properties'].update(numbers=seq(dict(type='integer')),choices=seq(choice))
led=obj(operation='string',revision='string')
led['properties']['operation']['enum']=['replace','all','add','remove','assign','inspect','resume']
led['properties']['plans']=seq(plan)
tools=[
    tool('query_procurement','查询采购计划 plan、台账 ledger 或 fields 字段。filters.no 是计划编号。只读。',q,['scope']),
    tool('preview_import','核验当前用户刚上传的计划 Excel。filenames 为完整文件名数组。缺工作表或出处时向用户询问，selections 传 filename、sheet 工作表、src 出处。返回待确认摘要和凭据。',imp,['filenames']),
    tool('confirm_import','确认导入采购计划。必须逐字传入预览的 review、ticket，用户批准后才导入。',obj(review='string',ticket='string'),['review','ticket']),
    tool('preview_ledger','草稿：首次指定行用 operation=replace 和 plans:[{no,numbers:[1],choices:[{n:1,vendor:厂名}]}]。仅明确全部用 all 且不传 numbers。后续必须传最新 revision，追加 add，移除 remove，只换厂 assign。inspect 只读草稿，resume 重新预览原分配，二者不传 plans。新增厂须在计划传 add_supplier=true。',led,['operation']),
    tool('confirm_ledger','确认生成或关联采购台账。必须逐字传入预览的 review、ticket，用户批准后才写入。',obj(review='string',ticket='string'),['review','ticket'])]

def rows(sql,params):
    db=psycopg2.connect(host='postgres',dbname='WeKnora',user='sy_wk_reader',connect_timeout=3)
    try:
        with db.cursor() as cur:
            cur.execute(sql,params)
            return cur.fetchall()
    finally:
        db.close()

def excel(email,filename,thread):
    matches=rows('SELECT DISTINCT physical_path FROM procurement.files WHERE email=%s AND file_name=%s AND session_id=%s',(email,filename,thread))
    if len(matches)!=1:
        raise ValueError('未找到本人最近45分钟内唯一的同名附件，请核对文件名，重名时请改名上传')
    path=matches[0][0].split('local://')[-1].lstrip('/')
    root=Path('/data/files/10000')
    f=(root.parent/path).resolve()
    if not f.is_relative_to(root) or not f.is_file() or f.stat().st_size>10*1024**2:
        raise ValueError('原件路径或大小不符合要求')
    return dict(filename=filename,filedata=base64.b64encode(f.read_bytes()).decode())

def dispatch(x,bearer,ret,forward):
    if not bearer.startswith('Bearer '):return ret({},401)
    def send(data,error=False):
        return ret({'jsonrpc':'2.0','id':x.get('id'),('error' if error else 'result'):data})
    def invoke(action,data):
        body=dict(jsonrpc='2.0',id=1,method='tools/call',params=dict(name='call_method',arguments=dict(
             method='senyuan.weknora.invoke',args=dict(action=action,data=json.dumps(data,ensure_ascii=False)))))
        r=forward('/api/v2/mcp',body,bearer)
        if not r.ok:
            print('Frappe',r.status_code,action,flush=True)
            raise PermissionError
        response=r.json()
        result=response.get('result',{})
        if response.get('error') or result.get('isError'):
            msg=str(response.get('error') or result.get('content'))
            print(action,'RPC failure',re.sub(r'[^一-龥 ]','',msg)[:80],flush=True)
            raise ValueError('业务校验未通过。'+re.sub(r'[^一-龥，。 ]','',msg)[:90])
        val=json.loads(result['content'][0]['text'])
        return val.get('result',val) if isinstance(val,dict) else val
    method=x.get('method','')
    p=x.get('params') or {}
    if method=='initialize':
        try:invoke('who',{})
        except Exception as e:
            print('MCP auth',type(e).__name__,flush=True)
            return ret({},401)
        return send(dict(protocolVersion=p.get('protocolVersion','2025-03-26'),capabilities={'tools':{}},serverInfo=dict(name='sy-procurement',version='1.0')))
    if method.startswith('notifications/'):return ret(b'',202)
    if method=='ping':return send({})
    if method=='tools/list':return send(dict(tools=tools))
    if method in ('resources/list','prompts/list'):return send({method.split('/')[0]:[]})
    if method!='tools/call':return send(dict(code=-32601,message='Method not found'),True)
    name=p.get('name');args=p.get('arguments') or {}
    if name not in {t['name'] for t in tools}:return send(dict(code=-32602,message='Unknown tool'),True)
    def content(text,fail=False):
        return send(dict(isError=fail,content=[dict(type='text',text=text)]))
    try:
        email=invoke('who',{})['email']
        args=dict(args)
        context=args.pop('_sy_context',{}) or {}
        thread=context.get('session')
        if name!='query_procurement' and not (thread and context.get('message')):
            raise ValueError('请从本人采购会话操作')
        if name=='preview_import':
            names=args['filenames']
            if not isinstance(names,list) or not 0<len(names)<=10:raise ValueError('请选择1至10个文件')
            sel={s['filename']:s for s in args.get('selections',[])}
            if not set(sel)<=set(names):raise ValueError('工作表选择与文件名不一致')
            args=dict(files=[dict(excel(email,n,thread),sheet=sel.get(n,{}).get('sheet'),
                       selection=sel.get(n,{})) for n in names],show_all=args.get('show_all') is True)
        if name.startswith('confirm_'):
            allowed=rows('SELECT args FROM procurement.approved WHERE email=%s AND op=%s AND session_id=%s',(email,name,thread))
            if not any(row[0]==args for row in allowed):raise ValueError('没有找到本人对本次预览的单次批准，请重新预览并选择仅本次允许')
        if name!='query_procurement':
            args['_context']=context
        result=invoke(name,args)
        return content(json.dumps(result,ensure_ascii=False,default=str))
    except (ValueError,KeyError) as e:
        return content(str(e)[:160] if type(e)==ValueError else '请核对请求结构和参数',True)
    except Exception as e:
        print('failed',name,type(e).__name__,flush=True)
        return content('个人授权或采购服务不可用，请检查后重新预览',True)
