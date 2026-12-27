import { renderWeKnora } from '../assistant/weknora.js';
import { $, esc, icon, btn, link, tag, cat, toast } from '../components/controls.js';
import { ui } from '../state.js';
import { searchBox, filter, ledgerFilters, dateTools, planViews } from '../filters/search.js';
import { drawList } from '../tables/list.js';
import { edit } from '../ledger/edit.js';
import { sync } from '../api/workbench.js';
import { phaseTabs } from '../ledger/review.js';
import { uploadPlan } from '../plans/import.js';
import { pickPlans } from '../suppliers/selection.js';
import { dashboard } from '../dashboard/home.js';
import { groupFilters } from '../forms/assignment.js';
import { active, placed, waiting, pending, risk, over, soon, rules as dashboardRules } from '../dashboard/metrics.js';
const uid = () => Math.random().toString(36).slice(2, 11);
function entry(p, l) {
  return {
    ...l,
    no: p.no,
    fileNo: p.fileNo || p.no,
    src: p.src,
    date: p.date,
    id: uid(),
    amount: l.qty,
    eta: l.due,
    vendor: '',
    contract: '',
    price: '',
    oa: '',
    ...(ui.state.initial_progress || { order: '未下单', arr: '未到货', pay: '未付款', bill: '未结' }),
    memo: '',
    category: cat(l.name),
    logs: [],
  };
}

const menu = ['概览', '采购计划管理', '采购台账管理'],
  mi = ['LayoutDashboard', 'ClipboardList', 'BookOpenText', 'Bot'],
  get = (id) => ui.state.rows.find((r) => r.id === id),
  plan = (no) => ui.state.plans.find((p) => p.no === no),
  linked = (no, n) => plan(no)?.lines.find((l) => l.n === n)?.progress === '已生成',
  count = (p) => p.lines.filter((l) => linked(p.no, l.n)).length;
function collapse() {
  document.body.classList.toggle('slim');
}
function go(p, f = {}, options = {}) {
  if ($('dlg').open) $('dlg').close();
  ui.page = p;
  ui.section = options.section || 0;
  ui.byLine = !!options.byLine;
  ui.dates = options.dates || { key: '', from: '', to: '' };
  history.replaceState(null, '', ['#home','#plans','#ledger'][p]);
  ui.filters = f;
  ui.q = '';
  ui.idx = 1;
  ui.selected.clear();
  ui.expanded = !!(f.buyer || f.category || f.no || f.vendor || f.pay || f.bill || f.arr);
  if (innerWidth <= 1060) document.body.classList.remove('slim');
  render();
  scrollTo(0, 0);
}
// WeKnora writes through MCP outside the workbench's normal save cycle.
async function refreshAfterAssistant() {
  try {
    if (await sync({ background: true })) render();
  } catch (e) {
    toast('未能更新采购数据，请点击“刷新数据”重试。');
  }
}
function render() {
  const today = ui.state.today;
  $('side').innerHTML =
    `<div class="brand"><svg width="36" height="36" viewBox="0 0 40 40"><path d="M11 3h27l-6 9H14l-3 4H2z" fill="#82ccff"/><path d="M2 16h28l7 8H9z" fill="#4787ff"/><path d="M37 24l-9 13H1l6-9h18l3-4" fill="#3372ff"/></svg><span>森远采购</span></div><span class="group">工作空间</span><nav>${menu.map((t, i) => (`<button class="${ui.page === i ? 'on' : ''}" title="${t}" onclick="go(${i})">${icon(mi[i], 19)}<span>${t}</span>${i === 3 ? '<em>待开放</em>' : ''}</button>`)).join('')}</nav><svg class="sky" viewBox="0 0 210 160" fill="none" stroke="#46658d" stroke-width=".8"><path d="M-3 66l52-30 46 26 25-14 97 56M-6 84l55-31 42 24 29-17 94 53M49 53v55M120 60v36M0 136l49-28 62 35M-2 156l67-39M16 161l61-35M6 102l30-18v12L6 114zM6 105l30-18M15 97v11m10-17v11M56 67l27 15v19L56 86zM65 72v19m9-14v19M56 76l27 15M-10 70l59-34v-8L0 55M120 48v-7l93 54M152 60V20l15 8v41M152 20l8-4 15 8v49m-8-45 8-4M183 79V37l14 7v43M183 37l7-4 14 7v52m-7-48 7-4" opacity=".62"/><path fill="#1b3457" d="M91 100l37-21 47 26-36 22zM91 100v24l48 27v-24zM139 127l36-22v24l-36 22z"/><path d="M99 106v20m8-16v20m8-15v20m8-15v19m8-14v19m14-15 24-14v14l-24 14zM104 93l47 27m-35-34 47 27M56 151l36-21m71 18 48-28"/></svg><div class="foot">${btn('<span>退出登录</span>', 'logout()', 'ArrowLeft')}</div>`;
  $('bar').innerHTML =
    `<div class="flex">${btn('<span class="sy-sr-only">展开或收起导航</span>', 'collapse()', 'PanelLeft', 'bare')}<span class="sep hide"></span><b>${menu[ui.page]}</b></div><div class="flex"><span id="statusSave"></span><span class="flex muted date">${icon('CalendarDays', 15)} ${today.replace('-', '年').replace('-', '月')}日　星期${'日一二三四五六'[new Date(today).getUTCDay()]}</span><span class="sep hide"></span>${btn('刷新数据', 'refresh()', 'RefreshCw', 'bare')}<span class="sep"></span><span class="avatar">${esc(ui.state.user.slice(0, 1))}</span><b class="hide">${esc(ui.state.user)}</b></div>`;
  renderWeKnora(refreshAfterAssistant);
  if (ui.page === 0) return dashboard($('view'));
  $('view').innerHTML = listPage();
  drawList();
}
const fresh = r => placed(r) && r.ordered === ui.state.today;
const rules = { 今日下单: fresh, ...dashboardRules };
function listPage() {
  let pl = ui.page === 1,
    a = ui.state.rows;
  return `<div class="title"><div class="flex"><h1>${pl ? '采购计划' : '采购台账'}</h1>${pl ? tag(ui.state.plans.length + ' 份', 'b') : ''}</div><div class="actions">${pl ? btn('导出明细', 'exportPlanLines()', 'Download') + btn('手动新增', 'newPlan()', 'Plus') + btn('导入计划', 'upload()', 'Upload', 'blue') : btn('导出表格', 'exportRows()', 'Download') + (btn('新增记录', 'edit()', 'Plus') + btn('根据计划生成台账', 'generate()', 'FilePlus2', 'blue'))}</div></div>
<section class="panel${pl ? '' : ' sy-ledger-panel'}">${pl ? '<div class="tools">' + planViews() + groupFilters(ui.filters) + searchBox('搜索计划编号、品名或产品编码') + filter('type', '全部进度', ['未生成', '部分生成', '已生成', '未全部生成']) + link('重置', 'go(page)') + '</div>' + dateTools() : phaseTabs() + ledgerFilters(a)}
${pl ? '' : `<div class="tools sy-bulk"><span class="small" id="selected"></span>${btn('批量修改', 'batch()', 'SquarePen')}${btn('关联合同', 'batch(true)', 'Paperclip')}<button type="button" id="bulk-all" hidden onclick="toggleFilteredReview()"></button><button type="button" class="blue" id="bulk-review" disabled onclick="archiveSelected()">批量审核归档</button><span id="sy-datecount" role="status"></span></div>`}
${!pl && ui.section === 2 ? '<div id="pending-hint" class="notice"></div>' : ''}<div id="list"></div></section>`;
}
async function openReview() {
  const p = new URLSearchParams(location.search),
    action = p.get('syTask');
  if (!action) return;
  const no = p.get('no'),
    nums = (p.get('lines') || '').split(',').filter((x) => /^[0-9]+$/.test(x));
  history.replaceState(null, '', location.pathname + location.hash);
  if (action === 'import') {
    go(1);
    await uploadPlan();
    return;
  }
  if (action === 'generate') {
    go(2);
    if (no) {
      const plan = ui.state.plans.find((x) => x.no === no);
      if (!plan || nums.some((n) => !plan.lines.some((l) => String(l.n) === n)))
        return toast('计划或行号已变更，请重新选择。');
    }
    await pickPlans({ nos: no ? [no] : null, numbers: nums.length ? nums : null });
  }
  if (action === 'edit') {
    go(2);
    const row = ui.state.rows.find((x) => x.ledger === p.get('ledger'));
    if (row) edit(row.id);
    else toast('台账不存在或不可见。');
  }
}
async function boot() {
  $('view').innerHTML = '<div class="empty">正在加载采购数据…</div>';
  try {
    await sync();
    render();
    await openReview();
  } catch (e) {
    $('view').innerHTML =
      '<div class="empty">' +
      esc(e.message) +
      btn('重新加载', 'location.reload()') +
      btn('重新登录', 'logout()') +
      '</div>';
  }
}
export {
  uid,
  entry,
  menu,
  mi,
  get,
  plan,
  linked,
  count,
  collapse,
  go,
  render,
  active,
  placed,
  waiting,
  pending,
  risk,
  over,
  soon,
  fresh,
  rules,
  listPage,
  openReview,
  boot,
};
