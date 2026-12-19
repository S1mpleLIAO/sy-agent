import { parentOrigin } from './origin';
import { request } from '@knowwork/web/api/http';
import { workspacePath } from '@knowwork/web/api/workspace';
export const origin = parentOrigin;
export type Thread = { id: string; title: string; updatedAt: string | null };
export type Page = { items: readonly Thread[]; next: string | null };
export type Transcript = {
  items: Record<string, any>[];
  title: string;
  previous?: string;
  next: string | null;
};
let serial = 0;
export function historyRequest<T>(thread = '', query = '', before?: string | null): Promise<T> {
  const id = ++serial;
  return new Promise<T>((resolve, reject) => {
    const done = () => {
      window.removeEventListener('message', listen);
      window.clearTimeout(timer);
    };
    const listen = (e: MessageEvent) => {
      if (
        e.origin !== origin ||
        e.source !== window.parent ||
        e.data?.type !== 'sy:historyResult' ||
        e.data?.id !== id
      )
        return;
      done();
      if (e.data.error) reject(Error(e.data.error));
      else resolve(e.data.payload);
    };
    const timer = window.setTimeout(() => {
      done();
      reject(Error('读取历史对话超时'));
    }, 18000);
    window.addEventListener('message', listen);
    window.parent.postMessage({ type: 'sy:history', id, thread, query, before }, origin);
  });
}
export function listThreads(proc: boolean, query: string, before?: string | null): Promise<Page> {
  return proc ? historyRequest<Page>('', query, before) : request<Page>(workspacePath('/sy/v1/history'),{query:{q:query||undefined,before:before||undefined}});
}
const calendar = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});
export function groupOf(time: string | null) {
  if (!time || !Number.isFinite(Date.parse(time))) return '更早';
  const day = (d: Date) => Date.parse(calendar.format(d));
  const days = Math.round((day(new Date()) - day(new Date(time))) / 86400000);
  return days < 1 ? '今天' : days === 1 ? '昨天' : days < 7 ? '7 天内' : days < 30 ? '30 天内' : '更早';
}
