import { $, esc, btn, tag, toast, modal, error, grid } from '../components/controls.js';
import { ui } from '../state.js';
import { get, render } from '../workspace/navigation.js';
import { filtered } from '../filters/search.js';
import { hl, cell, drawList } from '../tables/list.js';
import { rpc, send } from '../api/workbench.js';
const phaseList = ['全部台账', '进行中', '待确认', '待审核', '已归档', '已取消'];

function phaseTabs() {
  return (
    '<div class="tools between"><div class="tabs phase-tabs">' +
    phaseList
      .map((v, i) =>
        btn(
          v + ' ' + (i ? ui.state.rows.filter((r) => r.phase === v).length : ui.state.rows.length),
          'switchTab(' + i + ')',
          '',
          ui.section === i ? 'on' : '',
        ),
      )
      .join('') +
    '</div>' +
    btn('修改记录', 'auditView()', 'History') +
    '</div>'
  );
}
function switchTab(i) {
  ui.section = i;
  ui.idx = 1;
  ui.selected.clear();
  render();
}
function phaseChip(r) {
  return tag(
    r.phase,
    r.phase === '已归档' ? 'g' : r.phase === '待确认' ? 'y' : r.phase === '已取消' ? '' : 'b',
  );
}
function ref(r) {
  if (!r.raw) return '';
  return (
    '<details class="item"><summary style="cursor:pointer">Excel 原始记录 · ' +
    esc(r.sheet) +
    ' · 第 ' +
    r.line +
    ' 行</summary><div class="grid">' +
    hl
      .map(
        (t, i) =>
          '<p style="white-space:pre-wrap;overflow-wrap:anywhere"><small>' +
          t +
          '</small><br>' +
          esc(r.raw[i] || '—') +
          '</p>',
      )
      .join('') +
    '</div></details>'
  );
}
function evidence(r) {
  if (!r.raw) return '';
  return (
    '<div class="notice" style="white-space:pre-wrap;overflow-wrap:anywhere">原表到货　' +
    esc(r.raw[12] || '空白') +
    '\n原表付款　' +
    esc(r.raw[11] || '空白') +
    '\n原表发票　' +
    esc(r.raw[13] || '空白') +
    '</div>' +
    ref(r)
  );
}
function guardEdit() {
  if ($('dlg').open && $('dlg').querySelector('form')?.dataset.changed) {
    error('有未保存的改动，请先保存或取消。');
    return true;
  }
  return false;
}
function describePending(r) {
  const unknown = [
    ['到货', 'arr', 12],
    ['付款', 'pay', 11],
    ['发票', 'bill', 13],
  ].filter(([_, k]) => r[k] === '待确认');
  r.unknown = unknown.map((x) => x[0]).join('、');
  const raw = unknown.map((x) => String(r.raw?.[x[2]] || '').trim());
  r.cause = !unknown.length
    ? ''
    : !r.raw
      ? '尚未登记'
      : raw.every((x) => !x)
        ? '仅有空白'
        : raw.every(Boolean)
          ? '仅有非标准写法'
          : '空白和非标准写法并存';
  r.explain = unknown
    .map(([name], i) => {
      const s = raw[i];
      if (!s) return name + (r.raw ? '栏为空' : '未登记');
      if (name === '到货' && s === '已发货') return '已发货，未确认收货';
      if (name === '发票' && s === '发票已开') return '已开票，未确认结清';
      if (name === '付款' && /预付|定金|订金/.test(s)) return '有预付款记录，需核对余款';
      return name + '需核对「' + s + '」';
    })
    .join('；');
}
function archiveSelected() {
  const rows = filtered().filter((r) => ui.selected.has(r.id));
  if (!rows.length) return toast('请勾选待审核记录，或在待审核页选择全部筛选结果');
  if (
    rows.length !== ui.selected.size ||
    rows.some(
      (r) =>
        r.phase !== '待审核' ||
        r.arr !== '已到货' ||
        r.pay !== '已付款' ||
        r.bill !== '已结' ||
        r.order === '已取消',
    )
  )
    return toast('请选择全部到货、款项付清、发票已结的待审核记录');
  if (rows.length > 5000) return toast('本批最多 5000 条，请先按供应商等条件筛选');
  const vendors = new Set(rows.map((r) => r.vendor || r.sheet || '未填'));
  const preview = grid(
    ['台账编号', '计划日期', '供应商', '品名', '合同号', '到货', '付款', '发票'],
    rows.map(
      (r) =>
        '<tr>' +
        [r.ledger, r.date, r.vendor || r.sheet, r.name, r.contract, r.arr, r.pay, r.bill].map(cell).join('') +
        '</tr>',
    ),
  );
  const revisions = Object.fromEntries(rows.map((r) => [r.id, r.rev]));
  modal(
    '批量审核归档 · ' + rows.length + ' 条',
    '<div class="notice">本批共 ' +
      rows.length +
      ' 条，涉及 ' +
      vendors.size +
      ' 个供应商分组。提交后逐条记录审核账号和时间。若有人同时修改，本批不提交。</div><div class="archive-preview">' +
      preview +
      '</div><label class="field">审核说明（可选）<textarea name="reason" maxlength="500"></textarea></label><label><input type="checkbox" name="checked" required> 我已核实以上 ' +
      rows.length +
      ' 条全部到货、款项付清、发票已结</label>',
    '确认归档 ' + rows.length + ' 条',
    async (d) => {
      if (!d.checked) return error('请先核实所选记录');
      const result = await send('batch_review', { rows: revisions, confirmed: true, reason: d.reason });
      $('dlg').close();
      ui.selected.clear();
      ui.idx = 1;
      render();
      toast('已审核归档 ' + result.count + ' 条');
    },
    'wide',
  );
}
function toggleFilteredReview() {
  const ready = filtered().filter((r) => r.phase === '待审核');
  if (!ready.length) return toast('当前没有可审核记录');
  if (ready.length > 5000) return toast('请先筛选至 5000 条以内');
  ui.selected =
    ui.selected.size === ready.length && ready.every((r) => ui.selected.has(r.id))
      ? new Set()
      : new Set(ready.map((r) => r.id));
  drawList();
}
function reviewTools() {
  const button = $('bulk-review'),
    all = $('bulk-all');
  if (!button) return;
  const rows = filtered(),
    ready = rows.filter((r) => r.phase === '待审核');
  button.disabled = !ui.selected.size || rows.some((r) => ui.selected.has(r.id) && r.phase !== '待审核');
  all.hidden = ui.section !== 3;
  all.disabled = ready.length === 0;
  all.textContent =
    (ready.length && ui.selected.size === ready.length ? '取消全选' : '全选筛选结果') +
    '（' +
    ready.length +
    ' 条）';
  if ($('pending-hint'))
    $('pending-hint').textContent =
      '当前 ' +
      rows.length +
      ' 条待确认，其中到货 ' +
      rows.filter((r) => r.arr === '待确认').length +
      ' 条、付款 ' +
      rows.filter((r) => r.pay === '待确认').length +
      ' 条、发票 ' +
      rows.filter((r) => r.bill === '待确认').length +
      ' 条，同一条可能涉及多项。';
}
function reviewView(id) {
  if (guardEdit()) return;
  const r = get(id),
    back = r.phase === '已归档';
  const body =
    '<div class="item"><b>' +
    esc(r.name) +
    '　' +
    esc(r.spec) +
    '</b><p>' +
    esc(r.vendor || r.sheet || '供应商未填') +
    '　' +
    esc(r.amount || r.qty || '数量待确认') +
    '　合同 ' +
    esc(r.contract || '未填') +
    '</p><p>到货　' +
    esc(r.arr) +
    '　付款　' +
    esc(r.pay) +
    '　发票　' +
    esc(r.bill) +
    '</p><p>' +
    esc(r.memo) +
    '</p></div>' +
    evidence(r);
  modal(
    (back ? '重新打开' : '审核归档') + ' · ' + r.ledger,
    body +
      (back
        ? '<p>已由 ' +
          esc(displayUser(r.approver)) +
          ' 于 ' +
          esc(r.approved) +
          ' 归档。重新打开后按现有到货、付款、发票和取消状态重新分类。</p>'
        : '<p>请核对三项进度及原始记录。确认后该条台账将锁定，修改前需重新打开。</p><label><input type="checkbox" required name="checked"> 我已核实全部到货、款项付清、发票已结</label>') +
      '<label class="field">' +
      (back ? '重新打开原因（必填）' : '审核说明（可选）') +
      '<textarea name="reason" maxlength="500" ' +
      (back ? 'required' : '') +
      '></textarea></label>',
    back ? '确认重新打开' : '确认归档',
    async (d) => {
      if (back && !d.reason.trim()) return error('请填写原因');
      let next = await send('review', {
        id,
        rev: r.rev,
        action: back ? 'reopen' : 'approve',
        reason: d.reason,
      });
      $('dlg').close();
      ui.selected.clear();
      render();
      toast(r.ledger + ' · ' + next);
    },
    '',
  );
}
const displayUser = (v) => (v === 'Administrator' ? '管理员（Administrator）' : v);
function auditView(id = '') {
  if (guardEdit()) return;
  modal(
    '修改记录' + (id ? ' · ' + esc(id) : ''),
    '<div class="tools"><input id="audit-filter" type="search" maxlength="80" aria-label="搜索修改记录" placeholder="台账编号、操作账号、字段或内容" style="min-width:255px;padding:8px;border:1px solid #ced9e7;border-radius:6px">' +
      (id ? '' : '<label><input id="include-import" type="checkbox"> 含历史导入</label>') +
      btn('查询', 'loadAudit(0)') +
      '</div><div id="audits"></div>',
    '',
    null,
    'wide',
  );
  let box = $('audits'),
    ticket = 0;
  window.loadAudit = async (start) => {
    const key = ++ticket;
    box.textContent = '正在查询…';
    try {
      const res = await rpc('audit', null, {
        ledger: id,
        keyword: $('audit-filter').value,
        imports: $('include-import')?.checked ? '1' : '0',
        offset: start,
      });
      if (key !== ticket || !box.isConnected) return;
      box.innerHTML =
        (res.items.length
          ? grid(
              [
                '操作时间（北京时间）',
                '台账编号',
                '操作账号',
                '操作方式',
                '修改字段',
                '修改前',
                '修改后',
                '说明或原因',
              ],
              res.items.map(
                (t) =>
                  '<tr>' +
                  [
                    t.creation,
                    t.ledger,
                    displayUser(t.operator_id),
                    t.action_type,
                    t.field_label,
                    t.before_value,
                    t.after_value,
                    t.reason,
                  ]
                    .map(cell)
                    .join('') +
                  '</tr>',
              ),
            )
          : '<p class="item">暂无匹配记录' + (id ? '' : '，可勾选「含历史导入」查看导入时的状态') + '。</p>') +
        '<div class="actions">' +
        btn('上一页', 'loadAudit(' + (start - 50) + ')', '', '', !start) +
        btn('下一页', 'loadAudit(' + (start + 50) + ')', '', '', !res.more) +
        '</div>';
    } catch (e) {
      box.textContent = e.message;
    }
  };
  $('audit-filter').onkeydown = (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      loadAudit(0);
    }
  };
  if (!id) $('include-import').onchange = () => loadAudit(0);
  loadAudit(0);
}
export {
  phaseList,
  phaseTabs,
  switchTab,
  phaseChip,
  ref,
  evidence,
  guardEdit,
  describePending,
  archiveSelected,
  toggleFilteredReview,
  reviewTools,
  reviewView,
  displayUser,
  auditView,
};
