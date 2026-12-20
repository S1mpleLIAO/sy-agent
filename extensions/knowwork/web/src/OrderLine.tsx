import type { Candidate, Draft, Field, Line, Part, Receipt } from './procurementTypes';
const quality: Record<string, string> = {
  exact: '品名、规格及编码一致',
  drawing: '图号匹配',
  no_code: '品名和规格一致，编码不全',
  no_spec: '品名和编码一致，规格不全',
};
export function Table({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <div className="syd-grid">
      <table>
        <thead>
          <tr>
            {head.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((c, j) => (
                <td key={j}>{c || '—'}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function ReceiptRow({ r }: { r: Receipt }) {
  return (
    <div className="syd-receipt">
      <b>
        ✓ {r.plans?.join('、') || r.plan}　
        {r.kind === 'batch_import'
          ? '已批量导入 ' + r.plans?.length + ' 份采购计划'
          : r.kind === 'import'
            ? '已导入采购计划'
            : '新增 ' + (r.ids.length - r.links) + ' 条台账，关联 ' + r.links + ' 条'}
      </b>
      　<small>{r.time}</small>
      {!!r.ids.length && (
        <details>
          <summary>查看台账编号（{r.ids.length}）</summary>
          <div>{r.ids.join('、')}</div>
        </details>
      )}
    </div>
  );
}
export function OrderLine({
  line: l,
  info: c,
  draft: d,
  patch,
  fields,
  suppliers,
  skip,
}: {
  line: Line;
  info: Candidate;
  draft: Draft;
  patch: (p: Partial<Draft>) => void;
  fields: Field[];
  suppliers: string[];
  skip: () => void;
}) {
  const change = (i: number, v: Partial<Part>) =>
    patch({ rows: d.rows.map((r, j) => (j === i ? { ...r, ...v } : r)), over: false, close: false });
  const total = d.rows.reduce((n, r) => n + Number(r.qty), 0);
  const delta = Math.round((total - Number(l.remaining)) * 1e6) / 1e6;
  return (
    <article className="syd-line">
      <div className="syd-spread">
        <b>
          第 {l.n} 行　{l.name} · 待采 {l.remaining}
          {l.unit}
        </b>
        <button type="button" onClick={skip}>
          暂不处理
        </button>
      </div>
      <div className="syd-quiet">
        {l.spec || '未填规格'}　{l.code || '未填编码'}　{l.due || '未填交期'}　{l.note}
      </div>
      {d.reattach && <p className="syd-warn">请重新选择本行补充附件。<button onClick={() => patch({ reattach: false })}>本次不附带</button></p>}
      {(c.flags.length > 0 || !!c.review) && (
        <div className="syd-warn">
          <details>
            <summary>
              {c.flags[0]?.reason || '需复核此行'} · 共 {c.flags.length} 项，展开核对
            </summary>
            {c.flags.map((x, i) => (
              <div key={i}>
                {x.id} {x.reason}　{x.spec} {x.code}
              </div>
            ))}
          </details>
          <label>
            <input type="checkbox" checked={d.review} onChange={(e) => patch({ review: e.target.checked })} />
            我已核对本行异常，保留原明细
          </label>
        </div>
      )}
      {c.possible.length > 0 && (
        <div className="syd-warn">
          <b>同日相似台账，请确认是否同一需求</b>
          {c.possible.map((x) => (
            <label key={x.id}>
              <input
                type="radio"
                disabled={!!x.blocked}
                checked={d.link === x.id}
                onChange={() => patch({ link: x.id, checked: false })}
              />
              关联 {x.id} · {x.vendor}　{x.spec} {x.code}　{x.qty}　{x.day} {x.arrival} {x.contract}{' '}
              {x.blocked && '（' + x.blocked + '）'}
            </label>
          ))}
          <label>
            <input
              type="radio"
              checked={!d.link && d.checked}
              onChange={() => patch({ link: '', checked: true })}
            />
            不同需求，另建台账
          </label>
          {d.link && (
            <label>
              <input
                type="checkbox"
                checked={d.checked}
                onChange={(e) => patch({ checked: e.target.checked })}
              />
              确认是同一采购需求，补充计划关联
            </label>
          )}
        </div>
      )}
      {!d.link && (
        <>
          {c.options.length ? (
            <div className="syd-actions">
              {c.options.map((x) => (
                <button
                  type="button"
                  key={x.vendor}
                  onClick={() => change(0, { vendor: x.vendor })}
                  title={x.id}
                >
                  {x.vendor} · {x.count} 条历史记录{' '}
                  <small>
                    {c.bulkVendor === x.vendor ? '可一键采用 · ' : ''}
                    {quality[x.kind]} · 最近计划 {x.last}
                  </small>
                </button>
              ))}
            </div>
          ) : (
            <small>无可靠推荐，请选择或输入供应商全名。</small>
          )}
          {d.rows.map((r, i) => (
            <div className="syd-actions" key={i}>
              <input
                className="syd-grow"
                aria-label={'第' + l.n + '行供应商' + (i + 1)}
                list="syd-vendors"
                value={r.vendor}
                placeholder="选择或输入供应商"
                onChange={(e) => change(i, { vendor: e.target.value })}
              />
              <input
                type="number"
                aria-label={'第' + l.n + '行数量' + (i + 1)}
                min="0"
                step="any"
                value={r.qty}
                onChange={(e) => change(i, { qty: e.target.value })}
              />
              {l.unit}
              {d.rows.length > 1 && (
                <button
                  onClick={() => patch({ rows: d.rows.filter((_, j) => j !== i), over: false, close: false })}
                >
                  移除
                </button>
              )}
              {r.vendor.trim() && !suppliers.includes(r.vendor.trim()) && <small>新供应商</small>}
            </div>
          ))}
          <div className="syd-actions">
            <button
              disabled={d.rows.length >= 30}
              onClick={() =>
                patch({
                  rows: [...d.rows, { vendor: '', qty: delta < 0 ? String(-delta) : '' }],
                  over: false,
                  close: false,
                })
              }
            >
              ＋ 拆给另一家
            </button>
            <small>
              合计 {Number(total.toFixed(6))} / {l.remaining}
              {l.unit}
            </small>
          </div>
          {delta !== 0 && (
            <div className="syd-warn">
              <input
                placeholder="请填写数量差异原因"
                value={d.reason}
                onChange={(e) => patch({ reason: e.target.value })}
              />
              {delta > 0 ? (
                <label>
                  <input
                    type="checkbox"
                    checked={d.over}
                    onChange={(e) => patch({ over: e.target.checked })}
                  />
                  确认超量 {delta}
                  {l.unit}
                </label>
              ) : (
                <label>
                  <input
                    type="checkbox"
                    checked={d.close}
                    onChange={(e) => patch({ close: e.target.checked })}
                  />
                  剩余 {-delta}
                  {l.unit} 免采（不勾选则保留待采）
                </label>
              )}
            </div>
          )}
          {fields.length > 0 && (
            <details open={fields.some((f) => f.required)}>
              <summary>扩展字段</summary>
              {fields.map((f) => {
                const v = d.extension[f.key] ?? '',
                  set = (val: string) => patch({ extension: { ...d.extension, [f.key]: val } });
                return (
                  <label key={f.key}>
                    {f.label}
                    {f.required ? ' *' : ''}
                    {f.type === 'Select' ? (
                      <select value={v} onChange={(e) => set(e.target.value)}>
                        <option value="">请选择</option>
                        {f.options.map((x) => (
                          <option key={x}>{x}</option>
                        ))}
                      </select>
                    ) : f.type === 'Attach' ? (
                      <input
                        type="file"
                        onChange={(e) => {
                          const files = { ...d.files };
                          if (e.target.files?.[0]) files[f.key] = e.target.files[0];
                          else delete files[f.key];
                          patch({ files, reattach: false });
                        }}
                      />
                    ) : f.type === 'Check' ? (
                      <input
                        type="checkbox"
                        checked={v === '1'}
                        onChange={(e) => set(e.target.checked ? '1' : '0')}
                      />
                    ) : (
                      <input
                        type={
                          f.type === 'Date'
                            ? 'date'
                            : ['Float', 'Int', 'Currency'].includes(f.type)
                              ? 'number'
                              : 'text'
                        }
                        value={v}
                        onChange={(e) => set(e.target.value)}
                      />
                    )}
                  </label>
                );
              })}
            </details>
          )}
        </>
      )}
    </article>
  );
}
