import { $, icon } from '../components/controls.js';
import { collapse, go } from '../workspace/navigation.js';
import { kwOrigin } from '../settings.js';
const syAssistant = (() => {
  const box = $('sy-chat'),
    host = kwOrigin,
    body = document.body;
  if (!box) return { render() {}, leave() {} };
  let mode = '',
    frame,
    openedFrom = '',
    launch,
    menuButton;
  const guide = $('sy-admin');
  function leave(restore = false) {
    body.classList.remove('sy-page', 'sy-dock');
    box.hidden = true;
    mode = '';
    if (menuButton) menuButton.classList.remove('on');
    if (launch) launch.setAttribute('aria-expanded', 'false');
    if (location.hash === '#assistant') history.replaceState(null, '', openedFrom || '#plans');
    if (restore) (launch || menuButton)?.focus();
    document.querySelector('main').inert = false;
  }
  function fail() {
    if (frame) frame.remove();
    frame = null;
    $('sy-fail').hidden = false;
  }
  function create() {
    $('sy-fail').hidden = true;
    frame = document.createElement('iframe');
    frame.title = '森远采购助手对话';
    frame.referrerPolicy = 'origin';
    frame.src = host + '/embed/' + encodeURIComponent(box.dataset.channel) + '?sy=1';
    box.querySelector('.sy-box').appendChild(frame);
  }
  function show(next) {
    if (document.querySelector('#dlg').open) return;
    if (innerWidth <= 1060) body.classList.remove('slim');
    const full = next === 'page';
    if (location.hash !== '#assistant') openedFrom = location.hash;
    mode = next;
    box.hidden = false;
    body.classList.toggle('sy-page', full);
    body.classList.toggle('sy-dock', !full);
    if (menuButton) menuButton.classList.toggle('on', full);
    if (launch) launch.setAttribute('aria-expanded', 'true');
    document.querySelector('main').inert = full;
    history.replaceState(null, '', full ? '#assistant' : openedFrom || '#plans');
    $('sy-size').textContent = full ? '侧栏模式' : '展开';
    $('sy-close').textContent = full ? '返回采购' : '收起';
    if (!frame) create();
  }
  function render() {
    const nav = $('side').querySelector('nav');
    menuButton = document.createElement('button');
    menuButton.id = 'sy-menu';
    menuButton.title = '智能助手';
    menuButton.innerHTML = icon('Bot', 19) + '<span>智能助手</span>';
    menuButton.onclick = () => show('page');
    nav.append(menuButton);
    launch = document.createElement('button');
    launch.id = 'sy-launch';
    launch.title = '打开智能助手';
    launch.innerHTML = icon('Bot', 16) + '<span>智能助手</span>';
    launch.setAttribute('aria-label', '打开智能助手');
    launch.setAttribute('aria-controls', 'sy-chat');
    launch.setAttribute('aria-expanded', String(!!mode));
    launch.onclick = () => (mode ? leave(true) : show('dock'));
    $('statusSave').after(launch);
    if (location.hash === '#assistant') show('page');
  }
  window.addEventListener('message', async (e) => {
    if (!frame || e.origin !== host || e.source !== frame.contentWindow) return;
    if (e.data?.type === 'knowwork:close') {
      leave(true);
      return;
    }
    if (e.data?.type !== 'knowwork:token-request') return;
    const source = e.source;
    try {
      const r = await fetch('/api/method/senyuan.www.syassistant.login_ticket', {
        method: 'POST',
        cache: 'no-store',
        headers: {
          Accept: 'application/json',
          'X-Frappe-CSRF-Token': document.querySelector('meta[name=csrf]').content,
        },
      });
      const v = await r.json();
      if (!r.ok || typeof v.message !== 'string') throw Error();
      if (source === frame?.contentWindow)
        source.postMessage({ type: 'knowwork:token', token: v.message }, host);
    } catch {
      if (source === frame?.contentWindow) fail();
    }
  });
  $('sy-view-menu').innerHTML = icon('PanelLeft', 17);
  $('sy-view-menu').onclick = collapse;
  $('sy-close').onclick = () => leave(true);
  $('sy-size').onclick = () => show(mode === 'page' ? 'dock' : 'page');
  $('sy-retry').onclick = create;
  if (guide) guide.onclick = () => window.open(kwOrigin + '/login', '_blank', 'noopener,noreferrer');
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && mode && !document.querySelector('dialog[open]')) leave(true);
  });
  window.addEventListener('hashchange', () => {
    if (location.hash === '#assistant') {
      show('page');
      return;
    }
    if (mode === 'page') {
      const target = location.hash;
      leave();
      if (['#plans', '#ledger'].includes(target)) go(target === '#plans' ? 1 : 2);
    }
  });
  window.addEventListener('pagehide', () => {
    frame?.remove();
    frame = null;
  });
  window.addEventListener('pageshow', (e) => {
    if (e.persisted) location.reload();
  });
  return { render, leave };
})();
export { syAssistant };
