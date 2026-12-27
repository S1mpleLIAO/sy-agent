import { assignmentFields, bindAssignment, planOwner } from '../forms/assignment.js';
import {
  $,
  esc,
  attr,
  btn,
  link,
  tag,
  today,
  toast,
  modal,
  error,
  grid,
  field,
} from '../components/controls.js';
import { plan, linked, count, go } from '../workspace/navigation.js';
import { cell, drawList } from '../tables/list.js';
import { to64, send } from '../api/workbench.js';
import { parsePlanDate } from '../plans/workbook.js';
import { uploadPlan } from '../plans/import.js';
import { pickPlans } from '../suppliers/selection.js';
function conflict(p, l) {
  const norm = (v) =>
    String(v || '')
      .normalize('NFKC')
      .trim()
      .toLowerCase()
      .replace(/\s+/g, ' ');
  const code = norm(l.code),
    spec = norm(l.spec);
  if (!code) return false;
  return p.lines.some(
    (x) =>
      x !== l &&
      ((norm(x.code) === code && norm(x.spec) !== spec) ||
        (spec &&
          norm(x.spec) === spec &&
          norm(x.name) === norm(l.name) &&
          norm(x.code) &&
          norm(x.code) !== code)),
  );
}
function linesGrid(p, g = false, preview = false) {
  let a = p.lines,
    dup = a.some((l) => conflict(p, l));
  return (
    (dup
      ? '<div class="notice warn">发现同一编码对应不同规格，或同品名同规格对应不同编码。已保留原行，请核对标记项。</div>'
      : '') +
    grid(
      [
        ...(g
          ? [
              '<input type="checkbox" aria-label="全选可生成明细" checked onchange="dlg.querySelectorAll(\'input[name=row]\').forEach(x=>x.checked=this.checked);tally()">',
            ]
          : []),
        '序号',
        '品名',
        '规格／材质',
        '需求数量',
        '计划供货时间',
        '产品编码',
        '备注',
        ...(!preview ? ['进度'] : []),
      ],
      a.map((l, i) => {
        let done = linked(p.no, l.n);
        return (
          '<tr>' +
          (g
            ? '<td>' +
              (done ? '' : `<input checked name="row" type="checkbox" value="${i}" onchange="tally()">`) +
              '</td>'
            : '') +
          cell(l.n) +
          cell(l.name) +
          cell(l.spec) +
          cell(l.qty) +
          cell(l.due) +
          '<td>' +
          esc(l.code || '—') +
          (conflict(p, l) ? '<br>' + tag('编码规格异常', 'y') : '') +
          '</td>' +
          cell([l.note, l.extra].filter(Boolean).join('　')) +
          (preview
            ? ''
            : '<td>' +
              (done
                ? tag('已生成', 'g')
                : l.progress === '部分生成'
                  ? tag('部分生成 · 剩 ' + esc(l.remaining + l.unit), 'y')
                  : g
                    ? tag('待生成')
                    : link('编辑', 'editLine(' + attr(p.no) + ',' + i + ')')) +
              '</td>') +
          '</tr>'
        );
      }),
    )
  );
}
function resolvePlan(no, i) {
  const p = plan(no),
    x = p.pending[i],
    v = x.values;
  modal(
    '补正原表第 ' + x.row + ' 行',
    '<div class="notice">原始值　' +
      esc(v.join(' / ')) +
      '</div><div class="grid">' +
      field('n', v[0], 'number', 'min="1" step="1"', '原序号', true) +
      lineFields({ name: v[1], spec: v[2], qty: v[3], due: parsePlanDate(v[4]), code: v[5], note: v[6] }) +
      '</div>',
    '确认加入计划',
    async (d) => {
      if (!validateLine(d)) throw Error('请核实品名和数量');
      await send('resolve_plan_row', { no, rev: p.rev, row: x.row, line: { ...d, extra: v[7] } });
      drawList();
      detail(no);
    },
  );
}
function detail(no) {
  let p = plan(no);
  modal(
    '计划明细 · ' + esc(no),
    (p.pending?.length
      ? '<details class="notice warn"><summary>暂存待处理 ' +
        p.pending.length +
        ' 行</summary>' +
        p.pending
          .map(
            (x, i) =>
              '<p>原表第 ' +
              esc(x.row) +
              ' 行 ' +
              esc(x.reason) +
              '　' +
              esc(x.values.join(' ')) +
              '　' +
              link('补正并加入计划', 'resolvePlan(' + attr(no) + ',' + i + ')') +
              '</p>',
          )
          .join('') +
        '</details>'
      : '') +
      `<div class="between actions"><div>${p.date}　${esc(p.src)}　${p.importDay ? '导入时间' : '手动创建时间'} ${esc(p.createdAt || '未记录')}　共 ${p.lines.length} 条　已生成 ${count(p)} 条</div>${p.file ? btn('查看原件 · ' + p.sheetNames.length + ' 张', 'preview(' + attr(no) + ')', 'FileSpreadsheet') + ' ' + btn('下载原件', 'downloadPlan(' + attr(no) + ')', 'Download') : ''}</div>` +
      planOwner(p) + warning(p) +
      linesGrid(p) +
      `<small>已生成台账的计划明细保留原始记录，交期与实际采购数量可在台账中调整。</small>`,
    '',
    null,
    'wide',
    (count(p) ? btn('查看台账', 'go(2,{no:' + attr(no) + '})') : '') +
      (p.lines.length > count(p) ? btn('生成台账', 'generate(' + attr(no) + ')', 'Plus', 'blue') : ''),
  );
}
function tally() {
  let n = $('dlg').querySelectorAll('input[name=row]:checked').length;
  $('tally').textContent = '选中 ' + n + ' 条';
  $('dlg').querySelector('[type=submit]').disabled = !n;
}
function generate(no, draft) {
  return pickPlans(no ? { nos: [no] } : {});
}
const lineFields = (l = {}) =>
  field('name', l.name, 'text', '', '品名', true) +
  field('spec', l.spec) +
  field('qty', l.qty, 'text', 'placeholder="如 10个"', '需求数量（含单位）', true) +
  field('due', l.due, 'date') +
  field('code', l.code) +
  field('note', l.note);
function validateLine(l) {
  return l.name.trim() && /^\d+(\.\d+)?[^\d.]*$/.test(l.qty.trim()) && parseFloat(l.qty) > 0;
}
function editLine(no, i) {
  let p = plan(no),
    l = p.lines[i];
  modal(
    '修改计划明细 · 第 ' + l.n + ' 行',
    '<div class="grid">' + lineFields(l) + '</div>',
    '保存修改',
    async (d) => {
      if (!validateLine(d)) return error('请检查品名和数量');
      await send('edit_line', { no, rev: p.rev, line: { ...d, n: l.n } });
      toast('计划明细已修改');
      detail(no);
    },
  );
}
function newPlan() {
  modal(
    '手动新增采购计划',
    `<div class="grid">${field('no', '', 'text', '', '计划编号', true) + field('date', today, 'date', '', '计划日期', true) + field('src', '液压') + assignmentFields()}</div><div class="between"><h3>物料明细</h3>${btn('添加一行', 'addLine()', 'Plus')}</div><div class="stack" id="lines"></div>`,
    '保存计划',
    (d, f) => {
      let p = {
        no: d.no.trim(),
        src: d.src, purchaseCategory: d.purchaseCategory, buyer: d.buyer,
        date: d.date,
        lines: [...$('lines').children].map((el, i) => ({
          n: i + 1,
          ...Object.fromEntries([...el.querySelectorAll('input')].map((x) => [x.name, x.value.trim()])),
        })),
      };
      if (!p.lines.length || !p.lines.every(validateLine)) return error('请填写完整的物料明细及有效数量');
      return insertPlan(p);
    },
  );
  bindAssignment($('dlg'),{},true);
  addLine();
}
function addLine() {
  let el = document.createElement('div');
  el.className = 'item stack';
  el.innerHTML =
    '<div class="grid">' +
    lineFields() +
    '</div><div>' +
    link('移除此行', 'this.parentElement.parentElement.remove()') +
    '</div>';
  $('lines').append(el);
  el.scrollIntoView({ block: 'nearest' });
}
async function insertPlan(p, file) {
  if (!p.no || plan(p.no)) return error('计划编号为空或已存在，请核对');
  let no = await send('create_plan', {
    no: p.no,
    date: p.date,
    src: p.src, purchaseCategory: p.purchaseCategory, buyer: p.buyer,
    ...(file ? { filename: file.name, filedata: await to64(file) } : { lines: p.lines }),
  });
  go(1);
  toast('计划已保存，尚未生成台账');
  detail(no);
}
function upload() {
  return uploadPlan();
}
function warning(p) {
  return p.warning ? '<div class="notice warn">' + esc(p.warning) + '</div>' : '';
}
export {
  conflict,
  linesGrid,
  resolvePlan,
  detail,
  tally,
  generate,
  lineFields,
  validateLine,
  editLine,
  newPlan,
  addLine,
  insertPlan,
  upload,
  warning,
};
