import { $, esc, grid } from '../components/controls.js';
import { ui } from '../state.js';
import { drawList } from '../tables/list.js';
import { sync } from '../api/workbench.js';
import { kwOrigin } from '../settings.js';
const host = kwOrigin,
  box = $('sy-chat');

const csrf = () => document.querySelector('meta[name=csrf]').content;
function checkExpiry(response) {
  if (response.headers.get('X-SY-Review-Expired') === '1')
    throw Object.assign(Error('核对已超时，请重新核对。'), { expired: true });
}
async function mcp(method, params = {}) {
  const res = await fetch('/api/v2/mcp', {
    method: 'POST',
    credentials: 'same-origin',
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': csrf(), Accept: 'application/json' },
    body: JSON.stringify({ id: ++ui.seq, jsonrpc: '2.0', method, params }),
  });
  checkExpiry(res);
  const v = await res.json().catch(() => ({})),
    r = v.result;
  if (!res.ok || !r || r.isError) {
    const t = String(r?.content?.[0]?.text || v.error?.message || '');
    throw Error(
      /[一-龥]/.test(t)
        ? t.replace(/<[^>]*>/g, '').slice(0, 155)
        : res.status === 403
          ? '当前用户没有采购助手权限，请重新登录。'
          : '服务未能完成请求，请核对输入后重试。',
    );
  }
  return r.structuredContent?.result ?? r;
}
function tool(name, data) {
  return mcp('tools/call', {
    name: 'call_method',
    arguments: { method: 'senyuan.' + name, args: data ? { data } : {} },
  });
}
async function verify() {
  const me = await tool('agent.who');
  if (ui.identity && ui.identity !== me.identity) throw Error('账号已切换，请刷新工作台');
  ui.identity = me.identity;
  return me;
}
const start = verify;
const escRows = (head, rows) =>
  grid(
    head,
    rows.map(
      (row) =>
        '<tr>' + row.map((v) => '<td title="' + esc(v) + '">' + esc(v ?? '') + '</td>').join('') + '</tr>',
    ),
  );
const wire = (sel, cb) =>
  $('dlg')
    .querySelectorAll(sel)
    .forEach((e, i) => (e.onclick = () => cb(e, i)));
async function confirmOnce(ticket) {
  await verify();
  const res = await fetch('/api/method/senyuan.agent.confirm', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': csrf(), Accept: 'application/json' },
    body: JSON.stringify({ ticket }),
  });
  checkExpiry(res);
  const v = await res.json().catch(() => ({}));
  if (!res.ok || !v.message) {
    let t = '确认失败或预览已过期，请刷新核对。';
    try {
      t = JSON.parse(JSON.parse(v._server_messages)[0]).message;
    } catch {}
    throw Error(t.replace(/<[^>]*>/g, '').slice(0, 180));
  }
  await sync();
  ui.selected.clear();
  drawList();
  return v.message;
}
export { host, box, csrf, mcp, tool, verify, start, escRows, wire, confirmOnce };
