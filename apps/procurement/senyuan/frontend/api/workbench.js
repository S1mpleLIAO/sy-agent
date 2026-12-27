import { signOutAssistant } from '../assistant/weknora.js';
import { $, toast, error } from '../components/controls.js';
import { ui } from '../state.js';
import { render } from '../workspace/navigation.js';
import { original } from '../plans/workbook.js';
import { download } from '../export/spreadsheet.js';
import { describePending } from '../ledger/review.js';
function to64(file) {
  return new Promise((resolve, reject) => {
    let r = new FileReader();
    r.onload = () => resolve(r.result.split(',')[1]);
    r.onerror = reject;
    r.readAsDataURL(file);
  });
}
async function rpc(name, data = null, params = {}) {
  const url = '/api/method/senyuan.api.' + name + '?' + new URLSearchParams(params);
  const res = await fetch(url, {
    method: data ? 'POST' : 'GET',
    headers: {
      'Content-Type': 'application/json',
      'X-Frappe-CSRF-Token': document.querySelector('meta[name=csrf]').content,
      Accept: 'application/json',
    },
    body: data ? JSON.stringify({ data }) : undefined,
    cache: 'no-store',
  });
  let json = await res.json().catch(() => ({}));
  if (!res.ok || json.exc_type) {
    if (res.status === 403 || res.status === 401) throw Error('登录已失效或没有采购权限，请重新登录。');
    let msg = '';
    try {
      msg = JSON.parse(JSON.parse(json._server_messages)[0]).message;
    } catch {}
    if (!msg || !/[一-龥]/.test(msg))
      msg = res.status === 413 ? '附件或请求过大。' : '操作失败，请核对编号、日期和附件后重试。';
    throw Error(msg.replace(/<[^>]*>/g, '').slice(0, 180));
  }
  return json.message;
}
async function sync({ background = false } = {}) {
  const previous = ui.state;
  const next = await rpc('workspace');
  // Do not replace a newer response or the data behind an open editor.
  if (background && (previous !== ui.state || $('dlg').open)) return false;
  ui.state = next;
  ui.suppliers = ui.state.suppliers;
  ui.state.rows.forEach(describePending);
  return true;
}
async function refresh() {
  try {
    await sync();
    ui.selected.clear();
    render();
    toast('已刷新');
  } catch (e) {
    toast(e.message);
  }
}
async function send(name, data) {
  let r = await rpc(name, data);
  try {
    await sync();
  } catch {
    throw Error('已提交，请刷新页面查看结果。');
  }
  return r;
}
async function fetchFile(kind, code) {
  let d = await rpc('original', null, { kind, code });
  return original(d.filename, d.raw);
}
async function fileDownload(kind, k) {
  try {
    let f = await fetchFile(kind, k);
    download(f, f.name);
  } catch (e) {
    if ($('dlg').open) error(e.message);
    else toast(e.message);
  }
}
function downloadPlan(no) {
  return fileDownload('plan', no);
}
function dlContract(no) {
  return fileDownload('contract', no);
}
async function logout() {
  await signOutAssistant();
  const r = await fetch('/api/method/logout', {
    method: 'POST',
    headers: {
      'X-Frappe-CSRF-Token': document.querySelector('meta[name=csrf]').content,
      Accept: 'application/json',
    },
  });
  if (r.ok) location.assign('/login?redirect-to=%2Fprocurement');
  else toast('退出失败，请刷新后再试');
}
export { to64, rpc, sync, refresh, send, fetchFile, fileDownload, downloadPlan, dlContract, logout };
