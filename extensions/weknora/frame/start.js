// On the root OAuth landing page only. Native top-level login is untouched.
(function(){
  const parentOrigin='__FRAPPE_ORIGIN__';
  const inFrame=parent!==self;
  function launch(){
    const mod=document.querySelector('script[data-sy-main]');
    const node=document.createElement('script');
    node.type='module';node.src=mod.dataset.syMain;node.crossOrigin='anonymous';
    document.head.append(node);
  }
  if(!inFrame){document.addEventListener('DOMContentLoaded',()=>window.syPortalStart(launch),{once:true});return;}
  const params=new URLSearchParams(location.hash.slice(1));
  history.replaceState(null,'','/');
  const vault='sy.wk.pending';
  const post=(type,details={})=>parent.postMessage({source:'sy-weknora',type,...details},parentOrigin);
  const memory=new Map();
  const storage={getItem:k=>memory.has(k)?memory.get(k):null,setItem:(k,v)=>memory.set(k,String(v)),removeItem:k=>memory.delete(k),clear:()=>memory.clear(),key:i=>Array.from(memory.keys())[i]||null,get length(){return memory.size}};
  Object.defineProperty(window,'localStorage',{value:storage,configurable:false});
  const fail=message=>{sessionStorage.removeItem(vault);post('error',{message})};
  async function boot(identity, mcpActive){
    const cfg=await fetch('/sy-frame/settings.json',{cache:'no-store'}).then(r=>r.json());
    let d;
    if(params.has('oidc_result')){
      const b=params.get('oidc_result').replace(/-/g,'+').replace(/_/g,'/');
      d=JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(b),c=>c.charCodeAt(0))));
      sessionStorage.removeItem(vault);
    }else if(params.get('mcp_oauth_result')==='success'){
      d=JSON.parse(sessionStorage.getItem(vault)||'null');
      sessionStorage.removeItem(vault);
      if(!d||Date.now()>d.expire)return fail('授权已过期，请重试。');
    }else return fail('单点登录未完成，请核对采购员角色后重试。');
    if(!d.token||d.user.email.toLowerCase()!==identity)return fail('采购账号已变化，请刷新工作台。');
    const api=async (path,body)=>{
      const r=await fetch('/api/v1/'+path,{headers:{Authorization:'Bearer '+d.token,'Content-Type':'application/json','X-Tenant-ID':String(cfg.tenant)},method:body?'POST':'GET',body:body&&JSON.stringify(body)});
      if(!r.ok)throw Error(String(r.status));
      const data=await r.json();return data.data||data;
    };
    if(!d.memberships?.some(x=>Number(x.tenant_id)===cfg.tenant)){
      if(!sessionStorage.getItem('sy.retry')){
        sessionStorage.setItem('sy.retry','1');
        setTimeout(()=>location.replace('/api/v1/auth/oidc/start'),3500);
        return;
      }
      sessionStorage.removeItem('sy.retry');
      return fail('采购工作区权限尚未同步，请稍后重试。');
    }
    sessionStorage.removeItem('sy.retry');
    const me=await api('auth/me');
    if(me.user.email.toLowerCase()!==identity)return fail('当前账号与工作台不一致。');
    const m=cfg.service+'/oauth/';
    const status=await api(m+'status');
    if(!status.authorized || (mcpActive===false && !params.has('mcp_oauth_result'))){
      if(params.has('mcp_oauth_result'))return fail('采购工具授权失败，请重试。');
      const x=await api(m+'authorize-url',{redirect_uri:location.origin+'/api/v1/mcp-oauth/callback'});
      const url=new URL(x.authorization_url);
      if(url.origin!==parentOrigin||url.pathname!=='/api/method/frappe.integrations.oauth2.authorize')throw Error('invalid destination');
      sessionStorage.setItem(vault,JSON.stringify({...d,expire:Date.now()+90000}));
      location.replace(url.href);return;
    }
    // OAuth metadata snapshots are per principal. Replace previous tool schemas on first use.
    const stamp='sy.tools.v2.'+cfg.service+'.'+me.user.id;
    if(!sessionStorage.getItem(stamp)){
      await api(cfg.service+'/metadata/refresh',{});
      sessionStorage.setItem(stamp,'1');
    }
    await api('agents/'+cfg.agent);
    window.addEventListener('message',async e=>{
      if(e.source!==parent||e.origin!==parentOrigin||e.data?.source!=='sy-frappe'||e.data.type!=='signout')return;
      try{
        await fetch('/api/v1/auth/logout',{method:'POST',keepalive:true,
          headers:{Authorization:'Bearer '+(storage.getItem('weknora_token')||d.token),'X-Tenant-ID':String(cfg.tenant),
                   'Content-Type':'application/json'},body:'{}'});
      } finally {
        storage.clear();sessionStorage.removeItem(vault);sessionStorage.removeItem(stamp);post('signed-out');
      }
    });
    const seed={weknora_user:me.user,weknora_memberships:me.memberships,weknora_tenant:me.tenant||d.tenant,
       WeKnora_settings:{selectedAgentId:cfg.agent,isAgentEnabled:true,selectedAgentSourceTenantId:null}};
    for(const [key,value] of Object.entries(seed))storage.setItem(key,JSON.stringify(value));
    storage.setItem('weknora_selected_tenant_id',cfg.tenant);
    storage.setItem('weknora_token',d.token);
    if(d.refresh_token)storage.setItem('weknora_refresh_token',d.refresh_token);
    storage.setItem('WeKnora_locale','zh-CN');
    storage.setItem('weknora:contextual-guide-chat:v1','1');
    storage.setItem('weknora:new-user-guide-done:v1','1');storage.setItem('weknora:assistant-entry-guide-done:v0.9.0','1');
    document.documentElement.classList.add('sy-inline');
    const link=document.createElement('link');link.rel='stylesheet';link.href='/sy-frame/layout.css';document.head.append(link);
    history.replaceState(history.state,'','/platform/creatChat');
    const approval=document.createElement('script');
    approval.src='/sy-frame/review.js';
    document.head.appendChild(approval);
    launch();
    let count=0;
    const check=setInterval(()=>{
      if(document.querySelector('.platform-route-outlet [contenteditable=true],.platform-route-outlet textarea')){
        clearInterval(check);post('ready');
      } else if(++count>120){clearInterval(check);fail('对话加载超时，请重试。');}
    },200);
  }
  document.addEventListener('DOMContentLoaded',()=>{
    function receive(e){
      if(e.source!==parent||e.origin!==parentOrigin||e.data?.source!=='sy-frappe')return;
      removeEventListener('message',receive);
      boot(e.data.email, e.data.mcpActive).catch(()=>fail('登录或个人工具授权失败，请重新打开助手。'));
    }
    addEventListener('message',receive);post('identify');
  },{once:true});
})();
