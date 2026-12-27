import { ui } from '../state.js';
import { risk } from '../workspace/navigation.js';
const $ = (id) => document.getElementById(id),
  esc = (x) =>
    String(x ?? '').replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
    ),
  attr = (x) => esc(JSON.stringify(x)),
  icon = (i, s = 17) =>
    '<svg class="i" width="' +
    s +
    '" height="' +
    s +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">' +
    icons[i] +
    '</svg>',
  btn = (t, a, i = '', cl = '', dis = false) =>
    `<button type="button" class="${cl}" onclick="${a}" ${dis ? 'disabled' : ''}>${i ? icon(i, 16) : ''}${t}</button>`,
  link = (t, a) => btn(t, a, '', 'link'),
  tag = (t, c = '') => `<span class="tag ${c}">${esc(t)}</span>`,
  opt = (arr, v = '') =>
    arr
      .map((x) => `<option ${String(x) == String(v) ? 'selected' : ''} value="${esc(x)}">${esc(x)}</option>`)
      .join(''),
  uniq = (a) => [...new Set(a.filter(Boolean))],
  pad = (v) => ('0' + v).slice(-2),
  day = (n = 0) => {
    let d = new Date();
    d.setDate(d.getDate() + n);
    return [d.getFullYear(), pad(d.getMonth() + 1), pad(d.getDate())].join('-');
  },
  today = day(),
  stamp = () => new Date().toLocaleString('zh-CN', { hour12: false }),
  diff = (v) => Math.round((Date.parse(v) - Date.parse(today)) / 864e5),
  key = 'senyuan-ledger-local-v3',
  num = (a) => a.reduce((x, y) => x + y, 0);
const cats = ['管路接头', '油缸类', '泵类', '阀类', '其他'],
  palette = ['#316df3', '#21b7a2', '#ffb648', '#8a72e9', '#92bdfa'],
  cat = (n) =>
    cats[/接头|三通|法兰|套筒|丝头/.test(n) ? 0 : /缸/.test(n) ? 1 : /泵/.test(n) ? 2 : /阀/.test(n) ? 3 : 4];
const stages = {
    order: ['待确认', '未下单', '部分下单', '已下单', '已取消'],
    arr: ['待确认', '未到货', '部分到货', '已到货'],
    pay: ['待确认', '未付款', '部分付款', '已付款'],
    bill: ['待确认', '未结', '部分已结', '已结'],
  },
  labels = {
    generatedDay: '台账生成日期',
    importDay: '历史导入日期',
    method: '归档方式',
    basis: '归档依据',
    prior: '归档前状态',
    unknown: '待确认项',
    cause: '待确认原因分类',
    explain: '待确认原因',
    phase: '台账状态',
    source: '数据来源',
    sheet: '来源表',
    line: '原表行',
    path: '原合同路径',
    approver: '归档操作人',
    approved: '归档时间',
    ledger: '台账编号',
    name: '品名',
    spec: '规格／材质',
    date: '计划日期',
    code: '产品编码',
    n: '序号',
    qty: '需求数量',
    due: '计划供货时间',
    src: '出处',
    no: '计划编号',
    amount: '采购数量',
    price: '单价',
    vendor: '供应商',
    eta: '预计供货时间',
    contract: '合同号',
    oa: '原表 0A',
    order: '下单情况',
    arr: '到货情况',
    pay: '付款情况',
    bill: '发票情况',
    note: '计划备注',
    memo: '补充说明',
    file: '合同附件',
    category: '物料类别',
    purchaseCategory: '采购类别', buyerName: '采购负责人',
    ordered: '下单日期',
    received: '到货登记日期',
    batch: '下单批次',
  };
function toast(t) {
  clearTimeout(ui.timer);
  $('toast').textContent = t;
  $('toast').hidden = false;
  ui.timer = setTimeout(() => ($('toast').hidden = true), 3000);
}
function modal(title, body, ok = '', fn = null, cl = '', extra = '') {
  let d = $('dlg');
  d.className = cl;
  d.innerHTML = `<form><header class="between"><h2>${title}</h2>${btn('', 'dlg.close()', 'X', 'bare')}</header><div class="body stack" style="display:block"><div class="stack">${body}</div></div><footer class="flex actions"><span class="error" id="error"></span>${extra}${btn(ok ? '取消' : '关闭', 'dlg.close()')}${ok ? '<button class="blue" type="submit">' + ok + '</button>' : ''}</footer></form>`;
  d.querySelector('form').onsubmit = async (e) => {
    e.preventDefault();
    if (!fn) return;
    let b = e.submitter;
    if (b) b.disabled = true;
    try {
      await fn(Object.fromEntries(new FormData(e.target)), e.target);
    } catch (err) {
      error(err.message);
    } finally {
      if (b) b.disabled = false;
    }
  };
  if (!d.open) d.showModal();
  d.querySelector('.body').scrollTop = 0;
}
function error(t) {
  $('error').textContent = t;
}
function tabs(arr, id, v, action = 'render()') {
  return (
    '<div class="tabs">' +
    arr.map((n, i) => btn(n, id + '=' + i + ';' + action, '', v === i ? 'on' : '')).join('') +
    '</div>'
  );
}
function grid(head, rows, cl = '') {
  return `<div class="sc ${cl}"><table><thead><tr>${head.map((x) => '<th>' + x + '</th>').join('')}</tr></thead><tbody>${rows.join('')}</tbody></table>${rows.length ? '' : '<div class="empty">暂无符合条件的记录</div>'}</div>`;
}
function riskLabel(r) {
  let d = r.dueDays;
  return risk(r)
    ? tag(d < 0 ? '逾期 ' + -d + ' 天' : d === 0 ? '今日到期' : d + ' 天后到期', d < 0 ? 'r' : 'y')
    : '';
}
function status(s) {
  return tag(
    s || '待确认',
    /^已(到货|付|下单|结)|^发票已结/.test(s) ? 'g' : /部分/.test(s) ? 'b' : /^未/.test(s) ? 'y' : '',
  );
}
function field(k, v = '', type = 'text', extra = '', label = labels[k], required = false) {
  return `<label class="field">${esc(label)}${required ? ' *' : ''}<input name="${k}" type="${type}" value="${esc(v)}" ${extra} ${required ? 'required' : ''}></label>`;
}
function selectF(k, arr, v, blank = false) {
  return `<label class="field">${labels[k]}<select name="${k}">${blank ? '<option value="">保持原值</option>' : ''}${opt(arr, v)}</select></label>`;
}
export {
  $,
  esc,
  attr,
  icon,
  btn,
  link,
  tag,
  opt,
  uniq,
  pad,
  day,
  today,
  stamp,
  diff,
  key,
  num,
  cats,
  palette,
  cat,
  stages,
  labels,
  toast,
  modal,
  error,
  tabs,
  grid,
  riskLabel,
  status,
  field,
  selectF,
};
