import { parentOrigin, uploadMB } from './origin';
import type { AttachmentChip } from '@knowwork/web/api/attachments';
import { request, requestFile, seg } from '@knowwork/web/api/http';
import { workspacePath } from '@knowwork/web/api/workspace';
import type { Workbook } from './procurementTypes';
export function checkedWorkbook(book: Workbook): Workbook {
  // A workbook without a default sheet only returns its sheet names. A rejected batch entry
  // carries its own issue. Only a successful preview (key present) has lines and pending rows.
  if (
    !book ||
    !Array.isArray(book.sheets) ||
    !book.sheets.length ||
    !book.sheets.every((name) => typeof name === 'string') ||
    (book.key && (!Array.isArray(book.lines) || !Array.isArray(book.pending)))
  ) {
    throw new Error('未收到完整的工作表预览，请重新解析原件。');
  }
  return book;
}
export class ReviewExpired extends Error {}
const owner = parentOrigin;
let seq = 0;
export function call<T>(thread: string, action: string, data: unknown = {}): Promise<T> {
  const id = Date.now() + '-' + ++seq + '-' + Math.random().toString(36).slice(2);
  return new Promise((resolve, reject) => {
    const listen = (ev: MessageEvent) => {
      if (
        ev.source !== window.parent ||
        ev.origin !== owner ||
        ev.data?.type !== 'sy:procurement:reply' ||
        ev.data.id !== id
      )
        return;
      clearTimeout(timer);
      window.removeEventListener('message', listen);
      if (ev.data.expired) reject(new ReviewExpired(ev.data.error));
      else if (ev.data.error) reject(new Error(ev.data.error));
      else resolve(ev.data.result as T);
    };
    const timer = window.setTimeout(() => {
      window.removeEventListener('message', listen);
      reject(new Error('请求超时，请刷新对话查看回执再继续。'));
    }, 90000);
    window.addEventListener('message', listen);
    window.parent.postMessage({ type: 'sy:procurement:request', thread, action, data, id }, owner);
  });
}
export async function bytes(blob: Blob) {
  if (!blob.size || blob.size > uploadMB * 1048576)
    throw Error('请使用不超过 ' + uploadMB + ' MB 的非空原件');
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1] || '');
    reader.onerror = () => reject(Error('原件读取失败'));
    reader.readAsDataURL(blob);
  });
}
export async function original(id: string, f: AttachmentChip) {
  const root = workspacePath('/conversations/' + seg(id));
  let path = f.path;
  if (!path) {
    const x = await request<{ items: { filename: string; inputName: string }[] }>(root + '/attachments');
    const same = x.items.filter((v) => v.filename === f.name);
    if (same.length !== 1 || !same[0]?.inputName)
      throw Error('同名或失效附件无法唯一定位，请更名后重新发送原件。');
    path = 'input/' + same[0].inputName;
  }
  if (!/^input\/[^/\\]+$/.test(path)) throw Error('请使用本会话的原始 Excel 附件');
  const { blob } = await requestFile(root + '/files/content?path=' + encodeURIComponent(path));
  if (f.size && blob.size !== f.size) throw Error('原件大小变化，请重新发送。');
  return { filename: f.name, filedata: await bytes(blob) };
}
