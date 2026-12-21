// Let the native app render all management features. Desk and owner logins
// must never overwrite one another, even in two tabs of the same browser.
(() => {
  if (parent !== self) return;
  const pending = 'sy.console.pending', managed = 'sy.console.active';
  const storage = sessionStorage;
  const desk = '__FRAPPE_ORIGIN__/desk';
  let closed = false;

  function stop(message) {
    closed = true;
    if (storage.getItem(managed)) {
      for (const key of Object.keys(storage)) {
        if (/^weknora[_:]/i.test(key) || key === managed) storage.removeItem(key);
      }
    }
    storage.removeItem(pending);
    window.stop();
    history.replaceState(null, '', '/');
    document.title = '智能体管理 · 森远';
    const box = document.createElement('main');
    box.style.cssText = 'font:16px/2 system-ui;color:#213457;margin:15vh auto;max-width:500px;padding:28px';
    const title = document.createElement('h2');
    title.textContent = '智能体管理';
    const detail = document.createElement('p');
    detail.textContent = message;
    const link = document.createElement('a');
    link.href = desk;
    link.textContent = '返回森远工作台';
    box.append(title, detail, link);
    document.body.replaceChildren(box);
  }

  async function allowed(token) {
    if (!token) return false;
    const response = await fetch('/sy-session', {
      cache:'no-store',redirect:'error', headers:{Authorization:'Bearer '+token}
    });
    return response.ok && (await response.json()).allowed === true;
  }

  function unpack(value) {
    const raw = value.replace(/-/g,'+').replace(/_/g,'/');
    return JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(raw),c=>c.charCodeAt(0))));
  }

  function seed(auth) {
    const member = auth.memberships?.find(m=>String(m.tenant_id)==='10000');
    if (member?.role!=='admin' || String(auth.tenant?.id)!=='10000') throw Error('workspace');
    for (const key of Object.keys(storage)) {
      if (/^weknora[_:]/i.test(key)) storage.removeItem(key);
    }
    storage.setItem(managed,'1');
    storage.setItem('weknora_token',auth.token);
    if (auth.refresh_token) storage.setItem('weknora_refresh_token',auth.refresh_token);
    storage.setItem('weknora_user',JSON.stringify(auth.user));
    storage.setItem('weknora_memberships',JSON.stringify(auth.memberships));
    storage.setItem('weknora_tenant',JSON.stringify(auth.tenant));
    storage.setItem('weknora_selected_tenant_id','10000');
    storage.setItem('WeKnora_locale','zh-CN');
    storage.setItem('weknora:new-user-guide-done:v1','1');
    storage.setItem('weknora:assistant-entry-guide-done:v0.9.0','1');
    history.replaceState(null,'','/platform/agents');
  }

  window.syPortalStart = async launch => {
    try {
      const params = new URLSearchParams(location.hash.slice(1));
      const intent = Number(storage.getItem(pending));
      const result = params.get('oidc_result');
      if (result) {
        history.replaceState(null,'','/');
        storage.removeItem(pending);
        const auth = unpack(result);
        if (!auth.success || !await allowed(auth.token)) {
          stop('当前账号没有智能体管理权限。请从采购工作台使用采购助手。');
          return;
        }
        if (intent && Date.now()-intent>300000) throw Error('expired');
        seed(auth);
      } else if (intent && params.has('oidc_error')) {
        throw Error('login');
      }
      if (storage.getItem(managed)) {
        Object.defineProperty(window,'localStorage',{value:storage,configurable:false});
        let checking=false;
        const check = async () => {
          if (checking || closed) return;
          checking=true;
          try {
            if (!await allowed(storage.getItem('weknora_token'))) {
              stop('工作台已退出或管理权限已变更，请重新登录。');
            }
          } catch { stop('暂时无法核验登录，请返回工作台重试。'); }
          finally { checking=false; }
        };
        if (!result) await check();
        if (closed) return;
        setInterval(check,12000);
        addEventListener('focus',check);
        addEventListener('pageshow',e=>{if(e.persisted) void check();});
        document.addEventListener('visibilitychange',()=>{if(!document.hidden) void check();});
      } else if (location.pathname.startsWith('/platform') && !await allowed(localStorage.getItem('weknora_token'))) {
        stop('请先从森远工作台登录拥有管理权限的账号。');
        return;
      }
      launch();
    } catch { stop('单点登录未完成。请核对采购工作区角色或稍后重新打开。'); }
  };
})();
