// Shared by the Frappe workbench and the KnowWork procurement card.
// A browser confirmation is the only way to submit a ticket. This component only previews.
window.mountPlanBatch = function mountPlanBatch(root, files, inspect, preview, ready, division) {
  const mb = Number(document.querySelector('meta[name=sy-upload]')?.content);
  if (!Number.isInteger(mb) || mb < 1 || mb > 10) throw Error('上传配置有误');
  const pane = root.shadowRoot || root.attachShadow({ mode: 'open' });
  const esc = (v) =>
    String(v ?? '').replace(
      /[&<>"']/g,
      (c) =>
        ({
          '&': '&amp;',
          '<': '&lt;',
          '>': '&gt;',
          '"': '&quot;',
          "'": '&#39;',
        })[c],
    );
  let alive = true;
  const rows = files.map((f) => ({
    f,
    selected: true,
    book: null,
    sheet: '',
    issue: '',
    meta: {},
    confirmed: false,
  }));
  const pick = (s) => pane.querySelector(s);
  const all = (s) => Array.from(pane.querySelectorAll(s));
  const active = () => alive && root.isConnected && !root.closest('dialog:not([open])');
  pane.innerHTML = `<style>
    :host{display:block;min-width:0;max-width:100%;font-family:inherit;color:var(--text,#203455)}
    *{box-sizing:border-box}section{font-size:14px;line-height:1.55;text-align:left}
    .bar,.line,label{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
    .bar{justify-content:space-between;margin:7px 0}
    label{gap:6px;min-width:0}small,summary{font-size:13px;color:#607393}
    summary{cursor:pointer;color:#245cbb;padding:5px 0}
    fieldset{border:none;margin:0;padding:0;min-width:0}
    article{border:1px solid #dce4f0;border-radius:9px;padding:10px 13px;margin:8px 0;overflow-wrap:anywhere}
    .file{font-weight:600;flex:1;flex-wrap:nowrap}
    .warn{color:#a15307}.ok{color:#077456} .failed{background:#fff8ea;color:#894509;padding:6px 10px;border-radius:5px}
    input,button,select{font:inherit;color:inherit;min-width:0;max-width:100%;border-radius:6px;border:1px solid #cdd9eb;padding:5px 8px;background:transparent}
    input[type=checkbox]{accent-color:#2463eb;margin:0;width:16px;height:16px;flex-shrink:0;cursor:pointer}
    button{color:#245cc7;cursor:pointer}button:disabled{opacity:.5;cursor:default}button.primary{background:#245ee8;color:white;border-color:#245ee8;font-weight:600;padding:8px 14px}
    .inputs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(145px,100%),1fr));gap:8px;margin:8px 0}
    .inputs label{font-size:13px;color:#50658a;display:grid;grid-template-columns:minmax(0,1fr);gap:3px}
    .inputs input,.inputs select{width:100%;font-size:14px;color:#203455}
    .list{max-height:min(52vh,540px);overflow:auto;padding-right:4px}
    .scroll{overflow:auto;max-height:210px}table{border-collapse:collapse;font-size:13px;width:100%}
    td,th{border-bottom:1px solid #e6edf6;white-space:nowrap;padding:6px 10px;text-align:left}
    th{color:#455c80;background:#f5f8fd;position:sticky;top:0}
    [hidden]{display:none!important}
  </style><section>
    <div role="status" aria-live="polite"></div>
    <fieldset><div class="bar" id="head"></div><div class="list" id="list"></div>
    <div role="alert" class="warn"></div><div class="bar" id="actions"></div></fieldset></section>`;
  const status = pick('[role=status]'),
    alert = pick('[role=alert]'),
    list = pick('#list');
  const head = pick('#head'),
    actions = pick('#actions'),
    area = pick('fieldset');
  const msg = (e) => e?.message || '读取失败，请检查文件后重试';
  async function read(row, sheet = '') {
    row.issue = '';
    row.confirmed = false;
    row.sheet = sheet;
    row.book = null;
    row.meta = {};
    if (row.f.size === 0 || row.f.size > mb * 1048576 || !/\.xlsx$/i.test(row.f.name)) {
      row.issue = '请使用不超过 ' + mb + ' MB 的非空 .xlsx 文件';
      row.selected = false;
      return;
    }
    try {
      const b = await inspect(row.f, sheet);
      row.book = b;
      row.sheets = b.sheets;
      row.sheet = b.sheet || '';
      row.meta = { no: b.no || b.fileno || '', date: b.date || b.fileday || '', src: b.src || '' };
      row.issue = b.issue || '';
      row.selected = !!b.key;
    } catch (e) {
      row.issue = msg(e);
      row.selected = false;
    }
  }
  const canUse = (r) => !!r.book?.key;
  const included = () => rows.filter((r) => r.selected && canUse(r));
  function differences(r) {
    const b = r.book,
      m = r.meta;
    return b.warning || b.pending.length > 0 || m.no.trim() !== b.no || m.date !== b.date;
  }
  const detail = (b) => {
    if (!b?.key) return '';
    const body = b.lines
      .map(
        (l) =>
          '<tr>' +
          [l.n, l.name, l.spec, l.code, l.qty, l.due, l.note, l.flags.join('、')]
            .map((x) => '<td>' + esc(x) + '</td>')
            .join('') +
          '</tr>',
      )
      .join('');
    return (
      (b.pending.length
        ? '<div class="warn">' +
          b.pending
            .map((x) => '原表第 ' + esc(x.row) + ' 行 · ' + esc(x.reason) + '　' + esc(x.values.join(' ')))
            .join('<br>') +
          '</div>'
        : '') +
      '<div class="scroll"><table><thead><tr>' +
      ['序号', '品名', '规格 / 材质', '产品编码', '数量', '供货日期', '备注', '核对项']
        .map((x) => '<th>' + x + '</th>')
        .join('') +
      '</tr></thead><tbody>' +
      body +
      '</tbody></table></div>'
    );
  };
  function rowHTML(r, i) {
    const b = r.book,
      m = r.meta,
      ok = canUse(r);
    const title = esc(r.f.name);
    const sheet = r.sheets?.length
      ? '<label>需求工作表<select data-k="sheet"><option value="">请选择工作表</option>' +
        r.sheets
          .map((s) => '<option ' + (s === r.sheet ? 'selected' : '') + '>' + esc(s) + '</option>')
          .join('') +
        '</select></label>'
      : '';
    const controls = ok
      ? ['no', 'date', 'src']
          .map(
            (k, j) =>
              '<label>' +
              ['计划编号', '计划日期', '出处'][j] +
              '<input data-k="' +
              k +
              '" type="' +
              (k === 'date' ? 'date' : 'text') +
              '" value="' +
              esc(m[k]) +
              '"></label>',
          )
          .join('')
      : '';
    return (
      '<article><div class="bar"><label class="file"><input data-k="use" type="checkbox" ' +
      (ok ? '' : 'disabled ') +
      (r.selected && ok ? 'checked' : '') +
      '>' +
      (i + 1) +
      ' · ' +
      title +
      '</label>' +
      (ok
        ? '<small>' + b.lines.length + ' 条明细 · ' + b.sheets.length + ' 张表</small>'
        : '<span class="warn">' + (r.issue ? '暂不导入' : '待选工作表') + '</span>') +
      '<button type="button" data-k="retry">重新读取</button></div>' +
      (r.issue ? '<div class="failed">' + esc(r.issue) + '</div>' : '') +
      '<div class="inputs">' +
      sheet +
      controls + (ok && division ? division.assignmentFields(m) : '') +
      '</div>' +
      (ok
        ? '<small>表头　' +
          esc(b.no || '缺编号') +
          ' / ' +
          esc(b.date || '缺日期') +
          '　　文件名　' +
          esc(b.fileno || '无编号') +
          ' / ' +
          esc(b.fileday || '无日期') +
          '</small>' +
          '<details><summary>查看明细 · ' +
          b.lines.filter((l) => l.flags.length).length +
          ' 条需关注，' +
          b.pending.length +
          ' 条暂存</summary><div></div></details>' +
          '<label class="warn" ' +
          (differences(r) ? '' : 'hidden') +
          '><input type="checkbox" data-k="confirmed" ' +
          (r.confirmed ? 'checked' : '') +
          '>已核对编号、日期和暂存行，暂存行不参与生成台账</label>'
        : '') +
      '</article>'
    );
  }
  function update() {
    const n = included().length;
    status.textContent = '已选 ' + n + ' / ' + rows.length + ' 份　每份提取一张需求表，完整原件一并保存。';
    pick('#check').disabled = n === 0;
    alert.textContent = '';
  }
  function edit() {
    if (!active()) return;
    head.innerHTML =
      '<div class="line"><button type="button" id="all">全选可导入文件</button><button type="button" id="none">清空选择</button></div><small>请核对每份计划的编号、日期和出处</small>';
    list.innerHTML = rows.map(rowHTML).join('');
    actions.innerHTML =
      '<small>暂存及未勾选的明细不会生成台账</small><button type="button" id="check" class="primary">检查重复与差异</button>';
    pick('#all').onclick = () => {
      rows.forEach((r) => (r.selected = canUse(r)));
      edit();
    };
    pick('#none').onclick = () => {
      rows.forEach((r) => (r.selected = false));
      edit();
    };
    all('article').forEach((a, i) => {
      const r = rows[i],
        el = (k) => a.querySelector('[data-k="' + k + '"]');
      el('use').onchange = (e) => {
        r.selected = e.target.checked;
        update();
      };
      const reload = async (sheet) => {
        area.disabled = true;
        status.textContent = '正在读取 ' + r.f.name;
        await read(r, sheet);
        if (!active()) return;
        area.disabled = false;
        edit();
      };
      el('retry').onclick = () => reload(r.sheet);
      if (el('sheet'))
        el('sheet').onchange = (e) => {
          if (e.target.value) void reload(e.target.value);
          else e.target.value = r.sheet;
        };
      if (!canUse(r)) return;
      division?.bindAssignment(a, r.meta, true);
      const details = a.querySelector('details');
      details.ontoggle = () => {
        if (details.open && !details.lastElementChild.children.length)
          details.lastElementChild.innerHTML = detail(r.book);
      };
      for (const k of ['no', 'date', 'src'])
        el(k).oninput = (e) => {
          r.meta[k] = e.target.value;
          r.confirmed = false;
          el('confirmed').checked = false;
          el('confirmed').parentElement.hidden = !differences(r);
          update();
        };
      el('confirmed').onchange = (e) => {
        r.confirmed = e.target.checked;
        update();
      };
    });
    pick('#check').onclick = check;
    update();
  }
  async function renew() {
    area.disabled = true;
    try {
      for (const row of included()) {
        if (!active()) return;
        status.textContent = '核对超时，正在重新读取 ' + row.f.name;
        const previous = row.meta;
        await read(row, row.sheet);
        row.meta = previous;
      }
      if (!active()) return;
      edit();
      alert.textContent = '核对超时，已重新检查所选原件。请核对文件范围和补填信息，再次确认。';
    } finally {
      area.disabled = false;
    }
  }
  async function check() {
    const selected = included();
    if (!selected.length || area.disabled) return;
    for (const r of selected) {
      const { no, date, src } = r.meta;
      if (!no.trim() || !date || !src.trim() || (differences(r) && !r.confirmed)) {
        alert.textContent = r.f.name + '　请填写编号、日期和出处，并勾选需核对的差异。';
        all('article')[rows.indexOf(r)].scrollIntoView({ block: 'nearest' });
        return;
      }
    }
    area.disabled = true;
    status.textContent = '正在检查系统已有计划及本批重复项…';
    alert.textContent = '';
    try {
      const data = selected.map((r) => ({
        key: r.book.key,
        no: r.meta.no.trim(),
        date: r.meta.date,
        src: r.meta.src.trim(),
        ...(division ? {purchaseCategory:r.meta.purchaseCategory,buyer:r.meta.buyer} : {}),
        confirmed: r.confirmed,
      }));
      const result = await preview({ kind: 'batch_import', files: data });
      if (!active()) return;
      const omitted = rows.filter((r) => !selected.includes(r));
      status.textContent =
        '将导入 ' +
        result.count +
        ' 份计划，共 ' +
        result.lineCount +
        ' 条明细，跳过 ' +
        (rows.length - result.count) +
        ' 份。';
      head.innerHTML = '<small>仅保存下方标为“待导入”的计划及原件，生成台账需另行确认。</small>';
      list.innerHTML =
        (result.warnings || []).map((w) => '<p class="warn">' + esc(w) + '</p>').join('') +
        result.rows
          .map(
            (r, idx) =>
              '<article><b class="' +
              (r.reason ? 'warn' : 'ok') +
              '">' +
              esc(r.reason || '待导入') +
              '</b>　<strong>' +
              esc(r.no) +
              '</strong>　' +
              esc(r.filename) +
              '<br><small>' +
              (division ? division.assignmentText(data[idx]) + '　' : '') +
              [r.date, r.src, r.sheet, r.count + ' 条明细', r.pending + ' 条暂存'].map(esc).join('　') +
              '</small>' +
              (r.changes?.length
                ? '<details><summary>查看 ' +
                  r.changes.length +
                  ' 项差异</summary>' +
                  r.changes.map(esc).join('<br>') +
                  '</details>'
                : '') +
              '</article>',
          )
          .join('') +
        omitted
          .map(
            (r) =>
              '<article><b class="warn">跳过</b>　' +
              esc(r.f.name) +
              '　' +
              esc(r.issue || (!canUse(r) ? '未选择工作表' : '未勾选')) +
              '</article>',
          )
          .join('');
      list.scrollTop = 0;
      if (result.ticket) {
        actions.innerHTML = '';
        ready(result, edit, renew);
      } else {
        actions.innerHTML = '<button type="button" id="back">返回修改</button>';
        pick('#back').onclick = edit;
      }
    } catch (e) {
      if (active() && e.expired) await renew();
      else if (active()) {
        update();
        alert.textContent = msg(e);
      }
    } finally {
      area.disabled = false;
    }
  }
  async function start() {
    if (files.length < 1 || files.length > 10) {
      alert.textContent = '每批请选择 1 至 10 份采购计划。';
      return;
    }
    area.disabled = true;
    for (const [i, r] of rows.entries()) {
      if (!active()) return;
      status.textContent = '正在读取 ' + (i + 1) + ' / ' + files.length + '　' + r.f.name;
      await read(r);
    }
    area.disabled = false;
    edit();
  }
  void Promise.resolve().then(start);
  return () => {
    alive = false;
  };
};
