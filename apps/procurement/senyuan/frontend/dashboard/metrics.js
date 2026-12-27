// Dashboard totals and drill-through use the same predicates and the same permission-filtered snapshot.
export const inScope = (r, f) =>
  ['purchaseCategory', 'buyer'].every((k) => !f[k] || (f[k] === '*' ? !r[k] : f[k] === r[k]));
export const active = (r) => !['已归档', '已取消'].includes(r.phase) && r.order !== '已取消';
export const placed = (r) => ['部分下单', '已下单'].includes(r.order);
export const waiting = (r) => active(r) && ['未下单', '部分下单'].includes(r.order);
export const pending = (r) => active(r) && placed(r) && r.arr !== '已到货';
const dated = (r) => Number.isInteger(r.dueDays);
export const risk = (r) => pending(r) && dated(r) && r.dueDays <= 3;
export const over = (r) => risk(r) && r.dueDays < 0;
export const soon = (r) => risk(r) && r.dueDays >= 0;
const noOrder = (r) => active(r) && r.order === '未下单' && r.arr !== '已到货' && dated(r);
const atRisk = (r) =>
  risk(r) || rules['4–7 天到期'](r) || rules.超期未下单(r) || rules.临期待下单(r) || rules.交期待补(r);
export const rules = {
  待下单: waiting,
  待到货: pending,
  交付风险: risk,
  已逾期: over,
  即将到期: soon,
  '4–7 天到期': (r) => pending(r) && dated(r) && r.dueDays >= 4 && r.dueDays <= 7,
  超期未下单: (r) => noOrder(r) && r.dueDays < 0,
  临期待下单: (r) => noOrder(r) && r.dueDays >= 0 && r.dueDays <= 7,
  交期待补: (r) => active(r) && (placed(r) || r.order === '未下单') && r.arr !== '已到货' && !dated(r),
  交付关注: atRisk,
  已到货: (r) => active(r) && r.arr === '已到货',
  待付款: (r) => active(r) && r.pay !== '已付款',
  发票待结: (r) => active(r) && r.bill !== '已结',
  到货待付款: (r) => rules.已到货(r) && rules.待付款(r),
  到货发票待结: (r) => rules.已到货(r) && rules.发票待结(r),
  缺少合同: (r) => active(r) && !r.contract,
  供应商待补: (r) => active(r) && !r.vendor,
  有效明细: active,
  已下单明细: (r) => r.phase !== '已取消' && placed(r),
  已完成: (r) =>
    ['已归档', '待审核'].includes(r.phase) &&
    r.order !== '已取消' &&
    r.arr === '已到货' &&
    r.pay === '已付款' &&
    r.bill === '已结',
  参与统计: (r) => r.phase !== '已取消' && r.order !== '已取消',
};

// The ranking and its ledger drill-through share the same status filter.
export const supplierFilters = {
  历史采购: '参与统计',
  当前待交付: '待到货',
  逾期未交付: '已逾期',
};

export function rankSuppliers(rows, mode) {
  const include = rules[supplierFilters[mode]];
  const counts = new Map();
  for (const r of rows) {
    if (!r.vendor || !include(r)) continue;
    counts.set(r.vendor, (counts.get(r.vendor) || 0) + 1);
  }
  return Array.from(counts, ([name, count]) => ({ name, count })).sort(
    (a, b) => b.count - a.count || a.name.localeCompare(b.name, 'zh-CN'),
  );
}

export const offset = (iso, days) => new Date(Date.parse(iso) + days * 86400000).toISOString().slice(0, 10);
export function period(today, mode, from, to) {
  if (mode === '自定义') return { from, to };
  if (mode === '本月') return { from: today.slice(0, 8) + '01', to: today };
  const weekday = (new Date(today).getUTCDay() + 6) % 7;
  return { from: offset(today, mode === '本周' ? -weekday : 0), to: today };
}
export const events = [
  ['新增计划', '份', 'ClipboardList', 'createdDay'],
  ['新增台账', '条', 'BookOpenText', 'generatedDay'],
  ['下单登记', '条', 'ShoppingCart', 'ordered'],
  ['到货登记', '条', 'PackageCheck', 'received'],
];
export function eventsFor(plans, rows, from, to) {
  const within = (d) => d && d >= from && d <= to;
  return events.map(([, , , key], i) => (i === 0 ? plans : rows).filter((r) => within(r[key])).length);
}

export function timeline(plans, rows, end, n) {
  const monthly = n === 12;
  const [y, m] = end.split('-').map(Number);
  const buckets = new Map();
  for (let i = n - 1; i >= 0; i--) {
    const from = monthly ? new Date(Date.UTC(y, m - 1 - i, 1)).toISOString().slice(0, 10) : offset(end, -i);
    const to =
      monthly && i ? new Date(Date.UTC(y, m - i, 0)).toISOString().slice(0, 10) : monthly ? end : from;
    buckets.set(from.slice(0, monthly ? 7 : 10), { from, to, values: events.map(() => 0) });
  }
  events.forEach(([, , , key], i) => {
    for (const record of i === 0 ? plans : rows) {
      const day = record[key];
      if (!day || day > end) continue;
      const bucket = buckets.get(day.slice(0, monthly ? 7 : 10));
      if (bucket) bucket.values[i]++;
    }
  });
  return [...buckets.values()];
}

export function summary(state, filters, range) {
  const plans = state.plans.filter((p) => inScope(p, filters)),
    rows = state.rows.filter((r) => inScope(r, filters));
  const count = eventsFor(plans, rows, range.from, range.to);
  const pendingLines = plans.reduce((n, p) => n + p.lines.filter((l) => l.progress !== '已生成').length, 0);
  const groups = new Map();
  const groupFor = (r) => {
    const key = JSON.stringify([r.purchaseCategory, r.buyer]);
    if (!groups.has(key))
      groups.set(key, {
        group: r.purchaseCategory,
        buyer: r.buyer,
        person: r.buyerName,
        lines: 0,
        total: 0,
        ordered: 0,
        pending: 0,
        risks: 0,
        done: 0,
        split: [0, 0, 0, 0],
        quantities: new Map(),
      });
    return groups.get(key);
  };
  for (const p of plans) groupFor(p).lines += p.lines.length;
  const warnings = [];
  let priced = 0,
    missing = 0,
    cents = 0n;
  for (const r of rows) {
    if (!rules.参与统计(r)) continue;
    const g = groupFor(r);
    g.total++;
    if (placed(r)) g.ordered++;
    if (pending(r)) g.pending++;
    if (atRisk(r)) {
      warnings.push(r);
      g.risks++;
    }
    if (rules.已完成(r)) g.done++;
    // One bucket per live row. Partially ordered rows stay in the order queue.
    if (active(r)) g.split[waiting(r) ? 0 : pending(r) ? 1 : r.phase === '待审核' ? 3 : 2]++;
    if (r.qtyValue && Number(r.qtyValue) > 0) {
      const unit = r.qtyUnit || '（无单位）';
      g.quantities.set(unit, (g.quantities.get(unit) || 0) + Number(r.qtyValue));
    }
    if (!placed(r)) continue;
    if (r.ordered && r.ordered >= range.from && r.ordered <= range.to) {
      if (r.estimated == null || r.order === '部分下单') missing++;
      else {
        priced++;
        cents += BigInt(r.estimated.replace('.', ''));
      }
    }
  }
  return {
    plans,
    rows,
    count,
    pendingLines,
    groups: [...groups.values()].sort((a, b) => b.risks - a.risks || b.total - a.total),
    warnings: warnings.sort((a, b) => (a.dueDays ?? Infinity) - (b.dueDays ?? Infinity)),
    priced,
    missing,
    cents,
  };
}
