import { ui } from '../state.js';
import { esc, icon, tag, toast, modal } from '../components/controls.js';
import { groupFilters } from '../forms/assignment.js';
import { go } from '../workspace/navigation.js';
import { edit } from '../ledger/edit.js';
import { detail } from '../plans/details.js';
import { uploadPlan } from '../plans/import.js';
import {
  events, period, summary, rules, timeline, offset, supplierFilters, rankSuppliers,
} from './metrics.js';

const state = {
  purchaseCategory: '',
  buyer: '',
  period: '今天',
  from: '',
  to: '',
  trend: '7 天',
  risk: '交付关注',
  rank: '历史采购',
};
const colors = ['#2463ec', '#29a2bd', '#e99027', '#199871'];
const fmt = (n) => n.toLocaleString('zh-CN', { maximumFractionDigits: 6 });
const cell = (text) => `<td title="${esc(text)}">${esc(text || '—')}</td>`;
const day = (iso) => iso.slice(5).replace('-', '/');
const empty = (text) => `<div class="home-empty">${esc(text)}</div>`;
const marker = (i, label) => `<span><i style="--mark:${colors[i]}"></i>${label}</span>`;
const help = () =>
  modal(
    '看板统计口径',
    `<p><b>期间新增</b><br>新增计划按录入日统计，导入和手动创建的计划每份计一次。台账按生成日统计，排除历史导入。下单和到货按台账当前登记日期逐条计数，部分下单计一次。拆分的台账分别计数。</p>
  <p><b>当前待办和交付</b><br>截至数据刷新时，覆盖所有日期，排除已归档和已取消台账。部分下单可能同时需要下单和跟催到货。已下单看预计供货日，未下单优先看计划供货日。供货日早于今天算超期。</p>
  <p><b>类别执行</b><br>需求按计划归属统计，台账按自身分工统计，排除取消记录。彩条仅含进行中、待确认和待审核的台账，一条只归入一段。到货、付款和发票均完成才计入已完成，历史强制归档不直接算完成。</p>
  <p><b>供应商排行</b><br>按当前采购类别和负责人筛选，覆盖全部日期。按台账条数展示前 6 家，排除已取消和未填供应商的记录。<br>历史采购包含历史导入和已归档台账，下单情况为待确认或未下单也计入。<br>当前待交付统计未归档、已下单或部分下单且尚未到齐的台账。<br>逾期未交付仅统计当前待交付中预计供货日早于今天的台账。</p>
  <p><b>下单金额估算</b><br>按台账单价乘采购数量估算，每条四舍五入到分，缺价、缺数量或部分下单不计金额。</p>`,
  );

export function dashboard(root) {
  const today = ui.state.today;
  const filters = { purchaseCategory: state.purchaseCategory, buyer: state.buyer };
  const range = period(today, state.period, state.from, state.to);
  const data = summary(ui.state, filters, range);
  const actions = [];
  const action = (fn) => `data-act="${actions.push(fn) - 1}"`;
  const draw = () => dashboard(root);
  const button = (label, fn, cls = 'link', extra = '') =>
    `<button type="button" class="${cls}" ${action(fn)} ${extra}>${label}</button>`;
  const tabs = (key, choices) =>
    `<div class="tabs">${choices
      .map((v) =>
        button(
          v,
          () => {
            if (v === '自定义' && !state.from) {
              state.from = offset(today, -6);
              state.to = today;
            }
            state[key] = v;
            draw();
          },
          state[key] === v ? 'on' : '',
          `aria-pressed="${v === state[key]}"`,
        ),
      )
      .join('')}</div>`;
  const ledger = (type, other = {}, options = {}) => go(2, { ...filters, type, ...other }, options);
  const plans = (other = {}, options = {}) => go(1, { ...filters, ...other }, options);
  const jump = (index, span = range) => {
    const dates = { key: events[index][3], from: span.from, to: span.to };
    if (index === 0) plans({}, { dates });
    else ledger('', {}, { dates });
  };
  const mine = state.buyer === ui.state.currentUser;
  function header() {
    const config = ui.state.canConfigure
      ? `<a href="/desk/sy-purchase-category" target="_blank" rel="noopener">${icon(
          'Settings2',
          15,
        )}分工设置</a>`
      : '';
    return `<div class="home-title"><h1>概览</h1>
      <div class="tabs">${['部门采购', '我的采购']
        .map((label, i) =>
          button(
            label,
            () => {
              state.buyer = i ? ui.state.currentUser : '';
              draw();
            },
            mine === !!i ? 'on' : '',
            `aria-pressed="${mine === !!i}"`,
          ),
        )
        .join('')}</div>
      ${groupFilters(filters, true)}
      <div class="home-actions">${config}${button(icon('CircleHelp', 15) + '统计口径', help, 'bare')}
      ${button(icon('Upload', 15) + '导入计划', uploadPlan, 'blue')}</div></div>`;
  }
  function kpis() {
    const imported = data.plans.filter(
      (p) => p.importDay && p.importDay >= range.from && p.importDay <= range.to,
    ).length;
    const glyphs = ['#2864e8', '#268297', '#bc6811', '#0c8666'];
    const notes = [
      `导入 ${imported} 份 · 手动 ${data.count[0] - imported} 份`,
      '不含历史导入',
      '含部分下单',
      '按到货登记日统计',
    ];
    const pick =
      state.period === '自定义'
        ? `<span class="home-custom"><input type="date" data-day="from" aria-label="统计开始日" value="${range.from}">至<input type="date" data-day="to" aria-label="统计结束日" value="${range.to}"></span>`
        : '';
    return `<section class="panel home-events">
      <div class="home-head"><h2>采购动态</h2><small>${range.from}${
      range.to === range.from ? '' : ' 至 ' + range.to
    }</small>
      <div class="right">${tabs('period', ['今天', '本周', '本月', '自定义'])}</div>${pick}</div>
      <div class="home-kpis">${events
        .map(([label, unit, glyph], i) =>
          button(
            `<span class="home-label">${icon(glyph, 16)}${label}</span><span><strong>${fmt(
              data.count[i],
            )}</strong> ${unit}</span><small>${notes[i]}</small>`,
            () => jump(i),
            'home-kpi',
            `style="--tint:${glyphs[i]}"`,
          ),
        )
        .join('')}</div>
    </section>`;
  }
  const len = parseInt(state.trend, 10),
    buckets = timeline(data.plans, data.rows, range.to, len);
  function chart() {
    const peak = Math.max(...buckets.flatMap((b) => b.values));
    const tick = Math.max(1, Math.ceil(peak / 4)),
      max = 4 * tick;
    const grid = Array.from(
      { length: 5 },
      (_, i) => `<div style="bottom:${i * 25}%"><span>${fmt(i * tick)}</span></div>`,
    ).join('');
    const band = buckets
      .map((b, idx) => {
        const caption = len === 12 ? b.from.slice(2, 7).replace('-', '/') : day(b.from);
        const titles = b.values.map((n, i) => events[i][0] + ' ' + n + ' ' + events[i][1]);
        const bars = b.values
          .map((v, i) =>
            button(
              `<span style="height:${(100 * v) / max}%;--bar:${colors[i]}"></span>`,
              () => jump(i, b),
              'home-bar',
              `aria-label="${caption} ${titles[i]}"`,
            ),
          )
          .join('');
        return `<div class="home-band" data-idx="${idx}">${bars}<small>${caption}</small></div>`;
      })
      .join('');
    return `<section class="panel home-trend"><div class="home-head"><h2>采购趋势</h2><small>截至 ${day(
      range.to,
    )}</small>
      <div class="right">${tabs('trend', ['7 天', '30 天', '12 个月'])}</div></div>
      <div class="home-legend">${events
        .map(([label], i) => marker(i, label))
        .join('')}</div>
      ${
        peak
          ? `<div class="home-graph" data-size="${len}"><div class="home-grid">${grid}</div>${band}<div class="home-tip" hidden></div></div>`
          : empty('这段时间没有新增计划、台账或进度登记')
      }</section>`;
  }
  function tasks() {
    const queue = [
      ['待生成台账', data.pendingLines, () => plans({ type: '未全部生成' }, { byLine: true }), 'FilePlus2'],
      ['待下单', '待下单', null, 'ShoppingCart'],
      ['待到货', '待到货', null, 'Truck'],
      ['已到货待付款', '到货待付款', null, 'FileText'],
      ['已到货发票待结', '到货发票待结', null, 'NotebookTabs'],
      [
        '待审核归档',
        data.rows.filter((r) => r.phase === '待审核').length,
        () => ledger('', {}, { section: 3 }),
        'ClipboardCheck',
      ],
    ];
    return `<section class="panel home-tasks"><div class="home-head"><h2>当前待办</h2><small>全部日期</small>
      ${button('查看台账' + icon('ChevronRight', 14), () => ledger(''), 'link right')}</div>
      <div class="home-queue">${queue
        .map(([label, type, action, glyph]) => {
          const n = action ? type : data.rows.filter(rules[type]).length;
          return button(
            `${icon(glyph, 16)}${label}<b>${fmt(n)}</b>${icon('ChevronRight', 14)}`,
            action || (() => ledger(type)),
            n ? 'has-items' : '',
          );
        })
        .join('')}</div></section>`;
  }
  function watch() {
    const items = [
      ['交付关注', '全部'],
      ['已逾期', '逾期未到'],
      ['即将到期', '3 天内应到'],
      ['4–7 天到期', '4–7 天应到'],
      ['超期未下单', '超期未下单'],
      ['临期待下单', '7 天内待下单'],
      ['交期待补', '缺交期'],
    ];
    const tabs = items
      .map(([key, label]) => {
        const n = data.warnings.filter(rules[key]).length;
        return button(
          `${label}<b>${n}</b>`,
          () => {
            state.risk = key;
            draw();
          },
          key === state.risk ? 'selected' : '',
          `aria-pressed="${key === state.risk}"`,
        );
      })
      .join('');
    const rows = data.warnings.filter(rules[state.risk]);
    const body = rows
      .slice(0, 6)
      .map((r) => {
        const d = r.dueDays,
          pre = r.order === '未下单';
        const hint =
          d == null
            ? '待补交期'
            : d < 0
            ? (pre ? '超计划 ' : '逾期 ') + -d + ' 天'
            : d === 0
            ? '今日到期'
            : d + ' 天后到期';
        return `<tr><td>${tag(hint, d != null && d < 0 ? 'r' : 'y')}</td><td>${esc(r.order)}<small>${esc(
          pre ? '待跟进' : r.arr,
        )}</small></td>
        <td>${button(esc(r.ledger), () => edit(r.id))}${
          r.no ? '<small>' + button(esc(r.no), () => detail(r.no)) + '</small>' : ''
        }</td>
        <td>${esc(r.name)}<small title="${esc(r.spec)}">${esc(r.spec || r.code || '—')}</small></td>
        ${cell(r.vendor || '待补充')}${cell(r.amount)}
        <td>${esc(r.deadline || '—')}<small>${pre && r.dueISO ? '计划供货' : '预计供货'}</small></td>
        ${cell(r.buyerName || '待分配')}<td>${button('处理', () => edit(r.id))}</td></tr>`;
      })
      .join('');
    return `<section class="panel home-watch"><div class="home-head"><h2>交付风险与提醒</h2><small>全部日期</small>
      ${button('查看全部' + icon('ChevronRight', 14), () => ledger(state.risk), 'link right')}</div>
      <div class="home-watch-tabs">${tabs}</div>
      ${
        body
          ? `<div class="sc"><table><thead><tr>${[
              '紧急程度',
              '进度',
              '台账 / 计划',
              '品名 / 规格',
              '供应商',
              '数量',
              '供货日期',
              '负责人',
              '操作',
            ]
              .map((t) => '<th>' + t + '</th>')
              .join('')}</tr></thead><tbody>${body}</tbody></table></div>`
          : empty('当前范围没有这类交付提醒')
      }</section>`;
  }
  function breakdown() {
    const rows = data.groups
      .map((g) => {
        const pick = { purchaseCategory: g.group || '*', buyer: g.buyer || '*' };
        const sum = g.split.reduce((a, b) => a + b, 0);
        const titles = ['待下单', '待到货', '其他跟进', '待审核'];
        const bar = g.split
          .map((n, i) => (n ? `<i style="background:${colors[i]};width:${(100 * n) / sum}%"></i>` : ''))
          .join('');
        const qty = [...g.quantities.entries()].map(([u, v]) => fmt(v) + esc(u)).join('、');
        const metric = (value, type) => button(fmt(value), () => ledger(type, pick));
        return `<tr><td>${button(esc(g.group || '未分类'), () => ledger('参与统计', pick))}</td>${cell(
          g.person || '待分配',
        )}
        <td>${button(fmt(g.lines), () => plans(pick, { byLine: true }))}</td>
        <td>${metric(g.total, '参与统计')}</td><td>${qty || '—'}</td>
        <td>${metric(g.ordered, '已下单明细')}</td><td>${metric(g.pending, '待到货')}</td><td>${metric(
          g.risks,
          '交付关注',
        )}</td><td>${metric(g.done, '已完成')}</td>
        <td>${
          sum
            ? `<div class="home-stack" title="${titles
                .map((t, i) => t + ' ' + g.split[i])
                .join(' · ')}">${bar}</div>`
            : '—'
        }</td></tr>`;
      })
      .join('');
    return `<section class="panel"><div class="home-head"><h2>采购类别及执行情况</h2><small>全部日期 · 按分工统计</small>
      <div class="home-legend right">${['待下单', '待到货', '其他跟进', '待审核']
        .map((v, i) => marker(i, v))
        .join('')}</div></div>
      ${
        rows
          ? `<div class="sc"><table><thead><tr>${[
              '采购类别',
              '负责人',
              '需求行',
              '台账',
              '采购数量',
              '已下单',
              '待到货',
              '交付关注',
              '已完成',
              '当前任务分布',
            ]
              .map((t) => '<th>' + t + '</th>')
              .join('')}</tr></thead><tbody>${rows}</tbody></table></div>`
          : empty('没有符合当前分工的计划或台账')
      }</section>`;
  }
  function suppliers() {
    const list = rankSuppliers(data.rows, state.rank);
    const scope = {
      历史采购: '全部日期 · 含已归档',
      当前待交付: '已下单或部分下单 · 未到齐',
      逾期未交付: '已过预计供货日 · 未到齐',
    }[state.rank];
    const rows = list
      .slice(0, 6)
      .map((v, i) =>
        button(
          `<span>${String(i + 1).padStart(2, '0')}</span><strong>${esc(
            v.name,
          )}</strong><span><i style="width:${(v.count * 100) / list[0].count}%"></i></span><b>${fmt(v.count)} 条</b>`,
          () => ledger(supplierFilters[state.rank], { vendor: v.name }),
          'home-rank',
        ),
      )
      .join('');
    const yuan =
      (data.cents / 100n).toLocaleString('zh-CN') + '.' + String(data.cents % 100n).padStart(2, '0');
    const missing = ['供应商待补', '缺少合同']
      .map((type) =>
        button(
          `${type}　${data.rows.filter(rules[type]).length} 条${icon('ChevronRight', 14)}`,
          () => ledger(type),
          'bare',
        ),
      )
      .join('');
    return `<div class="home-pair"><section class="panel home-suppliers"><div class="home-head"><h2>供应商排行</h2><small>${scope}</small><div class="right">${tabs(
      'rank',
      Object.keys(supplierFilters),
    )}</div></div>
      ${rows ? '<div class="home-ranks">' + rows + '</div>' : empty('暂无符合条件的供应商')}</section>
      <section class="panel home-cost"><div class="home-head"><h2>下单金额估算</h2><small>${
        range.from === range.to ? range.from : range.from + ' 至 ' + range.to
      }</small></div>
      <strong>${data.priced ? '¥ ' + yuan : '—'}</strong><small>${data.priced} 条已计价，${
      data.missing
    } 条缺价、缺数量或仅部分下单</small>
      <div>${missing}</div></section></div>`;
  }
  const host = document.createElement('div');
  host.className = 'sy-home';
  host.innerHTML =
    header() +
    kpis() +
    '<div class="home-pair">' +
    chart() +
    tasks() +
    '</div>' +
    watch() +
    breakdown() +
    suppliers();
  root.replaceChildren(host);
  host.onclick = (e) => {
    const target = e.target.closest('[data-act]');
    if (target) actions[Number(target.dataset.act)]();
  };
  host.onchange = (e) => {
    const { scope, day } = e.target.dataset;
    if (scope) state[scope] = e.target.value;
    else if (day) {
      const test = { ...range, [day]: e.target.value };
      if (!test.from || !test.to || test.from > test.to) {
        e.target.value = range[day];
        return toast('请填写完整日期，结束日不能早于开始日');
      }
      state[day] = e.target.value;
    } else return;
    draw();
  };
  const graph = host.querySelector('.home-graph');
  if (graph) {
    const tip = graph.querySelector('.home-tip');
    const update = (e) => {
      const band = e.target.closest('.home-band');
      if (!band) {
        tip.hidden = true;
        return;
      }
      const b = buckets[Number(band.dataset.idx)];
      tip.innerHTML =
        '<b>' +
        b.from +
        (b.from !== b.to ? ' 至 ' + b.to : '') +
        '</b>' +
        b.values
          .map((n, i) => `<div>${marker(i, events[i][0])}<b>${fmt(n)} ${events[i][1]}</b></div>`)
          .join('');
      tip.hidden = false;
      const x = band.offsetLeft + band.offsetWidth / 2;
      tip.style.left =
        Math.max(
          0,
          Math.min(
            graph.clientWidth - tip.offsetWidth,
            x > graph.clientWidth / 2 ? x - tip.offsetWidth - 12 : x + 12,
          ),
        ) + 'px';
    };
    graph.onpointerover = graph.onfocusin = update;
    graph.onpointerleave = graph.onfocusout = () => (tip.hidden = true);
  }
}
