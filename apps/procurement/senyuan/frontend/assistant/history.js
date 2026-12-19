import { host, box, csrf, verify } from '../api/confirmation.js';
import { ui } from '../state.js';
async function readHistory(e) {
  if (
    e.origin !== host ||
    !box ||
    e.source !== box.querySelector('iframe')?.contentWindow ||
    e.data?.type !== 'sy:history'
  )
    return;
  const { id, thread, query, before } = e.data;
  const answer = (v) => e.source.postMessage({ type: 'sy:historyResult', id, ...v }, host);
  try {
    if (!ui.identity) await verify();
    const res = await fetch('/api/method/senyuan.chat_history.history', {
      method: 'POST',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: {
        'Content-Type': 'application/json',
        'X-Frappe-CSRF-Token': csrf(),
        Accept: 'application/json',
      },
      body: JSON.stringify({
        identity: ui.identity,
        thread: thread || '',
        query: query || '',
        before: before || '',
      }),
    });
    const v = await res.json();
    if (!res.ok || !v.message) throw Error();
    answer({ payload: v.message });
  } catch {
    answer({ error: '无法读取历史对话，请检查登录状态并重试。' });
  }
}
window.addEventListener('message', readHistory);
export { readHistory };
