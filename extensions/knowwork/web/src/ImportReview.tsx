import type { Original } from './dialogDraft';
import { field } from './reviewContext';
import { useEffect, useRef, useState } from 'react';
import type { AttachmentChip } from '@knowwork/web/api/attachments';
import type { Api, Meta, Preview, Submit, Workbook } from './procurementTypes';
import { checkedWorkbook, original } from './procurementBridge';
import { Table } from './OrderLine';
import { ApprovalCard } from './Decision';
import { useReviewPreview } from './useReviewPreview';

type Entry = {
  file: AttachmentChip;
  book?: Workbook;
  meta: Meta;
  skip: boolean;
  ack: boolean;
  issue?: string;
};
type Props = {
  id: string;
  files: Original[];
  renew: (files: Original[]) => void;
  save: (files: Original[]) => void;
  api: Api;
  submit: Submit;
  report: (summary: string) => void;
  existing: (no: string) => void;
};
function needsCheck({ book: b, meta: m }: Entry) {
  return (
    !!b?.key &&
    (!!b.warning || !!b.pending.length || m.no.trim() !== b.no || m.date !== b.date || m.src.trim() !== b.src)
  );
}
function valid(e: Entry) {
  return !!(e.book?.key && e.meta.no.trim() && e.meta.date && e.meta.src.trim() && (!needsCheck(e) || e.ack));
}
function initial(file: AttachmentChip): Entry {
  return { file, meta: { no: '', date: '', src: '' }, skip: false, ack: false };
}
export function ImportReview({ report, id, files, api, submit, existing, save, renew }: Props) {
  const batch = files.length > 1;
  const recovering = useRef(false);
  const [entries, set] = useState<Entry[]>([]);
  const [busy, read] = useState('正在识别采购计划');
  const [expand, open] = useState(false);
  const [edits, edit] = useState<Set<number>>(new Set());
  async function inspect(file: AttachmentChip, sheet = ''): Promise<Entry> {
    try {
      const b = checkedWorkbook(
        await api<Workbook>('inspect', { ...(await original(id, file)), sheet, batch }),
      );
      return {
        ...initial(file),
        book: b,
        meta: { no: b.no || b.fileno || '', date: b.date || b.fileday || '', src: b.src || '' },
        issue: b.issue,
      };
    } catch (e) {
      return { ...initial(file), issue: e instanceof Error ? e.message : '读取原件失败' };
    }
  }
  useEffect(() => {
    let live = true;
    void (async () => {
      const next: Entry[] = [];
      for (const f of files) {
        if (!live) return;
        read('正在识别采购计划 ' + (next.length + 1) + ' / ' + files.length);
        const entry = await inspect(f, f.sheet);
        next.push({ ...entry, meta: f.meta || entry.meta, skip: !!f.skip });
      }
      if (live) {
        set(next);
        read('');
      }
    })();
    return () => {
      live = false;
    };
  }, [files, id]);
  const active = entries.filter((e) => !e.skip);
  function snapshot(rows: Entry[]): Original[] {
    return rows.map(({ file, meta, book, skip }) => ({ ...file, meta, sheet: book?.sheet, skip }));
  }
  function recover() {
    // Start a new draft revision and read the conversation attachments again.
    // Never carry a confirmation flag or submit automatically.
    recovering.current = true;
    read('核对已超时，正在重新检查原件');
    renew(snapshot(entries));
  }
  function patch(i: number, p: Partial<Entry>) {
    const next = entries.map((e, j) => (i === j ? { ...e, ...p } : e));
    set(next);
    save(snapshot(next));
  }
  async function switchSheet(i: number, e: Entry, sheet: string) {
    read('正在读取工作表');
    const next = await inspect(e.file, sheet);
    patch(i, next);
    read('');
  }
  const ready = !busy && active.length > 0 && active.every(valid);
  const {
    value: v,
    error,
    expired,
    loading,
    retry,
  } = useReviewPreview(entries, ready, async (rows) => {
    const data = rows
      .filter((e) => !e.skip)
      .map(({ book, meta, ack }) => ({
        key: book!.key!,
        no: meta.no.trim(),
        date: meta.date,
        src: meta.src.trim(),
        confirmed: ack,
      }));
    return api<Preview>(
      'preview',
      batch ? { kind: 'batch_import', files: data } : { kind: 'import', ...data[0] },
    );
  });
  useEffect(() => {
    if (v) recovering.current = false;
    if (expired && !recovering.current) recover();
  }, [expired, v]);
  const excluded = v?.rows?.filter((r) => !!r.reason).length || 0;
  const count = active.reduce((n, e) => n + (e.book?.lines?.length || 0), 0);
  const alerts = active.reduce((n, e) => n + (e.book?.lines?.filter((l) => l.flags?.length).length || 0), 0);
  const pending = active.reduce((n, e) => n + (e.book?.pending?.length || 0), 0);
  const summary = busy || [
    active.map((e) => field(e.meta.no) || '待核计划号').join('、') || '未选计划',
    count + ' 条需求',
    alerts || pending ? alerts + ' 条异常、' + pending + ' 条暂存' : '',
    excluded ? excluded + ' 份排除' : '',
    v?.exists ? '已有计划，待确认使用' : v?.ticket ? '待确认导入' : loading ? '正在查重' : '请核对原件和提示',
  ].filter(Boolean).join(' · ');
  useEffect(() => report(summary), [report, summary]);
  if (busy) return <p role="status">{busy}…</p>;
  return (
    <>
      <div className="syd-metrics">
        <b>
          {active.length} 份计划 · {count} 条需求
        </b>
        <span className={alerts || pending ? 'syd-attention' : ''}>
          {alerts} 条异常 · {pending} 条暂存
        </span>
      </div>
      <div className="syd-files">
        {entries.map((e, i) => {
          const b = e.book,
            m = e.meta,
            rows = b?.lines || [],
            flagged = rows.filter((l) => l.flags?.length);
          const editing = edits.has(i) || !b?.key || !m.no || !m.date || !m.src;
          const meta = (key: keyof Meta, value: string) =>
            patch(i, { meta: { ...m, [key]: value }, ack: false });
          const details = expand ? rows : flagged;
          return (
            <div className="syd-file" key={i}>
              <div className="syd-spread">
                <b>
                  {m.no || e.file.name} {e.skip ? '· 已排除' : b?.key ? '· ' + rows.length + ' 条' : ''}
                </b>
                <div className="syd-actions">
                  {!!b?.key && !e.skip && (
                    <button
                      onClick={() =>
                        edit((old) => {
                          const s = new Set(old);
                          s.has(i) ? s.delete(i) : s.add(i);
                          return s;
                        })
                      }
                    >
                      {editing ? '收起编辑' : '修改信息'}
                    </button>
                  )}
                  {batch && (
                    <button onClick={() => patch(i, { skip: !e.skip })}>
                      {e.skip ? '恢复选择' : '本次排除'}
                    </button>
                  )}
                </div>
              </div>
              {!e.skip && (
                <>
                  <div className="syd-quiet">
                    {m.date}　{m.src}　{b?.sheet}　{e.file.name}
                  </div>
                  {e.issue && (
                    <div className="syd-warn">
                      {e.issue}{' '}
                      <button onClick={() => void switchSheet(i, e, b?.sheet || '')}>重新识别</button>
                    </div>
                  )}
                  {editing && b && (
                    <div className="syd-form">
                      <label>
                        工作表
                        <select
                          aria-label={'工作表 ' + (i + 1)}
                          value={b.sheet || ''}
                          onChange={(ev) => void switchSheet(i, e, ev.target.value)}
                        >
                          <option value="" disabled>
                            选择需求表
                          </option>
                          {b.sheets.map((s) => (
                            <option key={s}>{s}</option>
                          ))}
                        </select>
                      </label>
                      {b.key && (
                        <>
                          <label>
                            计划编号
                            <input value={m.no} onChange={(ev) => meta('no', ev.target.value)} />
                          </label>
                          <label>
                            计划日期
                            <input
                              type="date"
                              value={m.date}
                              onChange={(ev) => meta('date', ev.target.value)}
                            />
                          </label>
                          <label>
                            出处
                            <input value={m.src} onChange={(ev) => meta('src', ev.target.value)} />
                          </label>
                        </>
                      )}
                    </div>
                  )}
                  {b?.key && (
                    <>
                      {b.warning && (
                        <p className="syd-warn">
                          请核对表内编号和日期（{b.no || '缺失'}，{b.date || '缺失'}）与文件名（
                          {b.fileno || '缺失'}，{b.fileday || '缺失'}）。
                        </p>
                      )}
                      {!!details.length && (
                        <Table
                          head={['行', '品名', '规格 / 材质', '编码', '数量', '供货时间', '提示', '备注']}
                          rows={details.map((l) => [
                            l.n,
                            l.name,
                            l.spec || '—',
                            l.code || '—',
                            l.qty,
                            l.due || '—',
                            l.flags?.join('、') || '—',
                            l.note || '',
                          ])}
                        />
                      )}
                      {!!b.pending.length && (
                        <div className="syd-warn">
                          下列行仅暂存，暂不参与生成台账。
                          {b.pending.map((p, j) => (
                            <div key={j}>
                              第 {p.row} 行 · {p.reason}　{p.values.join(' ')}
                            </div>
                          ))}
                        </div>
                      )}
                      {needsCheck(e) && (
                        <label className="syd-warn">
                          <input
                            type="checkbox"
                            checked={e.ack}
                            onChange={(ev) => patch(i, { ack: ev.target.checked })}
                          />
                          已核对变更、提示和暂存行
                        </label>
                      )}
                    </>
                  )}
                </>
              )}
            </div>
          );
        })}
      </div>
      {count > 0 && (
        <button className="syd-inline" aria-expanded={expand} onClick={() => open(!expand)}>
          {expand ? '只看异常明细' : '查看全部明细（' + count + '）'}
        </button>
      )}
      {loading && <p role="status">正在核对重复计划和差异…</p>}
      {error && (
        <p role="alert" className="syd-warn">
          {error} <button onClick={expired ? recover : retry}>重新核对</button>
        </p>
      )}
      {!ready && <p className="syd-quiet">请补齐计划信息、核对提示，或排除暂不导入的文件。</p>}
      {v?.exists && (
        <div className="syd-warn">
          已有计划 {v.exists}，不会覆盖。{v.changes?.length ? v.changes.join('、') : '明细一致。'}
          <button onClick={() => existing(v.exists!)}>使用已有计划继续</button>
        </div>
      )}
      {v?.rows
        ?.filter((r) => r.reason)
        .map((r, i) => (
          <div key={i} className="syd-warn">
            不导入 · {r.no}　{r.reason} {r.changes?.join('、')}
          </div>
        ))}
      {v?.warnings?.map((w, i) => <p className="syd-warn" key={i}>{w}</p>)}
      {v?.ticket && (
        <ApprovalCard
          key={v.ticket}
          approval={{
            id: v.ticket,
            toolName: '核对采购计划',
            status: 'pending',
            reason:
              (batch
                ? '本次导入 ' +
                  v.count +
                  ' 份，' +
                  v.lineCount +
                  ' 条需求。' +
                  (excluded || entries.length - active.length
                    ? '排除 ' + (excluded + entries.length - active.length) + ' 份。'
                    : '')
                : '本次导入 ' + v.count + ' 条需求。') + '确认后保存计划及原件，暂不生成台账。',
          }}
          rememberable={false}
          allowLabel={v.warnings?.length ? '确认按独立需求导入' : '确认导入计划'}
          denyLabel="检查原件"
          onDecide={async (allow) => {
            if (!allow) {
              open(true);
              edit(new Set(entries.map((_, i) => i)));
              return;
            }
            await submit(v.ticket!, recover);
            retry();
          }}
        />
      )}
    </>
  );
}
