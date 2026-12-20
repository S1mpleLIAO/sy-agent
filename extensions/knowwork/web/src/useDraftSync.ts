import { useEffect, useRef, useState } from 'react';
import type { Api } from './procurementTypes';
import { call } from './procurementBridge';
import type { Snapshot } from './dialogDraft';

type Reply = { version?: string; draftVersion?: string; outdated?: boolean; snapshot?: Snapshot };
const changes = new Map<string, Promise<void>>();
const conflict = '其他页面已更新本对话，旧核对单已失效。';

function announce(id: string) {
  if (typeof BroadcastChannel === 'undefined') return;
  const channel = new BroadcastChannel('sy:draft:' + id);
  channel.postMessage('changed');
  channel.close();
}

export function useDraftSync(id: string) {
  const [warning, warn] = useState('');
  const [saving, pending] = useState(false);
  const state = useRef({ version: '', seq: 0, stale: false, checking: false, approving: false, recheck: false }).current;

  function stop(message = conflict) {
    state.stale = true;
    warn(message);
  }
  async function read() {
    // Returning immediately from another conversation must wait for its last queued edit.
    await changes.get(id);
    const r = await call<Reply>(id, 'draft_read');
    if (!r?.version) throw Error('未取得草稿版本');
    state.version = r.version;
    return r.snapshot;
  }
  async function check() {
    if (state.stale || state.approving || !state.version || changes.has(id)) return;
    if (state.checking) {
      state.recheck = true;
      return;
    }
    state.checking = true;
    const version = state.version;
    try {
      const r = await call<Reply>(id, 'draft_status');
      if (!state.approving && !changes.has(id) && version === state.version && r.version !== version) stop();
    } catch {
      // The server enforces the same check on every write even if this notification failed.
    } finally {
      state.checking = false;
      if (state.recheck) {
        state.recheck = false;
        void check();
      }
    }
  }
  useEffect(() => {
    const channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('sy:draft:' + id);
    if (channel) channel.onmessage = () => void check();
    const visible = () => { if (!document.hidden) void check(); };
    const timer = window.setInterval(visible, 10000);
    window.addEventListener('focus', visible);
    document.addEventListener('visibilitychange', visible);
    return () => {
      channel?.close();
      window.clearInterval(timer);
      window.removeEventListener('focus', visible);
      document.removeEventListener('visibilitychange', visible);
    };
  }, [id]);

  function save(snapshot: Snapshot) {
    if (state.stale || !state.version) return;
    const seq = ++state.seq;
    pending(true);
    const task = (async () => {
      await changes.get(id);
      if (seq !== state.seq || state.stale) return;
      try {
        const r = await call<Reply>(id, 'draft_save', { draftVersion: state.version, snapshot });
        if (r.outdated) return stop();
        if (!r.version) throw Error('未收到保存结果');
        state.version = r.version;
        announce(id);
      } catch {
        stop('本次草稿未能保存，已停用确认。请检查连接后重新载入。');
      }
    })();
    changes.set(id, task);
    void task.finally(() => {
      if (changes.get(id) === task) changes.delete(id);
      if (seq === state.seq) pending(false);
    });
  }

  const api: Api = async <T,>(action: string, data?: unknown): Promise<T> => {
    if (action !== 'approve' && action !== 'preview') return call<T>(id, action, data);
    const seq = state.seq;
    await changes.get(id);
    if (seq !== state.seq || state.stale || !state.version) throw Error('核对单已失效');
    let result: Reply & T;
    if (action === 'approve') state.approving = true;
    try {
      result = await call<Reply & T>(id, action, { ...(data as object), draftVersion: state.version });
    } finally {
      if (action === 'approve') state.approving = false;
    }
    if (result.outdated) {
      stop();
      throw Error(conflict);
    }
    if (action === 'approve') {
      if (!result.draftVersion) {
        stop('请载入最新进度核对提交结果。');
        throw Error('未收到回执版本');
      }
      state.version = result.draftVersion;
      announce(id);
    }
    return result;
  };
  return { read, save, api, warning, saving, stop };
}
