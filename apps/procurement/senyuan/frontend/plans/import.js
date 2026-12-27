import { assignmentFields, bindAssignment, assignmentText } from '../forms/assignment.js';
import { $, esc, attr, link, toast, modal, error, field } from '../components/controls.js';
import { to64 } from '../api/workbench.js';
import { tool, start, escRows, confirmOnce } from '../api/confirmation.js';
import { pickPlans } from '../suppliers/selection.js';
import { uploadMB, fileLimit } from '../settings.js';
async function uploadPlan() {
  try {
    await start();
  } catch (e) {
    toast(e.message);
    return;
  }
  modal(
    '导入采购计划',
    '<label class="file">选择采购计划（可多选，最多 10 份 .xlsx，每份不超过 ' +
      uploadMB +
      ' MB）<input type="file" multiple accept=".xlsx" id="sy-file"></label><p class="small">仅在内网读取。原件和其他工作表一并保留，确认前不会写入正式计划。</p><div id="sy-read"></div>',
  );
  $('sy-file').onchange = async (e) => {
    const files = Array.from(e.target.files);
    if (files.length > 10) {
      e.target.value = '';
      error('本次选择了 ' + files.length + ' 份，请分批上传，每批最多 10 份。');
      return;
    }
    if (files.length > 1) {
      uploadBatch(files);
      return;
    }
    const f = files[0];
    if (!f) return;
    try {
      if (f.size > fileLimit) throw Error('文件不能超过 ' + uploadMB + ' MB');
      $('sy-read').textContent = '正在检查工作表与物料明细…';
      await inspect(f, '');
    } catch (err) {
      error(err.message);
    }
  };
}
function uploadBatch(files) {
  modal(
    '批量导入采购计划',
    '<div id="sy-batch"></div>',
    '',
    null,
    'wide',
    '<span id="sy-confirm-area" class="actions"></span>',
  );
  const panel = $('sy-batch'),
    actions = $('sy-confirm-area');
  const inspectFile = async (file, sheet) =>
    tool('agent.inspect_plan', { filename: file.name, filedata: await to64(file), sheet, batch: true });
  const dispose = window.mountPlanBatch(
    panel,
    files,
    inspectFile,
    (data) => tool('agent.prepare', data),
    (preview, back, renew) => {
      const adjust = document.createElement('button'),
        submit = document.createElement('button');
      adjust.type = submit.type = 'button';
      adjust.textContent = '返回修改';
      submit.className = 'blue';
      submit.textContent = (preview.warnings?.length ? '确认按独立需求导入' : '确认批量导入') + '（' + preview.count + ' 份）';
      actions.replaceChildren(adjust, submit);
      adjust.onclick = () => {
        error('');
        actions.replaceChildren();
        back();
      };
      submit.onclick = async () => {
        if (submit.disabled) return;
        const buttons = Array.from($('dlg').querySelectorAll('button'));
        buttons.forEach((b) => (b.disabled = true));
        submit.textContent = '正在提交…';
        try {
          const res = await confirmOnce(preview.ticket);
          if (!panel.isConnected || !$('dlg').open) return;
          modal(
            '已导入 ' + res.plans.length + ' 份计划',
            '<p>' +
              res.plans.map(esc).join('、') +
              '</p><p>原件已保存。可继续选择明细，核对供应商后生成台账。</p>',
            '选择明细',
            () => pickPlans({ nos: res.plans }),
          );
        } catch (e) {
          if (panel.isConnected && e.expired) {
            actions.replaceChildren();
            await renew();
          } else if (panel.isConnected) {
            error(e.message + ' 请核对计划列表后重试。');
            submit.remove();
          }
        } finally {
          buttons.forEach((b) => (b.disabled = false));
        }
      };
    },
    {assignmentFields, bindAssignment, assignmentText},
  );
  $('dlg').addEventListener('close', dispose, { once: true });
}
async function inspect(file, sheet, previous) {
  const current = $('dlg').querySelector('form');
  const result = await tool('agent.inspect_plan', { filename: file.name, filedata: await to64(file), sheet });
  if (!$('dlg').open || !current.isConnected) return;
  const r = result,
    pick =
      '<label>需求工作表　<select id="sy-sheet"><option value="">选择工作表</option>' +
      r.sheets
        .map((x) => '<option ' + (x === r.sheet ? 'selected' : '') + '>' + esc(x) + '</option>')
        .join('') +
      '</select></label>';
  if (!r.key) modal('选择需求工作表', pick);
  else {
    const flags = r.lines.filter((l) => l.flags.length).length;
    const evidence =
      '表头 ' +
      (r.no || '缺编号') +
      '　' +
      (r.date || '缺日期') +
      '　/　文件名 ' +
      (r.fileno || '无编号') +
      '　' +
      (r.fileday || '无日期');
    modal(
      '核对计划 · ' + r.lines.length + ' 条可导入，' + r.pending.length + ' 条待处理',
      (previous ? '<div class="notice warn">核对超时，已重新读取原件并保留填写的信息，请再次确认。</div>' : '') +
        pick +
        '<p class="small">共 ' +
        r.sheets.length +
        ' 张工作表，仅提取选中的一张。' +
        esc(evidence) +
        '</p><div class="grid">' +
        field('no', previous?.no ?? (r.no || r.fileno), 'text', '', '计划编号', true) +
        field('date', previous?.date ?? (r.date || r.fileday), 'date', '', '计划日期', true) +
        field('src', previous?.src ?? r.src, 'text', '', '出处', true) + assignmentFields(previous) +
        '</div>' +
        '<label class="notice ' +
        (r.warning ? 'warn' : '') +
        '"><input name="confirmed" type="checkbox" ' +
        (r.warning ? 'required' : '') +
        '> 已核对编号及日期差异（如调整表头信息须勾选）</label>' +
        (r.pending.length
          ? '<div class="notice warn">以下原行随计划暂存，不参与生成</div>' +
            escRows(
              ['原表行', '原因', '内容'],
              r.pending.map((x) => [x.row, x.reason, x.values.join(' ')]),
            )
          : '') +
        '<b>' +
        flags +
        ' 条需关注</b>' +
        escRows(
          ['原序号', '品名', '数量', '规格', '编码', '图号', '计划供货', '核对项'],
          r.lines.map((l) => [l.n, l.name, l.qty, l.spec, l.code, l.drawing, l.due, l.flags.join('、')]),
        ),
      '检查重复与差异',
      async (d, form) => {
        const recover = async (e, owner) => {
          if (!e.expired) throw e;
          if (owner.isConnected && $('dlg').open) await inspect(file, r.sheet, d);
        };
        const v = await tool('agent.prepare', {
          kind: 'import',
          key: r.key,
          no: d.no,
          date: d.date,
          src: d.src, purchaseCategory: d.purchaseCategory, buyer: d.buyer,
          confirmed: !!d.confirmed,
        }).catch((e) => recover(e, form));
        if (!v || !form.isConnected || !$('dlg').open) return;
        if (v.exists) {
          modal(
            '已存在计划 ' + esc(v.exists),
            '<div class="notice warn">未写入，未覆盖。' +
              (v.changes.length ? '请人工核对原计划变更。' : '需求明细一致，请使用已有记录。') +
              '</div>' +
              v.changes.map((x) => '<p>' + esc(x) + '</p>').join('') +
              link('查看原计划', 'detail(' + attr(v.exists) + ')'),
          );
          return;
        }
        modal(
          '确认导入 ' + esc(d.no),
          (v.warnings || []).map((w) => '<div class="notice warn">' + esc(w) + '</div>').join('') +
            '<p>' + esc(d.date) +
            '　' +
            esc(d.src) + '　' + assignmentText(d) +
            '　' +
            v.count +
            ' 条需求，另有 ' +
            r.pending.length +
            ' 条暂存。</p><p>导入后仍需单独确认生成台账。</p>',
          v.warnings?.length ? '确认按独立需求导入' : '确认导入',
          async (_, owner) => {
            const res = await confirmOnce(v.ticket).catch((e) => recover(e, owner));
            if (!res || !owner.isConnected || !$('dlg').open) return;
            modal(
              '计划已导入',
              '<p>是否继续为 ' + esc(res.plan) + ' 选择采购明细并生成台账？</p>',
              '选择明细',
              () => pickPlans({ nos: [res.plan] }),
            );
          },
        );
      },
      'wide',
    );
    bindAssignment($('dlg'),previous || {},true);
  }
  $('sy-sheet').onchange = (e) => {
    if (e.target.value) inspect(file, e.target.value).catch((x) => error(x.message));
  };
}
export { uploadPlan, uploadBatch, inspect };
