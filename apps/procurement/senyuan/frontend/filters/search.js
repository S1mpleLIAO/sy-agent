import { $, esc, icon, btn, link, opt, uniq, cats, stages, labels } from '../components/controls.js';
import { inScope } from '../dashboard/metrics.js';
import { groupFilters } from '../forms/assignment.js';
import { ui } from '../state.js';
import { count, render, rules } from '../workspace/navigation.js';
import { extensions, extKey, extFilters } from '../forms/extra-fields.js';
import { drawList } from '../tables/list.js';
import { phaseList, displayUser } from '../ledger/review.js';
const searchBox = (t) =>
  `<label class="search">${icon('Search', 16)}<input type="search" id="query" placeholder="${t}" value="${esc(ui.q)}" oninput="findEntry(this.value)"></label>`;
function filter(k, t, arr) {
  return `<select style="max-width:175px" aria-label="${t}" onchange="filters.${k}=this.value;refine()"><option value="">${t}</option>${opt(arr, ui.filters[k])}</select>`;
}
function refine() {
  ui.selected.clear();
  ui.idx = 1;
  drawList();
}
function supplierFilter(rows) {
  const counts = new Map();
  for (const r of rows) {
    let v = r.vendor || r.sheet;
    if (v) counts.set(v, (counts.get(v) || 0) + 1);
  }
  const names = uniq([...counts.keys(), ...ui.suppliers]).sort((a, b) => a.localeCompare(b, 'zh-CN'));
  return (
    '<select style="max-width:190px" aria-label="全部供应商" onchange="filters.vendor=this.value;refine()"><option value="">全部供应商</option>' +
    names
      .map(
        (n) =>
          '<option value="' +
          esc(n) +
          '"' +
          (n === ui.filters.vendor ? ' selected' : '') +
          '>' +
          esc(n) +
          (counts.has(n) ? '（' + counts.get(n) + '）' : '') +
          '</option>',
      )
      .join('') +
    '</select>'
  );
}
function findEntry(value) {
  ui.q = value;
  refine();
}
const match = (r, s) =>
  !s ||
  Object.entries(r).some(([k, v]) => k !== 'rawBook' && typeof v === 'string' && v.toLowerCase().includes(s));
function pstate(p) {
  let n = count(p);
  return n === p.lines.length
    ? '已生成'
    : n || p.lines.some((l) => l.progress === '部分生成')
      ? '部分生成'
      : '未生成';
}

const traceKeys = [
  'source',
  'sheet',
  'line',
  'path',
  'method',
  'prior',
  'basis',
  'approver',
  'approved',
  'unknown',
  'cause',
  'explain',
];
const planHeaders = {
  no: '计划编号',
  date: '计划日期',
  importDay: '导入日期',
  createdDay: '录入日期',
  n: '序号',
  name: '品名',
  spec: '规格／材质',
  qty: '需求数量',
  due: '计划供货时间',
  code: '产品编码',
  src: '出处',
  purchaseCategory: '采购类别', buyerName: '采购负责人',
  note: '计划备注',
  progress: '生成进度',
};
const dateChoices = () =>
  ui.page === 1
    ? { importDay: '导入日期', date: '计划日期', due: '计划供货时间', createdDay: '录入日期（含手动）' }
    : {
        generatedDay: '台账生成日期',
        date: '计划日期',
        due: '计划供货时间',
        eta: '预计供货时间',
        ordered: '下单日期',
        received: '到货登记日期',
        importDay: '历史导入日期',
      };
const dateKey = () => ui.dates.key || (ui.page === 1 ? 'importDay' : 'generatedDay');
function localDay(offset = 0) {
  const [y, m, d] = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  })
    .format(new Date())
    .split('-')
    .map(Number);
  return new Date(Date.UTC(y, m - 1, d + offset)).toISOString().slice(0, 10);
}
function ledgerFilters(a) {
  const more = ['order', 'arr', 'pay', 'bill', 'no', 'src'];
  const n = ['category','buyer',...more].filter((k) => ui.filters[k]).length + extensions().filter((f) => ui.filters[extKey(f)]).length;
  return (
    '<div class="tools sy-ledger-filter">' +
    searchBox('搜索台账').replace(
      'type="search"',
      'type="search" title="搜索台账号、计划编号、供应商、品名或合同"',
    ) +
    supplierFilter(a) +
    groupFilters(ui.filters,false,'purchaseCategory') +
    filter('type', '全部进度', Object.keys(rules)) +
    dateTools() +
    btn(
      (ui.expanded ? '收起筛选' : '更多筛选') + (n ? ' · ' + n : ''),
      'expanded=!expanded;render()',
      'SlidersHorizontal',
      'sy-more',
    ) +
    link('重置', 'go(page)') +
    '</div>' +
    (ui.expanded
      ? '<div class="tools sy-optional">' +
        groupFilters(ui.filters,false,'buyer') + filter('category', '全部物料类别', cats) + more
          .map((k) => filter(k, '全部' + labels[k], !stages[k] ? uniq(a.map((r) => r[k])) : stages[k]))
          .join('') +
        extFilters() +
        '</div>'
      : '')
  );
}
function dateTools() {
  return (
    '<div class="tools sy-dates"><div class="sy-range">' +
    icon('CalendarDays', 17) +
    '<select id="sy-datekind" aria-label="日期类型" onchange="dates.key=this.value;refine()">' +
    Object.entries(dateChoices())
      .map(
        ([k, t]) => '<option value="' + k + '" ' + (dateKey() === k ? 'selected' : '') + '>' + t + '</option>',
      )
      .join('') +
    '</select>' +
    '<input id="sy-from" type="date" aria-label="开始日期" title="开始日期（含当天）" value="' +
    ui.dates.from +
    '" onchange="dates.from=this.value;refine()"><span>至</span><input id="sy-to" type="date" aria-label="结束日期" title="结束日期（含当天）" value="' +
    ui.dates.to +
    '" onchange="dates.to=this.value;refine()"></div>' +
    '<div class="sy-presets">' +
    ['今天', '昨天', '本月', '不限日期']
      .map((t, i) => btn(t, 'datePreset(' + i + ')', '', 'sy-when'))
      .join('') +
    '</div>' +
    (ui.page === 1
      ? '<span id="sy-datecount" role="status"></span>'
      : '<select id="sy-quick" aria-label="快捷日期" onchange="datePreset(Number(this.value))"><option value="-1" disabled>自定义</option><option value="0">今天</option><option value="1">昨天</option><option value="2">本月</option><option value="3">不限日期</option></select>') +
    '</div>'
  );
}
function datePreset(i) {
  let start = '',
    end = '';
  if (i === 0 || i === 1) start = end = localDay(-i);
  if (i === 2) {
    const [y, m] = localDay().split('-').map(Number);
    start = localDay().slice(0, 8) + '01';
    end = new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10);
  }
  $('sy-from').value = ui.dates.from = start;
  $('sy-to').value = ui.dates.to = end;
  refine();
}
function badRange() {
  return ui.dates.from && ui.dates.to && ui.dates.from > ui.dates.to;
}
function inDates(r) {
  if (!ui.dates.from && !ui.dates.to) return true;
  const key = dateKey(),
    d = String(
      (ui.page === 2 && key === 'date' ? r.planDateISO : ui.page === 2 && key === 'due' ? r.dueISO : r[key]) ||
        '',
    ).slice(0, 10);
  return (
    /^\d{4}-\d\d-\d\d$/.test(d) && (!ui.dates.from || d >= ui.dates.from) && (!ui.dates.to || d <= ui.dates.to)
  );
}
function planView(val) {
  ui.byLine = val;
  ui.idx = 1;
  ui.selected.clear();
  render();
}
function planViews() {
  return (
    '<div class="tabs sy-views">' +
    btn('按计划', 'planView(false)', '', ui.byLine ? '' : 'on') +
    btn('按明细', 'planView(true)', '', ui.byLine ? 'on' : '') +
    '</div>'
  );
}
const lineProgress = (line) => line.progress || '未生成';
function planMatches() {
  const s = ui.q.trim().toLowerCase(),
    type = ui.filters.type,
    byDue = dateKey() === 'due',
    progressMatches = (state) => (type === '未全部生成' ? state !== '已生成' : state === type),
    result = [];
  for (const p of ui.state.plans) {
    if (!inScope(p, ui.filters) || (!byDue && !inDates(p))) continue;
    if (type && !ui.byLine && !progressMatches(pstate(p))) continue;
    const groupHit = match(p, s);
    const matches = p.lines.filter(
      (l) =>
        (!type || !ui.byLine || progressMatches(lineProgress(l))) &&
        (!byDue || inDates(l)) &&
        (groupHit || match(l, s)),
    );
    if (matches.length) result.push({ p, matches });
  }
  return result;
}
function asLines(groups) {
  return groups.flatMap(({ p, matches }) =>
    matches.map((l) => ({
      ...l,
      no: p.no,
      date: p.date,
      src: p.src, purchaseCategory: p.purchaseCategory, buyer: p.buyer, buyerName: p.buyerName,
      createdAt: p.createdAt,
      importDay: p.importDay,
      createdDay: p.createdDay,
      progress: lineProgress(l),
    })),
  );
}
function ledgerMatches(r, s) {
  return (
    inDates(r) && inScope(r,ui.filters) &&
    match(r, s) &&
    Object.entries(ui.filters).every(
      ([k, v]) => !v || ['purchaseCategory','buyer'].includes(k) || (k === 'type' ? rules[v](r) : (k === 'vendor' ? r.vendor || r.sheet : r[k]) === v),
    )
  );
}
function filtered() {
  if (ui.page === 1) {
    const groups = planMatches();
    return ui.byLine ? asLines(groups) : groups.map((g) => g.p);
  }
  const s = ui.q.trim().toLowerCase();
  return ui.state.rows.filter((r) => (!ui.section || r.phase === phaseList[ui.section]) && ledgerMatches(r, s));
}
function stampCell(r, pl) {
  const time = r.createdAt || '',
    day = pl ? r.importDay : r.generatedDay;
  const note = day ? time.slice(11, 19) : pl ? '手动创建' : '历史导入';
  const tip = day
    ? (pl ? '导入时间' : '台账生成时间') + ' ' + time
    : pl
      ? '手动创建于 ' + time
      : '原台账生成日期未知，导入系统时间 ' + time;
  return (
    '<td title="' +
    esc(tip) +
    '" class="sy-stamp">' +
    esc(day || '—') +
    '<small>' +
    esc(day ? note : note + ' ' + (r.createdDay || '')) +
    '</small></td>'
  );
}
function traceInfo(r) {
  const cells = traceKeys
    .filter((k) => r[k] !== '' && r[k] != null)
    .map(
      (k) =>
        '<div><small>' +
        labels[k] +
        '</small><div>' +
        esc(k === 'approver' ? displayUser(r[k]) : r[k]) +
        '</div></div>',
    )
    .join('');
  return (
    '<div class="sy-clock">' +
    esc(r.importDay ? '历史台账导入时间　' : '台账生成时间　') +
    esc(r.createdAt || '未记录') +
    (r.importDay ? '<small>　原始生成时间未知</small>' : '') +
    '</div><details class="item sy-trace"><summary>来源、归档与待确认信息</summary><div class="grid">' +
    cells +
    '</div></details>'
  );
}
function dateSummary(groups, rows) {
  const el = $('sy-datecount');
  el.classList.toggle('sy-range-error', !!badRange());
  el.textContent = badRange()
    ? '开始日期不能晚于结束日期'
    : ui.page === 1
      ? groups.length + ' 份计划 · ' + groups.reduce((n, t) => n + t.matches.length, 0) + ' 条明细'
      : rows.length + ' 条台账';
  if (ui.page === 1 && !ui.byLine && !badRange() && groups.length)
    el.innerHTML += '　' + link('查看匹配明细', 'planView(true)');
  if (ui.page === 2) {
    const s = ui.q.trim().toLowerCase(),
      nums = phaseList.map(() => 0);
    for (const r of ui.state.rows)
      if (ledgerMatches(r, s)) {
        nums[0]++;
        const n = phaseList.indexOf(r.phase);
        if (n > 0) nums[n]++;
      }
    document
      .querySelectorAll('.phase-tabs button')
      .forEach((e, i) => (e.textContent = phaseList[i] + ' ' + nums[i]));
  }
  const t = localDay(),
    prev = localDay(-1),
    [year, month] = t.split('-').map(Number);
  const active = [
    ui.dates.from === t && ui.dates.to === t,
    ui.dates.from === prev && ui.dates.to === prev,
    ui.dates.from === t.slice(0, 8) + '01' &&
      ui.dates.to === new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10),
    !ui.dates.from && !ui.dates.to,
  ];
  if ($('sy-quick')) $('sy-quick').value = String(active.indexOf(true));
  document.querySelectorAll('.sy-when').forEach((b, i) => b.setAttribute('aria-pressed', String(active[i])));
}
export {
  searchBox,
  filter,
  refine,
  supplierFilter,
  findEntry,
  match,
  pstate,
  traceKeys,
  planHeaders,
  dateChoices,
  dateKey,
  localDay,
  ledgerFilters,
  dateTools,
  datePreset,
  badRange,
  inDates,
  planView,
  planViews,
  planMatches,
  asLines,
  ledgerMatches,
  filtered,
  stampCell,
  traceInfo,
  dateSummary,
};
