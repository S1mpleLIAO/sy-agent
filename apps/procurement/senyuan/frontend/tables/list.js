import {
  $,
  esc,
  attr,
  btn,
  link,
  tag,
  stages,
  labels,
  grid,
  riskLabel,
  status,
} from '../components/controls.js';
import { ui } from '../state.js';
import { count, risk, render } from '../workspace/navigation.js';
import { pstate, planMatches, asLines, filtered, stampCell, dateSummary } from '../filters/search.js';
import { extensions, extKey } from '../forms/extra-fields.js';
import { phaseChip, reviewTools } from '../ledger/review.js';

const columns = [
    'ledger',
    'phase',
    'name',
    'spec',
    'code',
    'vendor',
    'no',
    'generatedDay',
    'purchaseCategory',
    'buyerName',
    'amount',
    'eta',
    'order',
    'arr',
    'pay',
    'bill',
    'contract',
    'price',
    'date',
    'n',
    'qty',
    'due',
    'src',
    'oa',
    'note',
    'memo',
    'file',
    'category',
  ],
  hc = [
    'date',
    'n',
    'name',
    'spec',
    'amount',
    'eta',
    'code',
    'note',
    'price',
    'src',
    'oa',
    'pay',
    'arr',
    'bill',
    'contract',
    'file',
  ],
  hl = [
    '计划日期',
    '序号',
    '品名',
    '规格／材质',
    '数量',
    '供货时间',
    '产品编码',
    '备注',
    '单价',
    '出处',
    '0A',
    '付款情况',
    '是否到货',
    '发票情况',
    '合同号',
    '合同',
  ];
const cell = (x) => `<td title="${esc(x)}">${esc(x || '—')}</td>`,
  check = (r) =>
    `<td><input type="checkbox" aria-label="选择明细" ${r.phase === '已归档' ? 'disabled' : ''} ${ui.selected.has(r.id) ? 'checked' : ''} onchange="tick('${r.id}',this.checked)"></td>`;
function drawList() {
  if (ui.page === 0) return render();
  const pl = ui.page === 1,
    lines = pl && ui.byLine,
    groups = pl ? planMatches() : [];
  let a = pl ? (lines ? asLines(groups) : groups.map((g) => g.p)) : filtered();
  dateSummary(groups, a);
  let size = pl && !lines ? 12 : 20,
    pages = Math.max(1, Math.ceil(a.length / size));
  ui.idx = Math.min(ui.idx, pages);
  ui.slice = a.slice((ui.idx - 1) * size, ui.idx * size);
  let h = lines
    ? [
        '计划编号',
        '序号',
        '品名',
        '规格／材质',
        '需求数量',
        '计划供货时间',
        '产品编码',
        '计划日期',
        '导入日期',
        '出处', '采购类别', '采购负责人',
        '计划备注',
        '生成进度',
        '操作',
      ]
    : pl
      ? ['计划编号', '计划日期', '导入日期', '出处', '采购类别', '采购负责人', '物料明细', '台账生成进度', '原始文件', '操作']
      : [
          '<input id="all" aria-label="勾选本页" type="checkbox" onchange="tickAll(this.checked)">',
          ...columns.map((k) => labels[k]),
          ...extensions()
            .filter((f) => f.column)
            .map((f) => esc(f.label)),
          '操作',
        ];
  let rows = ui.slice.map((r) => {
    if (lines) {
      const no = attr(r.no);
      return (
        '<tr><td>' +
        link(esc(r.no), 'detail(' + no + ')') +
        '</td>' +
        [r.n, r.name, r.spec, r.qty, r.due, r.code, r.date].map(cell).join('') +
        stampCell(r, true) +
        cell(r.src) + cell(r.purchaseCategory || '未分类') + cell(r.buyerName || '待分配') +
        cell(r.note) +
        '<td>' +
        tag(r.progress, r.progress === '已生成' ? 'g' : 'y') +
        '</td><td>' +
        link('查看计划', 'detail(' + no + ')') +
        '</td></tr>'
      );
    }
    if (pl) {
      let n = count(r),
        t = r.lines.length,
        no = attr(r.no),
        c = pstate(r);
      return `<tr><td>${btn(esc(r.no), 'detail(' + no + ')', '', 'link planlink')}${r.warning ? '<br>' + tag(r.pending?.length ? '暂存 ' + r.pending.length + ' 行' : '编号待核对', 'y') : ''}</td>${cell(r.date)}${stampCell(r, true)}${cell(r.src)}${cell(r.purchaseCategory || '未分类')}${cell(r.buyerName || '待分配')}<td>${t} 条${groups.find((g) => g.p === r).matches.length < t ? '<small>匹配 ' + groups.find((g) => g.p === r).matches.length + ' 条</small>' : ''}</td><td><div class="flex">${tag(c, c === '已生成' ? 'g' : n ? 'b' : 'y')}<small>${n} / ${t}</small></div><div class="progress"><div style="width:${(100 * n) / t}%"></div></div></td><td>${r.file ? btn('查看原件 · ' + r.sheetNames.length + ' 张', 'preview(' + no + ')', 'FileSpreadsheet', 'link') : '手动创建'}</td><td>${link('查看明细', 'detail(' + no + ')')}　${n === t ? link('查看台账', 'go(2,{no:' + no + '})') : link('生成台账', 'generate(' + no + ')')}</td></tr>`;
    }
    let ac = "edit('" + r.id + "')";
    return (
      '<tr id="tr' +
      r.id +
      '">' +
      check(r) +
      columns
        .map((k) => {
          let v = r[k],
            quick = "quick('" + r.id + "','" + k + "')";
          if (k === 'purchaseCategory') return cell(v || '未分类');
          if (k === 'buyerName') return cell(v || '待分配');
          if (k === 'generatedDay') return stampCell(r, false);
          if (k === 'ledger') return '<td>' + btn(v, ac, '', 'link serial') + '</td>';
          if (k === 'phase')
            return (
              '<td>' +
              phaseChip(r) +
              (v === '待审核' ? '<br>' + link('审核归档', "reviewView('" + r.id + "')") : '') +
              '</td>'
            );
          if (k === 'no')
            return (
              '<td>' +
              (v
                ? link(esc(v), 'detail(' + attr(v) + ')') + '<small>第 ' + esc(r.planRow ?? r.n) + ' 行</small>'
                : '—') +
              '</td>'
            );
          if (k === 'name')
            return `<td>${link(esc(v), ac)}</td>`;
          if (k === 'vendor' && !v && r.sheet === '杂项') v = '杂项';
          if (k === 'amount' && !v && r.raw && r.raw[4]) v = '原表 ' + r.raw[4];
          if (k === 'price' && !v && r.raw && !/^\d+(\.\d+)?$/.test(r.raw[8]) && r.raw[8])
            v = '原表 ' + r.raw[8];
          if (r.phase === '已归档') return cell(v);
          if (stages[k]) return '<td>' + btn(status(v), quick, '', 'inline') + '</td>';
          if (['vendor', 'amount', 'price', 'eta', 'contract'].includes(k))
            return (
              '<td>' +
              btn(
                esc(v || '待填写') + (k === 'eta' && risk(r) ? '<br>' : ''),
                k === 'contract' ? ac : quick,
                '',
                'inline ' + (!v ? 'soft' : ''),
              ) +
              (k === 'eta' && risk(r) ? '<div>' + riskLabel(r) + '</div>' : '') +
              '</td>'
            );
          return cell(v);
        })
        .join('') +
      extensions()
        .filter((f) => f.column)
        .map((f) => cell(r[extKey(f)]))
        .join('') +
      '<td>' +
      link(r.phase === '已归档' ? '查看' : '编辑', ac) +
      '</td></tr>'
    );
  });
  $('list').innerHTML =
    grid(h, rows, lines ? 'fixed limit plans sy-detail-lines' : pl ? 'fixed limit plans' : 'fixed limit work') +
    `<div class="pager flex"><span class="grow">共 ${a.length} ${pl && !lines ? '份' : '条'}</span>${btn('', 'move(-1)', 'ChevronLeft', '', ui.idx <= 1)}${Array.from(
      { length: pages },
      (_, i) => i + 1,
    )
      .filter((j) => j === 1 || j === pages || Math.abs(j - ui.idx) <= 1)
      .map(
        (j, i, l) =>
          (i && j - l[i - 1] > 1 ? '…' : '') +
          btn(j, 'idx=' + j + ';drawList()', '', j === ui.idx ? 'active' : ''),
      )
      .join('')}${btn('', 'move(1)', 'ChevronRight', '', ui.idx >= pages)}</div>`;
  if (!pl) updateCheck();
}
function move(i) {
  ui.idx += i;
  drawList();
}
function tick(id, v) {
  v ? ui.selected.add(id) : ui.selected.delete(id);
  updateCheck();
}
function tickAll(v) {
  ui.slice
    .filter((r) => r.phase !== '已归档')
    .forEach((r) => {
      v ? ui.selected.add(r.id) : ui.selected.delete(r.id);
      $('tr' + r.id).querySelector('input').checked = v;
    });
  updateCheck();
}
function updateCheck() {
  let n = 0,
    total = ui.slice.filter((r) => r.phase !== '已归档').length;
  for (let r of ui.slice) {
    let s = ui.selected.has(r.id);
    if (s) n++;
    $('tr' + r.id).classList.toggle('selected', s);
  }
  $('selected').textContent = '已选 ' + ui.selected.size + ' 条';
  $('all').disabled = !total;
  $('all').checked = !!n && n === total;
  $('all').indeterminate = n > 0 && n < total;
  reviewTools();
}
export { columns, hc, hl, cell, check, drawList, move, tick, tickAll, updateCheck };
