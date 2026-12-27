import { ui } from '../state.js';
import { $, esc, modal, toast, link, attr } from '../components/controls.js';
import { send } from '../api/workbench.js';
import { render } from '../workspace/navigation.js';

export const groups = () => ui.state.procurementGroups;
const userList = () => Object.entries(ui.state.purchasers);
const options = (pairs, selected) =>
  pairs
    .map(
      ([id, name]) => `<option value="${esc(id)}" ${id === selected ? 'selected' : ''}>${esc(name)}</option>`,
    )
    .join('');

export function groupFilters(filters, dashboard = false, only = '') {
  const cats = new Set(groups().map((r) => r.name)),
    buyers = new Map(userList());
  for (const item of [...ui.state.plans, ...ui.state.rows]) {
    if (item.purchaseCategory) cats.add(item.purchaseCategory);
    if (item.buyer) buyers.set(item.buyer, item.buyerName);
  }
  function select(k, label, empty, entries) {
    if (only && only !== k) return '';
    const bind = dashboard ? `data-scope="${k}"` : `onchange="filters.${k}=this.value;refine()"`;
    return `<select aria-label="${label}" class="sy-assignee-filter" ${bind}>${options(
      [['', label], ['*', empty], ...entries],
      filters[k],
    )}</select>`;
  }
  return (
    select(
      'purchaseCategory',
      '全部采购类别',
      '未分类',
      [...cats].map((c) => [c, c]),
    ) + select('buyer', '全部负责人', '待分配', [...buyers])
  );
}

export function assignmentFields(row = {}, multi = false) {
  const group = row.purchaseCategory || '',
    buyer = row.buyer || '';
  const cats = groups().map((c) => [c.name, c.name]),
    users = userList();
  if (group && !cats.some((c) => c[0] === group)) cats.push([group, group + '（停用）']);
  if (buyer && !users.some((c) => c[0] === buyer)) users.push([buyer, (row.buyerName || buyer) + '（停用）']);
  return `<label class="field">采购类别<select name="purchaseCategory">${options(
    [['', multi ? '保持原值' : '未分类'], ...cats],
    group,
  )}</select></label>
    <label class="field">采购负责人<select name="buyer">${options(
      [['', multi ? '保持原值' : '待分配'], ...users],
      buyer,
    )}</select></label>`;
}

export function bindAssignment(root = $('dlg'), row = {}, auto = false) {
  const field = (k) => root.querySelector('[name="' + k + '"]');
  const group = field('purchaseCategory'),
    buyer = field('buyer');
  const src = field('src') || root.querySelector('[data-k="src"]');
  const no = field('no') || root.querySelector('[data-k="no"]');
  function remember() {
    row.purchaseCategory = group.value;
    row.buyer = buyer.value;
  }
  function choose() {
    buyer.value = groups().find((c) => c.name === group.value)?.default_purchaser || '';
    remember();
  }
  let manual = !auto || Object.hasOwn(row, 'purchaseCategory');
  group.onchange = () => {
    manual = true;
    choose();
  };
  buyer.onchange = () => {
    manual = true;
    remember();
  };
  function suggest() {
    if (manual) return;
    const source = src?.value.trim(),
      prefix = no?.value
        .trim()
        .toUpperCase()
        .match(/^([A-Z0-9]+)-/)?.[1];
    const matched = groups().filter(
      (c) => (source && [c.source_label, c.name].includes(source)) || (prefix && prefix === c.plan_prefix),
    );
    group.value = matched.length === 1 ? matched[0].name : '';
    choose();
  }
  src?.addEventListener('input', suggest);
  no?.addEventListener('input', suggest);
  suggest();
}
export function assignmentText(d) {
  return (
    esc(d.purchaseCategory || '未分类') + ' · ' + esc(ui.state.purchasers[d.buyer] || d.buyerName || '待分配')
  );
}
export function planOwner(p) {
  return (
    '<div class="between"><span>采购分工　' +
    assignmentText(p) +
    '</span>' +
    link('调整分工', 'assignPlan(' + attr(p.no) + ')') +
    '</div>'
  );
}
export function assignPlan(no) {
  const p = ui.state.plans.find((plan) => plan.no === no);
  const rows = ui.state.rows.filter((row) => row.no === no && ['进行中', '待确认'].includes(row.phase));
  const data = { ...p };
  modal(
    '调整采购分工 · ' + esc(p.no),
    '<div class="grid">' +
      assignmentFields(p) +
      '</div>' +
      '<p>新生成的台账将沿用这份计划的分工。待审核、已归档和已取消的记录保持原样。</p>' +
      (rows.length
        ? `<label class="notice"><input type="checkbox" name="related"> 同时更新关联的 ${rows.length} 条进行中或待确认台账（覆盖现有分工）</label>`
        : ''),
    '保存分工',
    async (form) => {
      const payload = { no, rev: p.rev, purchaseCategory: form.purchaseCategory, buyer: form.buyer };
      if (form.related) payload.related = Object.fromEntries(rows.map((r) => [r.ledger, r.rev]));
      const n = await send('assign_plan', payload);
      $('dlg').close();
      render();
      toast('已保存计划分工' + (n ? '，同步更新 ' + n + ' 条台账' : ''));
    },
  );
  bindAssignment($('dlg'), data);
}
