// Run in the backend container with the application mounted at apps/senyuan.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const source = readFileSync(
  process.argv[2] || 'apps/procurement/senyuan/frontend/dashboard/metrics.js',
  'utf8',
);
const { events, rules, summary, period, timeline, inScope, supplierFilters, rankSuppliers } = await import(
  'data:text/javascript;base64,' + Buffer.from(source).toString('base64')
);

const row = {
  order: '已下单',
  arr: '未到货',
  phase: '进行中',
  buyer: 'buyer1',
  purchaseCategory: '液压类',
  vendor: '测试甲',
};
const tests = [
  [-1, '已逾期'],
  [0, '即将到期'],
  [3, '即将到期'],
  [4, '4–7 天到期'],
  [7, '4–7 天到期'],
  [8, null],
  [null, '交期待补'],
];
for (const [dueDays, key] of tests) {
  const r = { ...row, dueDays };
  assert.equal(rules.交付关注(r), Boolean(key));
  if (key) assert.equal(rules[key](r), true);
  for (const other of [{ phase: '已归档' }, { phase: '已取消' }, { order: '已取消' }, { arr: '已到货' }])
    assert.equal(rules.交付关注({ ...r, ...other }), false);
}
const late = { ...row, dueDays: -2, order: '未下单' };
assert.ok(rules.超期未下单(late) && !rules.已逾期(late) && !rules.临期待下单(late));
assert.ok(rules.临期待下单({ ...late, dueDays: 7 }));
assert.ok(!inScope(row, { buyer: '*' }) && inScope({ ...row, buyer: '' }, { buyer: '*' }));
assert.equal(period('2026-01-04', '本周').from, '2025-12-29');
assert.equal(period('2026-01-05', '本周').from, '2026-01-05');
const today = '2026-01-05',
  range = period(today, '今天');
assert.deepEqual(
  events.map(([label, unit]) => label + '/' + unit),
  ['新增计划/份', '新增台账/条', '下单登记/条', '到货登记/条'],
);
const plans = [5, 3].map((length) => ({
  createdDay: today,
  lines: Array.from({ length }, () => ({ progress: '未生成' })),
}));
const batch = summary({ plans, rows: [] }, {}, range);
assert.deepEqual(batch.count, [2, 0, 0, 0]);
assert.equal(batch.pendingLines, 8);
for (const span of [7, 30, 12]) {
  assert.deepEqual(timeline(plans, [], today, span).at(-1).values, batch.count);
}
const fixture = {
  plans: [{ ...row, createdDay: today, lines: [{ progress: '部分生成' }, { progress: '已生成' }] }],
  rows: [
    {
      ...row,
      dueDays: -1,
      qtyValue: '10',
      qtyUnit: '件',
      generatedDay: today,
      ordered: today,
      estimated: '12.34',
    },
    {
      ...row,
      order: '部分下单',
      dueDays: 2,
      qtyValue: '3',
      qtyUnit: '个',
      generatedDay: today,
      ordered: today,
      estimated: '9999.00',
    },
    { ...row, order: '已取消', qtyValue: '6', qtyUnit: '件' },
    { ...row, phase: '已归档', order: '未下单', arr: '未到货', importDay: today, generatedDay: '' },
    { ...row, buyer: 'buyer2', generatedDay: today },
  ],
};
const a = summary(fixture, { buyer: 'buyer1' }, range);
assert.deepEqual(a.count, [1, 2, 2, 0]);
assert.equal(a.pendingLines, 1);
assert.equal(a.groups[0].done, 0);
assert.equal(a.groups[0].total, 3);
assert.deepEqual(a.groups[0].split, [1, 1, 0, 0]);
assert.deepEqual(
  [...a.groups[0].quantities],
  [
    ['件', 10],
    ['个', 3],
  ],
);
assert.deepEqual(rankSuppliers(a.rows, '逾期未交付'), [{ name: '测试甲', count: 1 }]);
const historyRows = [
  { ...row, phase: '已归档', order: '待确认' },
  { ...row, phase: '已归档', dueDays: -9 },
  { ...row, order: '未下单' },
  { ...row, arr: '已到货', dueDays: -2 },
  { ...row, order: '部分下单', dueDays: 0 },
  { ...row, phase: '已取消', dueDays: -1 },
  { ...row, phase: '已归档', order: '已取消' },
  { ...row, vendor: '测试乙', dueDays: -2 },
  { ...row, vendor: '测试乙', arr: '部分到货', dueDays: -1 },
  { ...row, vendor: '', sheet: '杂项', dueDays: -4 },
];
const rankings = {
  历史采购: [['测试甲', 5], ['测试乙', 2]],
  当前待交付: [['测试乙', 2], ['测试甲', 1]],
  逾期未交付: [['测试乙', 2]],
};
assert.deepEqual(Object.keys(supplierFilters), Object.keys(rankings));
for (const [mode, expected] of Object.entries(rankings)) {
  const list = rankSuppliers(historyRows, mode);
  assert.deepEqual(list.map((v) => [v.name, v.count]), expected);
  for (const v of list) {
    const entries = historyRows.filter((r) => r.vendor === v.name && rules[supplierFilters[mode]](r));
    assert.equal(entries.length, v.count);
  }
  assert.deepEqual(rankSuppliers([], mode), []);
}
assert.equal(a.cents, 1234n);
assert.equal(a.missing, 1);
assert.deepEqual(timeline(a.plans, a.rows, today, 12).at(-1).values, a.count);
const b = summary(fixture, { buyer: 'buyer1' }, period('2025-12-31', '本月'));
assert.deepEqual(b.count, [0, 0, 0, 0]);
assert.equal(b.warnings.length, 2);
assert.equal(timeline([], [], '2024-03-01', 7).at(-2).from, '2024-02-29');
console.log('PASS dashboard date, scope, split, unit, amount, risk, archive and supplier rules');
