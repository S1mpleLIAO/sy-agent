import { useEffect, useState } from 'react';
import './Senyuan.css';
type Obj = Record<string, any>;
import { historyRequest, type Transcript } from './history';
function table(data: Obj[], headers: string[], keys: string[], open?: (r: Obj) => void) {
  return (
    <div className="sy-scroll">
      <table>
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.map((r, i) => (
            <tr key={i}>
              {keys.map((k, j) => (
                <td key={k}>
                  {j === 0 && open ? <button onClick={() => open(r)}>{r[k]}</button> : String(r[k] || '—')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function Chart({ items }: { items: Obj[] }) {
  const [style, set] = useState('条形');
  const colors = ['#2864df', '#0a9887', '#ed922c', '#9864e3', '#cc5277', '#8193ba'];
  const a = items.slice(0, 5);
  if (items.length > 5) a.push({ label: '其余分组', count: items.slice(5).reduce((n, r) => n + r.count, 0) });
  const max = Math.max(...a.map((x) => x.count)),
    total = a.reduce((n, r) => n + r.count, 0);
  let end = 0;
  const stops = a
    .map((x, i) => {
      const start = end;
      end += (x.count / total) * 100;
      return colors[i] + ' ' + start + '% ' + end + '%';
    })
    .join(',');
  return (
    <div className="sy-chart">
      <div className="sy-tools">
        {['条形', '折线', '饼图'].map((k) => (
          <button key={k} className={k === style ? 'sel' : ''} onClick={() => set(k)}>
            {k}
          </button>
        ))}{' '}
        按明细条数
      </div>
      {style === '饼图' && <div className="sy-pie" style={{ background: 'conic-gradient(' + stops + ')' }} />}
      {style === '折线' && (
        <svg viewBox="0 0 320 78" height="82">
          <polyline
            fill="none"
            stroke="#2864df"
            strokeWidth="2"
            points={a
              .map((x, i) =>
                [10 + (i * 300) / Math.max(1, a.length - 1), 70 - (60 * x.count) / max].join(','),
              )
              .join(' ')}
          />
          {a.map((x, i) => (
            <circle
              key={i}
              fill={colors[i]}
              r="4"
              cx={10 + (i * 300) / Math.max(1, a.length - 1)}
              cy={70 - (60 * x.count) / max}
            />
          ))}
        </svg>
      )}
      {a.map((x, i) => (
        <div className="sy-strip" key={i}>
          <span title={x.label}>{x.label}</span>
          <i
            style={{ width: style === '条形' ? (x.count / max) * 100 + '%' : '8px', background: colors[i] }}
          />
          <b>{x.count}</b>
        </div>
      ))}
    </div>
  );
}
export function Senyuan({ thread }: { thread?: string }) {
  const [items, setItems] = useState<Obj[]>([]);
  const [before, setBefore] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState(false);
  async function read(cursor?: string | null) {
    if (!thread) return;
    setBusy(true);
    setFailure(false);
    try {
      const page = await historyRequest<Transcript>(thread, '', cursor);
      setItems((old) => (cursor ? [...page.items, ...old] : page.items));
      setBefore(page.next);
    } catch {
      setFailure(true);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void read();
  }, [thread]);
  return (
    <div className="sy-proc">
      <div className="sy-feed">
        <h3>旧版采购记录</h3>
        <p>仅供回看。请在智能对话中开始新的查询。</p>
        {!thread && <p>从历史列表中选择一段对话。</p>}
        {busy ? (
          <p>正在读取…</p>
        ) : failure || before ? (
          <button onClick={() => read(before)}>{failure ? '重试' : '查看更早的问答'}</button>
        ) : null}
        {items.map((r, i) => {
          const pl = r.scope === 'plan',
            t = r.totals;
          return (
            <div key={i} className="sy-turn">
              {r.historical && (
                <time className="sy-stamp">
                  {new Date(r.at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })} ·
                  历史记录
                </time>
              )}
              {r.historyError && <p role="alert">{r.historyError}</p>}
              {r.question && <div className="sy-bubble">{r.question}</div>}
              {r.error ? (
                <p role="alert">{r.error}</p>
              ) : r.note ? (
                <p>{r.note}</p>
              ) : (
                <>
                  <strong>
                    {r.approx ? '相似结果，仅供参考' : pl ? r.planCount + ' 份计划' : '精确结果'} · {r.count}{' '}
                    条
                  </strong>
                  <p>
                    {r.agent} · {r.terms.join(' / ')}
                  </p>
                  {!pl && t && (
                    <p>
                      已知单价与数量的金额合计 {t.amount} 元，覆盖 {t.valid}/{t.count} 条
                      {t.count ? '（' + ((100 * t.valid) / t.count).toFixed(1) + '%）' : ''}，缺失或无效{' '}
                      {t.count - t.valid} 条。涉及 {r.contracts} 个合同号。{t.qty && '采购数量 ' + t.qty}
                    </p>
                  )}
                  {!!r.prices?.length && (
                    <>
                      <h4>历史单价 · 同规格、编码及单位分别计算</h4>
                      {table(
                        r.prices,
                        [
                          '物料 / 规格 / 编码 / 图号 / 单位',
                          '有效样本',
                          '最低',
                          '最高',
                          '均价',
                          '最近',
                          '计划日期',
                          '报价变化',
                        ],
                        ['label', 'n', 'low', 'high', 'mean', 'last', 'day', 'delta'],
                      )}
                      <p>
                        按计划日期排序，税费和运费条件请核对原合同。共 {r.priceCount} 组，最多展示 60 组。
                      </p>
                    </>
                  )}
                  {!!r.groups?.length && (
                    <>
                      <Chart items={r.groups} />
                      {table(
                        r.groups,
                        ['分组', '条数', '数量', '有效金额', '覆盖条数'],
                        ['label', 'count', 'qty', 'amount', 'valid'],
                      )}
                      <p>共 {r.groupCount} 组，最多展示 160 组。</p>
                    </>
                  )}
                  {!!r.rows.length &&
                    table(
                      r.rows,
                      pl
                        ? ['计划编号', '序号', '品名', '规格', '需求', '剩余', '进度', '计划供货', '图号']
                        : [
                            '台账编号',
                            '品名',
                            '供应商',
                            '规格',
                            '采购数量',
                            '单价',
                            '预计供货',
                            '到货',
                            '付款',
                            '发票',
                            '合同号',
                            ...(r.historical ? [] : ['附件']),
                          ],
                      pl
                        ? ['no', 'n', 'name', 'spec', 'qty', 'remaining', 'progress', 'due', 'drawing']
                        : [
                            'ledger',
                            'name',
                            'vendor',
                            'spec',
                            'amount',
                            'price',
                            'eta',
                            'arr',
                            'pay',
                            'bill',
                            'contract',
                            ...(r.historical ? [] : ['file']),
                          ],
                    )}
                  {r.count > 12 && <p>保留了当时查询的首页 12 条明细。</p>}
                </>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
