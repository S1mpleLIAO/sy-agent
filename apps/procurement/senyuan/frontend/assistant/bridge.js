import { drawList } from '../tables/list.js';
import { sync } from '../api/workbench.js';
import { kwOrigin } from '../settings.js';
// Accept only the active KnowWork member iframe. No session credentials leave this origin.
(() => {
  const host = kwOrigin;
  const ops = new Set(['draft_read', 'draft_save', 'draft_status', 'receipts', 'offer', 'inspect', 'plans', 'plan', 'matches', 'preview', 'approve']);
  window.addEventListener('message', async (e) => {
    const frame = document.querySelector('#sy-chat .sy-box iframe');
    const m = e.data;
    if (
      !frame ||
      e.origin !== host ||
      e.source !== frame.contentWindow ||
      m?.type !== 'sy:procurement:request' ||
      !ops.has(m.action) ||
      typeof m.thread !== 'string' ||
      typeof m.id !== 'string'
    )
      return;
    const target = frame.contentWindow;
    const reply = (data) => {
      if (target && target === frame.contentWindow && frame.isConnected)
        target.postMessage({ type: 'sy:procurement:reply', id: m.id, ...data }, host);
    };
    try {
      const body = JSON.stringify({ action: m.action, thread: m.thread, data: m.data || {} });
      const response = await fetch('/api/method/senyuan.dialog.flow', {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: {
          Accept: 'application/json',
          'Content-Type': 'application/json',
          'X-Frappe-CSRF-Token': document.querySelector('meta[name=csrf]').content,
        },
        body,
        keepalive: m.action === 'draft_save' && new Blob([body]).size < 60000,
      });
      const v = await response.json().catch(() => ({}));
      if (response.headers.get('X-SY-Review-Expired') === '1') {
        reply({ expired: true, error: '核对已超时，请重新核对。' });
        return;
      }
      if (!response.ok || !Object.hasOwn(v, 'message')) {
        let reason =
          response.status === 413
            ? '附件过大，请检查原件大小。'
            : response.status === 403
              ? '登录失效或没有操作权限，请刷新页面。'
              : '请求未完成，请检查数据或重新核对。';
        try {
          let msg = JSON.parse(v._server_messages)[0];
          if (typeof msg === 'string') msg = JSON.parse(msg);
          if (/[一-龥]/.test(msg.message))
            reason = String(msg.message)
              .replace(/<[^>]*>/g, '')
              .slice(0, 220);
        } catch {}
        reply({ error: reason });
        return;
      }
      reply({ result: v.message });
      if (m.action === 'approve' && !v.message?.outdated && typeof sync === 'function') {
        Promise.resolve(sync())
          .then(() => {
            if (typeof drawList === 'function' && !document.querySelector('#dlg[open]')) drawList();
          })
          .catch(() => {});
      }
    } catch {
      reply({
        error:
          m.action === 'approve'
            ? '网络中断，请先查询回执或重新读取计划，避免重复提交。'
            : '连接失败，请稍后重试。',
      });
    }
  });
})();
