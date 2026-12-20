import { useState, useEffect } from 'react';
import type { Api, Draft, Preview, Submit } from './procurementTypes';
import { newNames, pending, rows, serialize, type Group } from './ledgerDraft';
import { OrderLine, Table } from './OrderLine';
import { ApprovalCard } from './Decision';
import { useReviewPreview } from './useReviewPreview';

type Props = {
  groups: Group[];
  report: (status: string) => void;
  setGroups: (next: Group[]) => void;
  api: Api;
  submit: Submit;
  refresh: () => void;
  touch: () => void;
};
export function LedgerReview({ report, groups, setGroups, api, submit, refresh, touch }: Props) {
  const [all, expand] = useState(false);
  const [accepted, accept] = useState<Group[]>();
  const [inspect, view] = useState(false);
  const names = [...new Set(groups.flatMap(newNames))];
  const vendors = [...new Set(groups.flatMap((g) => g.choices.suppliers))];
  const add = names.length > 0 && accepted === groups;
  const included = groups.filter((g) => g.selected.length > 0);
  const count = included.reduce((n, g) => n + g.selected.length, 0);
  const total = groups.reduce((n, g) => n + g.choices.matches.length, 0);
  const missing = included.reduce((n, g) => n + rows(g).filter((c) => pending(g, c)).length, 0);
  const ready =
    count > 0 && !missing && (!names.length || add) && included.every((g) => !g.plan.warning || g.checked);
  const auto = included.reduce((n, g) => n + rows(g).filter((c) => g.drafts[String(c.n)]?.bulk).length, 0);
  const {
    value: v,
    loading,
    error,
    retry,
  } = useReviewPreview(groups, ready, async (draft) => {
    const batches = await Promise.all(draft.filter((g) => g.selected.length).map((g) => serialize(g, add)));
    return api<Preview>('preview', { kind: 'generate', batches });
  });
  const status = !count ? '未选明细' : error ? '预览校验未通过'
    : v?.ticket ? '待确认生成' : loading ? '正在校验'
    : missing ? '待核对分配' : names.length && !add ? '待确认新增供应商' : '待人工核对';
  useEffect(() => report(status), [report, status]);
  const summary = v?.summary || [];
  const single = summary.length === 1 ? summary[0] : undefined;
  const linked = summary.filter((row) => row[3]?.startsWith('关联')).length;
  const created = summary.filter((row) => row[3]?.startsWith('新建')).length;
  const change = (g: Group, patch: Partial<Group>) =>
    setGroups(groups.map((item) => (item === g ? { ...g, ...patch } : item)));
  const breakdown = new Map<string, number>();
  for (const g of groups)
    for (const c of rows(g)) {
      const d = g.drafts[String(c.n)]!;
      if (d.link) continue;
      for (const r of d.rows) {
        const name = r.vendor.trim();
        if (name) breakdown.set(name, (breakdown.get(name) || 0) + 1);
      }
    }
  const supplierText = [...breakdown].map(([name, n]) => name + ' ' + n + ' 条');
  return (
    <>
      <div className="syd-metrics">
        <b>
          {groups.length} 份计划 · 已选 {count} 条需求
        </b>
        <span className={missing ? 'syd-attention' : ''}>
          {auto} 条已推荐 · {missing} 条待处理
        </span>
      </div>
      {supplierText.length > 0 && (
        <div className="syd-quiet" aria-label="供应商分配">
          {supplierText.slice(0, 3).join('　')}
          {supplierText.length > 3 && (
            <details>
              <summary>另外 {supplierText.length - 3} 家</summary>
              {supplierText.slice(3).join('　')}
            </details>
          )}
        </div>
      )}
      {total > count && <p className="syd-warn">本次跳过 {total - count} 条，保留待采。展开全部可恢复。</p>}
      <div className="syd-actions">
        <button aria-expanded={all} onClick={() => expand(!all)}>
          {all ? '仅看异常明细' : '查看或调整全部（' + total + '）'}
        </button>
        {all && <button onClick={() => view(!inspect)}>{inspect ? '收起行选择' : '选择生成范围'}</button>}
      </div>
      <datalist id="syd-vendors">
        {vendors.map((s) => (
          <option key={s}>{s}</option>
        ))}
      </datalist>
      <div className="syd-review">
        {groups.map((g) => {
          const { plan, choices, drafts, selected } = g;
          const byNum = new Map(plan.lines.map((l) => [String(l.n), l]));
          const visible = rows(g).filter((c) => all || pending(g, c) || g.changed.includes(String(c.n)));
          const toggle = (k: string) =>
            change(g, {
              selected: selected.includes(k) ? selected.filter((x) => x !== k) : [...selected, k],
            });
          return (
            <div key={plan.no} className="syd-group">
              <div className="syd-spread">
                <b>{plan.no}</b>
                <span className="syd-quiet">
                  {choices.matches.length
                    ? '已选 ' + selected.length + ' / ' + choices.matches.length
                    : plan.lines.some((l) => Number(l.remaining) > 0)
                      ? '本次未选明细，可在对话中追加'
                      : '无待采需求'}
                </span>
              </div>
              {all && inspect && (
                <div className="syd-scope">
                  <button onClick={() => change(g, { selected: choices.matches.map((c) => String(c.n)) })}>
                    全选
                  </button>
                  <button onClick={() => change(g, { selected: [] })}>清空选择</button>
                  {choices.matches.map((c) => {
                    const k = String(c.n),
                      l = byNum.get(k)!;
                    return (
                      <label key={k}>
                        <input type="checkbox" checked={selected.includes(k)} onChange={() => toggle(k)} />第{' '}
                        {k} 行 {l.name}　{l.spec}　{l.remaining}
                        {l.unit}
                      </label>
                    );
                  })}
                </div>
              )}
              {all &&
                !inspect &&
                choices.matches
                  .filter((c) => !selected.includes(String(c.n)))
                  .map((c) => (
                    <button key={c.n} onClick={() => toggle(String(c.n))}>
                      恢复第 {c.n} 行 · {byNum.get(String(c.n))?.name}
                    </button>
                  ))}
              {visible.map((c) => {
                const k = String(c.n);
                return (
                  <OrderLine
                    key={k}
                    line={byNum.get(k)!}
                    info={c}
                    draft={drafts[k]!}
                    fields={choices.fields}
                    suppliers={choices.suppliers}
                    skip={() => toggle(k)}
                    patch={(p: Partial<Draft>) => {
                      const before = drafts[k]!;
                      const keep =
                        p.link === undefined &&
                        (!p.rows || (p.rows.length === 1 && p.rows[0]?.vendor === before.rows[0]?.vendor));
                      change(g, {
                        drafts: { ...drafts, [k]: { ...before, ...p, bulk: keep && before.bulk } },
                        changed: g.changed.includes(k) ? g.changed : [...g.changed, k],
                      });
                    }}
                  />
                );
              })}
              {!!selected.length && plan.warning && (
                <label className="syd-warn">
                  <input
                    type="checkbox"
                    checked={g.checked}
                    onChange={(e) => change(g, { checked: e.target.checked })}
                  />
                  已核对计划提示　{plan.warning}
                </label>
              )}
            </div>
          );
        })}
      </div>
      {names.length > 0 && (
        <label className="syd-warn">
          <input
            type="checkbox"
            checked={add}
            onChange={(e) => { touch(); accept(e.target.checked ? groups : undefined); }}
          />
          确认新增供应商　{names.join('、')}
        </label>
      )}
      {missing > 0 && (
        <p className="syd-quiet">请处理缺少的供应商、数量、必填字段或相似记录。暂不处理的行保留待采。</p>
      )}
      {!count && <p className="syd-quiet">本次没有选中可生成台账的明细。</p>}
      {loading && <p role="status">正在校验分配、数量和重复台账…</p>}
      {error && (
        <div className="syd-warn" role="alert">
          {error} <button onClick={() => expand(true)}>核对全部</button>{' '}
          <button onClick={retry}>重新校验</button>
        </div>
      )}
      {v?.ticket && (
        <>
          {v.warnings?.map((message) => (
            <div key={message} className="syd-warn" role="alert">{message}</div>
          ))}
          {single && (
            <p aria-label="本次入账明细">
              {single[0]} 第 {single[1]} 行 · {single[2]} · {single[5]} · {single[4]} · {single[3]}
            </p>
          )}
          <details>
            <summary>查看生成清单（{summary.length}）</summary>
            <Table
              head={['计划', '行', '品名', '规格', '编码', '处理方式', '供应商 / 原因', '数量']}
              rows={summary.map((r) => {
                const line = groups
                  .find((g) => g.plan.no === r[0])
                  ?.plan.lines.find((l) => String(l.n) === String(r[1]));
                return [...r.slice(0, 3), line?.spec || '—', line?.code || '—', ...r.slice(3)];
              })}
            />
          </details>
          <ApprovalCard
            key={v.ticket}
            approval={{
              id: v.ticket,
              toolName: '核对台账',
              status: 'pending',
              reason: '将新增 ' + created + ' 条台账，关联已有台账 ' + linked + ' 条。',
            }}
            allowLabel="确认生成台账"
            denyLabel="调整分配"
            rememberable={false}
            onDecide={async (allow) => {
              if (!allow) {
                expand(true);
                return;
              }
              await submit(v.ticket!);
              retry();
            }}
          />
        </>
      )}
      {(error || all) && (
        <details>
          <summary>重新加载计划</summary>
          <p>重新读取会清除本次尚未提交的分配。</p>
          <button onClick={refresh}>重新匹配供应商</button>
        </details>
      )}
    </>
  );
}
