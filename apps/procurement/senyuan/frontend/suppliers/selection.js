import { assignmentText } from '../forms/assignment.js';
import { $, esc, toast, modal, error, grid } from '../components/controls.js';
import { ui } from '../state.js';
import { linked } from '../workspace/navigation.js';
import { extForm, readExt } from '../forms/extra-fields.js';
import { cell } from '../tables/list.js';
import { warning } from '../plans/details.js';
import { tool, start, escRows, wire, confirmOnce } from '../api/confirmation.js';
async function pickPlans(opts = {}) {
  try {
    await start();
  } catch (e) {
    toast(e.message);
    return;
  }
  const ids = opts.ids && new Set(opts.ids);
  const plans = ui.state.plans.filter(
    (p) => (!opts.nos || opts.nos.includes(p.no)) && p.lines.some((l) => !linked(p.no, l.n)),
  );
  if (!plans.length) return modal('生成台账', '<p>没有可分配的需求，请查看计划及已关联台账。</p>');
  const h = plans
    .map((p, i) => {
      const ls = p.lines.filter((l) => !linked(p.no, l.n) && (!ids || ids.has(l.sourceLine)));
      if (!ls.length) return '';
      return (
        '<details class="sa-plan" ' +
        (plans.length === 1 || ids || i === 0 ? 'open' : '') +
        '><summary><label><input type="checkbox" class="sa-all"> ' +
        esc(p.no) +
        '　' +
        esc(p.date) + '　' + assignmentText(p) +
        '　' +
        ls.length +
        ' 条待处理</label></summary>' +
        warning(p) +
        grid(
          ['选择', '序号', '品名', '规格 / 材质', '需求', '剩余', '进度'],
          ls.map(
            (l) =>
              '<tr><td><input type="checkbox" name="sa-line" value="' +
              esc(l.sourceLine) +
              '" ' +
              ((opts.nos || ids) && (!opts.numbers || opts.numbers.includes(String(l.n))) ? 'checked' : '') +
              '></td>' +
              [l.n, l.name, l.spec ?? '', l.qty, l.remaining + l.unit, l.progress]
                .map(cell)
                .join('') +
              '</tr>',
          ),
        ) +
        '</details>'
      );
    })
    .join('');
  if (!h) return modal('生成台账', '查询结果中没有待分配明细。');
  modal(
    '选择采购明细',
    '<p class="small">可跨计划勾选，只展示尚未全部分配的明细。请核对表头及异常提示。</p>' + h,
    '查询供应商与已有台账',
    async (d, form) => {
      const ids = new Set(new FormData(form).getAll('sa-line')),
        batches = [];
      if (!ids.size) throw Error('请选择至少一条需求');
      for (const p of plans) {
        const lines = p.lines.filter((l) => ids.has(l.sourceLine));
        if (!lines.length) continue;
        const input = { no: p.no, rev: p.rev, numbers: lines.map((l) => l.n) };
        const info = await tool('api.recommend_suppliers', input);
        batches.push({ p, lines, input, info });
      }
      if (form.isConnected && $('dlg').open) choices(batches);
    },
    'wide',
  );
  wire('.sa-all', (x) =>
    x
      .closest('details')
      .querySelectorAll('[name=sa-line]')
      .forEach((y) => (y.checked = x.checked)),
  );
}
function choices(batches) {
  const all = batches.flatMap((b) => b.lines.map((l) => ({ b, l, m: b.info.find((x) => x.n === l.n) })));
  const vendor = (v = '', qty = '') =>
    '<div class="sa-part"><input placeholder="选择或填写供应商" maxlength="140" list="sa-vendors" class="sa-v" value="' +
    esc(v) +
    '"><input type="number" min="0.000001" step="0.000001" placeholder="采购数量" class="sa-q" value="' +
    esc(qty) +
    '"></div>';
  let html =
    '<datalist id="sa-vendors">' +
    ui.suppliers.map((s) => '<option value="' + esc(s) + '">').join('') +
    '</datalist><div class="flex"><input id="sa-mass" list="sa-vendors" placeholder="批量填写供应商"><button type="button" id="sa-fill">填入空白项</button><small>取消勾选可暂缓处理</small></div>';
  html =
    '<div class="actions" style="flex-wrap:wrap"><button type="button" class="blue" id="sa-adopt">一键采用推荐</button><small id="sa-adopt-note" role="status">仅填入已勾选行的唯一推荐，保留已选供应商、拆分和数量。</small></div>' +
    html;
  html +=
    all
      .map(({ p, b, l, m }, i) => {
        const v = m.defaultVendor || '';
        return (
          '<section class="sa-card"><label><input type="checkbox" checked class="sa-use"> <b>' +
          esc(b.p.no) +
          ' · 第 ' +
          l.n +
          ' 条　' +
          esc(l.name) +
          '</b>　待分配 ' +
          esc(l.remaining + l.unit) +
          '</label><p class="small">' +
          esc([l.spec, l.code, l.drawing, l.note].filter(Boolean).join('　')) +
          '</p>' +
          (m.flags.length || b.p.warning
            ? '<label class="notice warn"><input type="checkbox" class="sa-review"> 已核对 ' +
              esc([...new Set(m.flags.map((x) => x.reason))].join('、') || b.p.warning) +
              '</label><details><summary>查看异常依据</summary>' +
              m.flags
                .map((x) => '<div>' + esc([x.reason, x.id, x.spec, x.code].join(' ')) + '</div>')
                .join('') +
              '</details>'
            : '') +
          (m.possible.length
            ? '<div class="notice warn">疑似重复，请先选择操作。<select class="sa-action"><option value="">请核对</option><option value="new">确认是不同需求，继续新建</option>' +
              m.possible
                .map(
                  (x) =>
                    '<option value="' +
                    esc(x.id) +
                    '" ' +
                    (x.blocked ? 'disabled' : '') +
                    '>关联 ' +
                    esc(x.id + ' ' + x.vendor + ' ' + x.qty + ' ' + (x.blocked || '')) +
                    '</option>',
                )
                .join('') +
              '</select></div>' +
              m.possible
                .map(
                  (x) =>
                    '<small>' +
                    esc(
                      [
                        x.id,
                        x.item,
                        x.spec,
                        x.code,
                        x.day,
                        x.qty,
                        x.vendor,
                        x.contract,
                        x.arrival,
                        x.payment,
                        x.invoice,
                        x.blocked,
                      ]
                        .filter(Boolean)
                        .join(' · '),
                    ) +
                    '</small>',
                )
                .join('<br>')
            : '') +
          '<div class="sa-new"><div class="actions">' +
          (m.options
            .map(
              (x, j) =>
                '<button type="button" class="sa-opt" data-j="' +
                j +
                '">' +
                (m.bulkVendor === x.vendor ? '可一键采用 · ' : '') +
                esc(x.vendor) +
                ' · ' +
                x.count +
                ' 条 / ' +
                esc(x.last) +
                ' · ' +
                ({
                  exact: '完全匹配',
                  drawing: '图号参考',
                  no_code: '品名和规格一致，编码不全',
                  no_spec: '品名和编码一致，规格不全',
                }[x.kind] || '参考') +
                '</button>',
            )
            .join('') || '<small>暂无历史匹配，请人工选择。</small>') +
          '</div>' +
          extForm({}, false, true) +
          '<div class="sa-parts">' +
          '<div class="sa-parts-head">' +
          '<button type="button" class="sa-reset">重置</button>' +
          '</div>' +
          vendor(v, l.remaining) +
          '</div><div class="actions"><button type="button" class="sa-split">拆分采购</button><span class="sa-balance"></span></div><div class="sa-diff" hidden><input type="text" placeholder="数量差异原因" class="sa-reason" maxlength="100"> <label><input type="checkbox" class="sa-close"> 余量无需采购</label> <label><input type="checkbox" class="sa-over"> 确认超量采购</label></div></div></section>'
        );
      })
      .join('') + '<label><input id="sa-add" type="checkbox"> 已核对并同意新增名录外供应商（如有）</label>';
  modal(
    '选择供应商与分配数量',
    html,
    '预览入账清单',
    async (d, form) => {
      const out = batches.map((b) => ({
        ...b.input,
        numbers: [],
        confirmed: true,
        parts: {},
        vendors: {},
        links: {},
        reviews: {},
        acknowledged: {},
        add_supplier: $('sa-add').checked,
      }));
      const add = await Promise.all(
        [...form.querySelectorAll('.sa-card')].map((card) =>
          card.querySelector('.sa-use').checked && (card.querySelector('.sa-action')?.value ?? 'new') === 'new'
            ? readExt(card)
            : {},
        ),
      );
      form.querySelectorAll('.sa-card').forEach((card, i) => {
        const { b, l, m } = all[i],
          v = out[batches.indexOf(b)],
          k = l.n;
        if (!card.querySelector('.sa-use').checked) return;
        const review = card.querySelector('.sa-review');
        if (review && !review.checked) throw Error(b.p.no + ' 第 ' + k + ' 条需要复核');
        v.numbers.push(k);
        v.reviews[k] = m.review;
        const act = card.querySelector('.sa-action')?.value ?? 'new';
        if (!act) throw Error('请先核对疑似重复项');
        v.parts[k] = { rev: l.allocRev };
        if (act === 'new') {
          const rows = [...card.querySelectorAll('.sa-part')].map((t) => ({
            vendor: t.querySelector('.sa-v').value.trim(),
            qty: t.querySelector('.sa-q').value,
          }));
          v.vendors[k] = rows[0].vendor;
          v.acknowledged[k] = m.possible.map((x) => x.id).sort();
          Object.assign(v.parts[k], add[i], {
            rows,
            bulk: card.dataset.adopted === '1',
            reason: card.querySelector('.sa-reason').value,
            over: card.querySelector('.sa-over').checked,
            close: card.querySelector('.sa-close').checked,
          });
        } else v.links[k] = { id: act, rev: m.possible.find((x) => x.id === act).rev, confirmed: true };
      });
      const batches2 = out.filter((v) => v.numbers.length);
      if (!batches2.length) throw Error('请勾选至少一条需要处理的明细');
      const r = await tool('agent.prepare', { kind: 'generate', batches: batches2 });
      if (!form.isConnected || !$('dlg').open) return;
      const preview = document.createElement('div');
      preview.innerHTML =
        '<div class="notice">暂缓 ' +
        (all.length - batches2.reduce((n, v) => n + v.numbers.length, 0)) +
        ' 条。请核对以下供应商、数量和操作，提交后正式入账。</div>' +
        (r.warnings || []).map((msg) => '<div class="notice" role="alert">' + esc(msg) + '</div>').join('') +
        escRows(['计划', '序号', '物料', '操作', '供应商 / 原因', '数量'], r.summary);
      const stack = form.querySelector('.body .stack'),
        submit = form.querySelector('[type=submit]'),
        back = document.createElement('button');
      back.type = 'button';
      back.textContent = '返回修改';
      stack.hidden = true;
      stack.style.display = 'none';
      stack.after(preview);
      submit.before(back);
      submit.textContent = '确认生成与关联';
      const previous = form.onsubmit;
      back.onclick = () => {
        form.onsubmit = previous;
        stack.hidden = false;
        stack.style.display = '';
        back.remove();
        preview.remove();
        submit.textContent = '预览入账清单';
        error('');
      };
      form.onsubmit = async (e) => {
        e.preventDefault();
        if (submit.disabled) return;
        submit.disabled = back.disabled = true;
        try {
          const v = await confirmOnce(r.ticket);
          const note = '已处理 ' + v.ids.length + ' 条台账　' + v.ids.join('、');
          modal('处理完成', esc(note));
        } catch (ex) {
          error(ex.message);
          back.disabled = false;
        }
      };
    },
    'wide',
  );
  const cards = [...$('dlg').querySelectorAll('.sa-card')];
  const adopt = $('sa-adopt');
  const eligible = (card, i) =>
    all[i].m.bulkVendor &&
    card.querySelector('.sa-use').checked &&
    (card.querySelector('.sa-action')?.value ?? 'new') === 'new' &&
    card.querySelectorAll('.sa-part').length === 1 &&
    !card.querySelector('.sa-v').value.trim();
  function updateCount() {
    const n = cards.filter(eligible).length;
    adopt.textContent = '一键采用推荐（' + n + '）';
    adopt.disabled = !n;
  }
  adopt.onclick = () => {
    let count = 0;
    cards.forEach((card, i) => {
      if (!eligible(card, i)) return;
      card.querySelector('.sa-v').value = all[i].m.bulkVendor;
      card.dataset.adopted = '1';
      count++;
    });
    $('sa-adopt-note').textContent = '已填入 ' + count + ' 条唯一供应商推荐，未提交。请核对后预览。';
    updateCount();
  };
  cards.forEach((c, i) => {
    const { l, m } = all[i],
      one = (k) => c.querySelector('.sa-' + k);
    function calc() {
      c.querySelectorAll('[data-extension]').forEach(
        (input) => (input.disabled = !one('use').checked || (one('action')?.value ?? 'new') !== 'new'),
      );
      const left =
        Math.round(
          (+l.remaining - [...c.querySelectorAll('.sa-q')].reduce((n, x) => n + Number(x.value), 0)) * 1e6,
        ) / 1e6;
      one('diff').hidden = !left;
      one('balance').textContent =
        left > 0 ? '剩余 ' + left + l.unit : left < 0 ? '超量 ' + -left + l.unit : '已分配完毕';
      one('new').hidden = !!one('action') && one('action').value !== 'new';
    }
    if (m.defaultVendor) c.dataset.adopted = '1';
    calc();
    c.oninput = c.onchange = (e) => {
      if (e.target.matches('.sa-v,.sa-action')) delete c.dataset.adopted;
      calc();
      if (e.target.matches('.sa-v,.sa-action,.sa-use')) updateCount();
    };
    c.querySelectorAll('.sa-opt').forEach(
      (x) =>
        (x.onclick = () => {
          one('v').value = m.options[x.dataset.j].vendor;
          delete c.dataset.adopted;
          updateCount();
        }),
    );
    one('split').onclick = () => {
      delete c.dataset.adopted;
      one('parts').insertAdjacentHTML('beforeend', vendor());
      const row = one('parts').lastElementChild;
      row.insertAdjacentHTML('beforeend', '<button type="button">移除</button>');
      row.lastElementChild.onclick = () => {
        row.remove();
        calc();
        updateCount();
      };
      calc();
      updateCount();
    };
    one('reset').onclick = () => {
      c.querySelectorAll('.sa-v').forEach((input) => (input.value = ''));
      delete c.dataset.adopted;
      updateCount();
    };
    calc();
  });
  updateCount();
  $('sa-fill').onclick = () => {
    cards.forEach((c) => {
      const v = c.querySelector('.sa-v');
      if (c.querySelector('.sa-use').checked && !v.value) {
        v.value = $('sa-mass').value;
        delete c.dataset.adopted;
      }
    });
    updateCount();
  };
}
export { pickPlans, choices };
