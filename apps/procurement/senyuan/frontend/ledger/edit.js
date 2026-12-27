import { assignmentFields, bindAssignment } from '../forms/assignment.js';
import {
  $,
  esc,
  attr,
  icon,
  btn,
  link,
  tag,
  opt,
  uniq,
  today,
  cats,
  stages,
  labels,
  toast,
  modal,
  error,
  riskLabel,
  field,
  selectF,
} from '../components/controls.js';
import { ui } from '../state.js';
import { entry, get, go, render } from '../workspace/navigation.js';
import { traceInfo } from '../filters/search.js';
import { extForm, readExt } from '../forms/extra-fields.js';
import { columns } from '../tables/list.js';
import { to64, send } from '../api/workbench.js';
import { phaseChip, evidence } from '../ledger/review.js';
import { fileLimit, uploadMB } from '../settings.js';
const files = new Map();
function vendorField(v = '', multi = false) {
  return (
    field(
      'vendor',
      v,
      'text',
      'list="vendors" placeholder="' + (multi ? '留空保持原值' : '选择或输入新供应商') + '"',
    ) +
    '<datalist id="vendors">' +
    opt(uniq([...ui.suppliers, ...ui.state.rows.map((r) => r.vendor)])) +
    '</datalist>'
  );
}
function contractFields(r = {}, multi = false) {
  return (
    field('contract', r.contract, 'text', 'list="contracts" placeholder="选择或填写合同号"') +
    '<datalist id="contracts">' +
    opt(Object.keys(ui.state.contracts)) +
    '</datalist>' +
    vendorField(r.vendor, multi) +
    `<label class="file full">${icon('Paperclip')} <span id="fname">选择合同附件（可选）</span><input type="file" id="attach" accept=".pdf,.png,.jpg,.jpeg,.doc,.docx" onchange="document.getElementById('fname').textContent=this.files[0]?.name||'选择合同附件（可选）'"></label>` +
    (r.file
      ? '<div class="full small">已关联　' +
        link(esc(r.file), 'dlContract(' + attr(r.contract) + ')') +
        '</div>'
      : '')
  );
}

function ff(k, v, m = false) {
  if (stages[k]) return selectF(k, stages[k], v, m);
  if (k === 'vendor') return vendorField(v, m);
  if (k === 'eta') return field(k, v, 'date');
  if (k === 'price') return field(k, v, 'number', 'step="0.0001" min="0"');
  if (k === 'amount') return field(k, v, 'text', 'placeholder="如 10个"', '采购数量（含单位）', !m);
  return field(k, v);
}

function edit(id) {
  let r = get(id),
    isNew = !r;

  if (!r)
    r = entry(
      { date: today, src: '液压', no: '' },
      { name: '', qty: '', spec: '', code: '', due: '', note: '' },
    );
  let info = isNew
    ? `<div class="grid">${field('name', '', 'text', '', '品名', true) + field('spec') + field('code') + field('src', '液压') + field('date', today, 'date', '', '计划日期', true) + field('note')}</div>`
    : `<div class="item stack" style="gap:6px"><div class="between"><b>${esc(r.name)}</b>${riskLabel(r)}${r.demo ? tag('模拟进度', 'b') : ''}</div><p>${esc(r.spec || '未填规格')}　${esc(r.code)}</p><small>${esc(r.no ? '计划 ' + r.no + ' · 第 ' + (r.planRow ?? r.n) + ' 行' : '未关联计划')}　${esc(r.date)}　${esc(r.src)}<br>原需求　${esc(r.qty)}　计划供货时间　${esc(r.due || '未填写')}<br>计划备注　${esc(r.note || '无')}</small></div>`;
  if (!isNew)
    info +=
      phaseChip(r) +
      traceInfo(r) +
      evidence(r) +
      (r.allocationReason ? '<p>分配原因　' + esc(r.allocationReason) + '</p>' : '');
  const extras = isNew
    ? ''
    : btn('修改记录', "auditView('" + id + "')") +
      (r.phase === '待审核'
        ? btn('审核归档', "reviewView('" + id + "')")
        : r.phase === '已归档'
          ? btn('重新打开', "reviewView('" + id + "')")
          : '');
  if (r.phase === '已归档') {
    modal(
      '已归档 · ' + r.ledger,
      info +
        '<div class="grid">' +
        columns
          .filter((k) => !['ledger', 'phase', 'name', 'generatedDay'].includes(k))
          .map(
            (k) =>
              '<div class="item"><small>' + labels[k] + '</small><div>' + esc(r[k] || '—') + '</div></div>',
          )
          .join('') +
        '</div>' +
        extForm(r, true) +
        (r.file ? link('下载合同', 'dlContract(' + attr(r.contract) + ')') : ''),
      '',
      null,
      'drawer',
      extras,
    );
    return;
  }
  modal(
    isNew ? '新增台账记录' : '编辑台账 · ' + r.ledger,
    info +
      `<h3>采购执行</h3><div class="grid">${assignmentFields(r)}${['amount', 'price', 'eta'].map((k) => ff(k, r[k], !!r.raw)).join('')}${isNew ? '' : selectF('category', cats, r.category)}${field('oa', r.oa, 'text', '', '原表 0A')}</div><h3>进度状态</h3><div class="grid">${Object.keys(
        stages,
      )
        .map((k) => ff(k, r[k]))
        .join(
          '',
        )}</div><label class="field">补充说明<textarea name="memo" placeholder="例如已到 20 台，余量下周送达">${esc(r.memo)}</textarea></label><h3>合同与供应商</h3><div class="grid">${contractFields(r)}</div><small>同一合同共享供应商和附件。上传后可在已关联合同的明细中下载。</small>` +
      extForm(r),
    '保存',
    (d) => applyChanges([r], d, isNew),
    'drawer',
    extras,
  );
  bindAssignment($('dlg'),{...r},isNew);
  if (!isNew) {
    let form = $('dlg').querySelector('form');
    if (r.sourceLine && form.elements.amount) {
      form.elements.amount.readOnly = true;
      form.elements.amount.title = '计划分配数量由生成步骤维护';
    }
    form.addEventListener('input', () => {
      form.dataset.changed = '1';
    });
  }
}
function quick(id, k) {
  let r = get(id);
  modal(
    '修改' + labels[k],
    '<div class="notice">' +
      esc(r.name) +
      '　' +
      esc(r.spec) +
      '<br>' +
      esc(r.no) +
      '　' +
      esc(r.code) +
      '</div>' +
      evidence(r) +
      ff(k, r[k], k === 'amount' && !!r.raw),
    '保存',
    (d) => applyChanges([r], d),
  );
}
function batch(ct = false) {
  let rows = [...ui.selected].map(get);
  if (!rows.length) return toast('请先勾选需要操作的台账记录');
  let same = uniq(rows.map((r) => r.vendor)),
    bus = rows
      .map((r) => r.name)
      .slice(0, 4)
      .join('、');
  modal(
    (ct ? '批量关联合同' : '批量修改台账') + ' · ' + rows.length + ' 条',
    '<div class="notice">' +
      esc(bus) +
      (rows.length > 4 ? ' 等' : '') +
      '</div><div class="grid">' +
      (ct
        ? contractFields({ vendor: same.length === 1 ? same[0] : '' }, true)
        : Object.keys(stages)
            .map((k) => ff(k, '', true))
            .join('') +
          ff('eta', '', true) +
          vendorField('', true) + assignmentFields({},true)) +
      '</div><small>' +
      (ct
        ? '将替换所选行原合同。一个合同只需上传一次附件，已有附件不能直接覆盖。'
        : '仅修改明确填写的字段，其他值保持不变。') +
      '</small>',
    ct ? '确认关联' : '确认修改',
    (d) => {
      if (ct && !d.contract.trim()) return error('请填写合同号');
      let data = Object.fromEntries(Object.entries(d).filter(([k, v]) => v.trim()));
      if (!Object.keys(data).length) return error('请至少修改一项');
      return applyChanges(rows, data);
    },
  );
  if (!ct) bindAssignment();
}
async function applyChanges(rows, values, isNew = false) {
  let file = $('attach')?.files[0];
  if (
    values.order === '已取消' &&
    rows.some((r) => r.sourceLine && r.order !== '已取消') &&
    !window.confirm('取消已分配台账后，相关采购和免采数量将恢复为待分配，请确认需求仍需重新处理。')
  )
    return;
  if (file && file.size > fileLimit) return error('附件不能超过 ' + uploadMB + ' 兆。');
  if (!isNew && rows.length === 1)
    values = Object.fromEntries(
      Object.entries(values).filter(([k, v]) => String(v).trim() !== String(rows[0][k] ?? '').trim()),
    );
  let data = {
    values,
    manual: isNew,
    rows: isNew ? {} : Object.fromEntries(rows.map((r) => [r.ledger, r.rev])),
  };
  if (file) {
    data.filedata = await to64(file);
    data.filename = file.name;
  }
  Object.assign(data, await readExt($('dlg'), isNew ? {} : rows[0]));
  let ids = await send('change', data);
  $('dlg').close();
  let s = document.querySelector('#list .sc'),
    x = s?.scrollLeft,
    y = s?.scrollTop;
  if (isNew) go(2);
  else {
    ui.selected.clear();
    render();
    if (s) document.querySelector('#list .sc')?.scrollTo(x, y);
  }
  toast(ids.length ? '成功保存 ' + ids.length + ' 条台账' : '没有字段变动');
}
export { files, vendorField, contractFields, ff, edit, quick, batch, applyChanges };
