// Let the native app render all management features. Desk and owner logins
// must never overwrite one another, even in two tabs of the same browser.
(() => {
  if (parent !== self) return;
  const pending = 'sy.console.pending', managed = 'sy.console.active';
  const storage = sessionStorage;
  const desk = '__FRAPPE_ORIGIN__/desk';
  let closed = false;

  // OIDC uses tab-local storage. Never copy credentials to a URL or another tab.
  const auditPath = /^\/sy-audit\/[a-zA-Z0-9_-]{8,100}\/[a-f0-9]{32}$/;
  const resumeKey = 'sy.audit.resume';
  const inFlight = new Set();
  async function download(path, status) {
    if (inFlight.has(path)) return;
    inFlight.add(path);
    try {
      const auth = storage.getItem(managed) ? storage : localStorage;
      const token = auth.getItem('weknora_token');
      if (!token) throw Error('identity');
      const res = await fetch('/api/v1' + path, {
        headers: {Authorization: 'Bearer ' + token}, cache: 'no-store', redirect: 'error'
      });
      if ([401,403].includes(res.status)) throw Error('identity');
      if (!res.ok || !res.headers.get('content-type')?.includes('spreadsheetml')) throw Error('service');
      const a = document.createElement('a');
      a.href = URL.createObjectURL(await res.blob());
      a.download = '考勤审核结果（待复核）.xlsx';
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      if (status) status.textContent = '已请求下载，请在浏览器的下载列表中查看。';
      return true;
    } catch (err) {
      if (!status) {
        // Keep the same tab so the retry page retains the actual account.
        location.assign(path);
        return false;
      }
      status.textContent = err.message === 'identity'
        ? '当前标签页无法验证报告归属。请用上传时的账号通过工作台登录。若仍无法下载，请检查会话和批次是否有效。'
        : '暂时无法连接报告服务，请稍后重试。';
      return false;
    } finally { inFlight.delete(path); }
  }

  if (auditPath.test(location.pathname)) {
    const status = document.getElementById('status');
    const retry = document.getElementById('retry');
    const login = document.getElementById('login');
    retry.onclick = async () => {
      retry.disabled = true;
      status.textContent = '正在验证当前会话…';
      login.hidden = await download(location.pathname, status);
      retry.disabled = false;
    };
    login.onclick = () => {
      storage.setItem(resumeKey, JSON.stringify({path:location.pathname, time:Date.now()}));
      location.replace('/sy-console');
    };
    retry.click();
    return;
  }

  // Native Markdown links normally use target=_blank with noopener.
  document.addEventListener('click', e => {
    const a = e.target.closest?.('a[href]');
    if (!a || a.origin !== location.origin || !auditPath.test(a.pathname)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    void download(a.pathname);
  }, true);


  function stop(message) {
    closed = true;
    storage.removeItem(resumeKey);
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
    const task = storage.getItem('sy.console.task');
    storage.removeItem('sy.console.task');
    if (task === 'attendance') {
      const agent = '__SY_KQ_AGENT__';
      if (!/^[a-f0-9-]{36}$/.test(agent)) throw Error('attendance');
      storage.setItem('WeKnora_settings', JSON.stringify({
        selectedAgentId:agent, isAgentEnabled:true, selectedAgentSourceTenantId:null,
        webSearchEnabled:false, localBrowserEnabled:false
      }));
      history.replaceState(null,'','/platform/creatChat');
      return;
    }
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
        const resume = storage.getItem(resumeKey);
        storage.removeItem(resumeKey);
        if (resume && intent) {
          let target;
          try { target = JSON.parse(resume); } catch {}
          if (typeof target?.path === 'string' && auditPath.test(target.path) &&
              Number.isFinite(target.time) && Math.abs(Date.now()-target.time)<300000) {
            location.replace(target.path);
            return;
          }
        }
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
