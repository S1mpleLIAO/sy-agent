import { $, icon } from '../components/controls.js';
const login = document.querySelector('meta[name=sy-weknora]')?.content;
const origin = login && new URL(login).origin;
let pane, frame, mcpActive, mode = '', identity = '', timer, serial = 0;
function reset(message = '') {
  serial++;
  clearTimeout(timer);
  frame?.remove();
  frame = null;
  identity = '';
  if (pane) {
    $('wk-info').hidden = false;
    $('wk-message').textContent = message;
    $('wk-retry').hidden = !message;
  }
}
async function checkUser() {
  const r = await fetch('/api/method/senyuan.wk_membership.current', {cache:'no-store'});
  if (!r.ok) throw Error();
  const {email, mcp_active} = (await r.json()).message;
  if (!email || (identity && identity !== email)) throw Error();
  mcpActive = mcp_active;
  return email;
}
async function connect() {
  const current = ++serial;
  try {
    const user = await checkUser();
    if (current !== serial) return;
    if (frame) return;
    identity = user;
    $('wk-info').hidden = false;
    $('wk-message').textContent = '正在登录并连接个人采购工具…';
    $('wk-retry').hidden = true;
    frame = document.createElement('iframe');
    frame.title = '森远采购助手原生对话';
    frame.referrerPolicy = 'no-referrer';
    frame.src = login;
    $('wk-content').prepend(frame);
    timer = setTimeout(()=>reset('连接超时，请重试。'), 50000);
  } catch { if (current === serial) reset('登录已失效或无采购权限，请重新登录工作台。'); }
}
let onReturn;
function hide({ refresh = true } = {}) {
  mode = '';
  if(pane) pane.hidden = true;
  document.body.classList.remove('wk-page','wk-dock');
  $('wk-menu')?.classList.remove('on');
  $('wk-launch')?.setAttribute('aria-expanded','false');
  if (refresh) onReturn();
}
function show(next) {
  if ($('dlg')?.open) return;
  if (!pane) {
    pane = document.createElement('section');
    pane.id = 'wk-pane';
    pane.setAttribute('aria-label','采购助手');
    pane.innerHTML = '<header><b>森远采购助手</b><span></span><button id="wk-mode"></button><button id="wk-close">收起</button></header>' +
      '<div class="wk-note">对话使用外部模型，请仅上传获准处理的资料。</div>' +
      '<div id="wk-content"><div id="wk-info"><span id="wk-message"></span><button id="wk-retry" hidden>重新连接</button></div></div>';
    document.body.append(pane);
    $('wk-mode').onclick = () => show(mode === 'page' ? 'dock' : 'page');
    $('wk-close').onclick = hide;
    $('wk-retry').onclick = connect;
    window.addEventListener('message', e => {
      if (!frame || e.origin !== origin || e.source !== frame.contentWindow || e.data?.source !== 'sy-weknora') return;
      if (e.data.type === 'displayed' && /^[0-9a-f]{36}$/.test(e.data.handle)) {
        const {handle,nonce}=e.data;
        const target=e.source;
        fetch('/api/method/senyuan.wk_review.displayed',{method:'POST',
          headers:{'Content-Type':'application/json','X-Frappe-CSRF-Token':document.querySelector('meta[name=csrf]').content},
          body:JSON.stringify({handle})})
          .then(r=>r.ok?r.json():null).catch(()=>null).then(res=>{
            if(target===frame?.contentWindow)
              target.postMessage({source:'sy-frappe',type:'displayed',nonce,handle,ok:res?.message===true},origin);
          });
        return;
      }
      if (e.data.type === 'review' && /^[0-9a-f]{36}$/.test(e.data.handle)) {
        const {handle,nonce}=e.data;
        const target=e.source;
        fetch('/api/method/senyuan.wk_review.details?handle='+handle,{cache:'no-store'})
          .then(r=>r.ok ? r.json() : null).catch(()=>null).then(res=>{
            if(target===frame?.contentWindow)
              target.postMessage({source:'sy-frappe',type:'review',nonce,handle,review:res?.message},origin);
          });
        return;
      }
      if (e.data.type === 'identify') e.source.postMessage({source:'sy-frappe',email:identity, mcpActive},origin);
      if (e.data.type === 'ready') {
        clearTimeout(timer);
        $('wk-info').hidden = true;
      }
      if (e.data.type === 'error') reset(e.data.message || '连接失败');
    });
    document.addEventListener('click', e => {
      if (mode === 'page' && e.target.closest('#side nav button:not(#wk-menu)')) hide();
    },true);
    const check = async () => {
      if (!frame || document.hidden) return;
      try { await checkUser(); } catch {reset('账号或权限已变化，请刷新工作台。');}
    };
    setInterval(check,30000);
    document.addEventListener('visibilitychange',check);
    window.addEventListener('pagehide',()=>{hide({ refresh: false }); reset();});
  }
  if (mode === 'page' && next === 'dock') onReturn();
  mode = next;
  pane.hidden = false;
  document.body.classList.toggle('wk-page',mode === 'page');
  document.body.classList.toggle('wk-dock',mode === 'dock');
  $('wk-menu')?.classList.toggle('on',mode === 'page');
  $('wk-launch')?.setAttribute('aria-expanded','true');
  $('wk-mode').textContent = mode === 'page' ? '侧栏模式' : '全屏模式';
  connect();
}
export function renderWeKnora(refreshWorkspace) {
  onReturn = refreshWorkspace;
  if (!login) return;
  const entry = document.createElement('button');
  entry.id='wk-menu';
  entry.title='森远采购助手 · WeKnora';
  entry.innerHTML=icon('Bot',19)+'<span>采购助手</span>';
  entry.onclick=()=>show('page');
  entry.classList.toggle('on',mode==='page');
  $('side').querySelector('nav').append(entry);
  const btn=document.createElement('button');
  btn.id='wk-launch';
  btn.title='打开采购助手侧栏';
  btn.className='bare';
  btn.innerHTML=icon('Bot',16)+'<span>采购助手</span>';
  btn.setAttribute('aria-expanded',String(!!mode));
  btn.onclick=()=>mode==='dock'?hide():show('dock');
  $('bar').lastElementChild.prepend(btn);
}

// Logout is deliberately separate from closing the panel or reloading the page.
const signout='sy-wk-signout';
function closeAssistant() {
  if(!frame) return Promise.resolve();
  return new Promise(resolve=>{
    const target=frame.contentWindow;
    function finish(){
      window.removeEventListener('message',listener);
      clearTimeout(expire);
      if(frame?.contentWindow===target)reset('账号已退出，请重新登录。');
      resolve();
    }
    function listener(e){
      if(e.origin===origin && e.source===target && e.data?.source==='sy-weknora' && e.data.type==='signed-out')finish();
    }
    window.addEventListener('message',listener);
    const expire=setTimeout(finish,2800);
    target.postMessage({source:'sy-frappe',type:'signout'},origin);
  });
}
window.addEventListener('storage',e=>{if(e.key===signout)void closeAssistant();});
export async function signOutAssistant(){
  try{localStorage.setItem(signout,String(Date.now()));}catch{}
  await closeAssistant();
}
