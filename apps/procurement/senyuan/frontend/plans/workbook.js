import { $, esc, attr, btn, pad, modal, grid } from '../components/controls.js';
import { plan } from '../workspace/navigation.js';
import { validateLine, warning } from '../plans/details.js';
import { ui } from '../state.js';
import { dec } from '../export/spreadsheet.js';
import { fetchFile } from '../api/workbench.js';
import { fileLimit, uploadMB } from '../settings.js';
function original(name, raw) {
  if (!raw) throw Error('未读取到附件原件');
  let b = raw;
  return new File([Uint8Array.from(atob(b), (c) => c.charCodeAt(0))], name);
}
function parsePlanDate(value) {
  const t = String(value ?? '').trim();
  if (/^\d{5}(?:\.\d+)?$/.test(t))
    return new Date((Math.floor(Number(t)) - 25569) * 86400000).toISOString().slice(0, 10);
  const m = t.match(/(?:^|\D)(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})(?!\d)/);
  if (!m) return '';
  const iso = m[1] + '-' + pad(m[2]) + '-' + pad(m[3]);
  const day = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  return day.toISOString().slice(0, 10) === iso ? iso : '';
}
function sheetRows(doc, strings, title) {
  let rows = [],
    last = 1;
  const pos = (v) => [...v.replace(/[^A-Z]/g, '')].reduce((a, c) => a * 26 + c.charCodeAt(0) - 64, 0);
  for (let row of doc.getElementsByTagNameNS('*', 'row')) {
    let cells = {},
      n = Number(row.getAttribute('r'));
    for (let c of row.getElementsByTagNameNS('*', 'c')) {
      let ref = c.getAttribute('r'),
        x = pos(ref),
        v = c.getElementsByTagNameNS('*', 'v')[0]?.textContent || '',
        t = c.getAttribute('t');
      let val = t === 's' ? strings[+v] : t === 'inlineStr' ? c.textContent : v;
      if (val === '' || val == null) continue;
      if (x > 200 || rows.length >= 5000) throw Error('工作表太大，请下载原件查看。');
      if (
        x === 5 &&
        /^\d{5}$/.test(val) &&
        +val > 30000 &&
        +val < 60000 &&
        ['计划', '洗扫车对照', '冬季除雪长周期件'].includes(title)
      )
        val = parsePlanDate(val);
      cells[x] = val;
      last = Math.max(last, x);
    }
    if (Object.keys(cells).length) rows.push({ n, cells });
  }
  let merged = {};
  for (let m of doc.getElementsByTagNameNS('*', 'mergeCell')) {
    let [a, b] = m.getAttribute('ref').split(':');
    if (a && b && a.match(/\d+/)[0] === b.match(/\d+/)[0])
      merged[a.match(/\d+/)[0] + '-' + pos(a)] = pos(b) - pos(a) + 1;
  }
  return { rows, last, merged };
}
function columnLetter(n) {
  return n > 26
    ? columnLetter(Math.floor((n - 1) / 26)) + String.fromCharCode(65 + ((n - 1) % 26))
    : String.fromCharCode(n + 64);
}

async function preview(no, i = 0) {
  let p = plan(no),
    ticket = ++ui.previewIndex,
    priorDialog = $('dlg').open;
  try {
    let file = await fetchFile('plan', no);
    let { rows, last, merged } = await parseBook(file, i);
    if (ui.previewIndex !== ticket || (priorDialog && !$('dlg').open)) return;
    let tab = p.sheetNames[i],
      isMain = tab === '计划';
    let tools = p.sheetNames
      .map((name, j) => btn(esc(name), 'preview(' + attr(no) + ',' + j + ')', '', j === i ? 'on' : ''))
      .join('');
    let head = ['行号', ...Array.from({ length: last }, (_, j) => columnLetter(j + 1))];
    let table = grid(
      head,
      rows.map(({ n, cells }) => {
        let s =
          '<tr class="' +
          (isMain && n === 1 ? 'titleRow' : isMain && n === 2 ? 'headerRow' : '') +
          '"><td>' +
          n +
          '</td>';
        for (let j = 1; j <= last;) {
          let w = Math.min(last + 1 - j, merged[n + '-' + j] || 1);
          s += '<td colspan="' + w + '">' + esc(cells[j] || '') + '</td>';
          j += w;
        }
        return s + '</tr>';
      }),
    );
    modal(
      '原件预览 · ' + esc(no),
      '<div class="between actions"><b>' +
        esc(p.file) +
        '</b><small>共 ' +
        p.sheetNames.length +
        ' 张工作表　·　隐藏全空行，保留原行号</small></div>' +
        warning(p) +
        '<div class="sheetTools">' +
        tools +
        '</div>' +
        table +
        '<small>当前工作表　' +
        esc(tab) +
        '　·　' +
        rows.length +
        ' 个非空行　·　' +
        (isMain ? '采购计划明细来源' : '仅作参考，不计入采购需求') +
        '。此处展示原始内容，完整格式请下载原件。</small>',
      '',
      null,
      'wide book',
      btn('查看计划明细', 'detail(' + attr(no) + ')', 'ClipboardList') +
        btn('下载原件', 'downloadPlan(' + attr(no) + ')', 'Download', 'blue'),
    );
  } catch (e) {
    modal(
      '原件预览',
      '<p>' + esc(e.message) + '</p>',
      '',
      null,
      '',
      btn('下载原件', 'downloadPlan(' + attr(no) + ')', 'Download', 'blue'),
    );
  }
}
async function parseBook(file, sheetIndex = -1) {
  if (!/\.xlsx$/i.test(file.name) || file.size > fileLimit)
    throw Error('请使用小于 ' + uploadMB + ' 兆的 .xlsx 文件。');
  let buf = new Uint8Array(await file.arrayBuffer()),
    view = new DataView(buf.buffer),
    u16 = (p) => view.getUint16(p, true),
    u32 = (p) => view.getUint32(p, true),
    z = buf.length - 22,
    dir = new Map();
  while (z >= 0 && u32(z) !== 0x06054b50) z--;
  if (z < 0) throw Error('文件格式无法识别。');
  for (let n = u16(z + 10), p = u32(z + 16); n--;) {
    let length = u16(p + 28),
      path = dec.decode(buf.slice(p + 46, p + 46 + length)),
      start = u32(p + 42);
    dir.set(path, {
      p: start + 30 + u16(start + 26) + u16(start + 28),
      size: u32(p + 20),
      out: u32(p + 24),
      method: u16(p + 10),
    });
    p += 46 + length + u16(p + 30) + u16(p + 32);
  }
  async function xml(path) {
    let e = dir.get(path);
    if (!e || e.out > 16000000) throw Error('缺少计划页或工作表过大。');
    let a = buf.slice(e.p, e.p + e.size);
    if (e.method === 8) {
      let stream = new Blob([a]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
      let reader = stream.getReader(),
        size = 0,
        parts = [];
      while (true) {
        let { done, value } = await reader.read();
        if (done) break;
        if ((size += value.length) > 16000000) {
          reader.cancel();
          throw Error('工作表过大。');
        }
        parts.push(value);
      }
      a = new Uint8Array(await new Blob(parts).arrayBuffer());
    }
    return new DOMParser().parseFromString(dec.decode(a), 'application/xml');
  }
  let wb = await xml('xl/workbook.xml'),
    sheets = [...wb.getElementsByTagNameNS('*', 'sheet')],
    sheetNames = sheets.map((s) => s.getAttribute('name')),
    sh = sheetIndex >= 0 ? sheets[sheetIndex] : sheets.find((x) => x.getAttribute('name').trim() === '计划');
  if (!sh) throw Error('没有名为「计划」的工作表。');
  let rel = await xml('xl/_rels/workbook.xml.rels'),
    path = [...rel.getElementsByTagNameNS('*', 'Relationship')]
      .find((r) => r.getAttribute('Id') === sh.getAttribute('r:id'))
      .getAttribute('Target');
  let strings = dir.has('xl/sharedStrings.xml')
    ? [...(await xml('xl/sharedStrings.xml')).getElementsByTagNameNS('*', 'si')].map((n) => n.textContent)
    : [];
  let doc = await xml(path.startsWith('/') ? path.slice(1) : 'xl/' + path),
    table = [];
  for (let row of doc.getElementsByTagNameNS('*', 'row')) {
    let r = {};
    for (let c of row.getElementsByTagNameNS('*', 'c')) {
      let v = c.getElementsByTagNameNS('*', 'v')[0]?.textContent || '',
        t = c.getAttribute('t');
      r[c.getAttribute('r').replace(/\d/g, '')] = (
        t === 's' ? strings[+v] : t === 'inlineStr' ? c.textContent : v
      )?.trim();
    }
    table.push(r);
  }
  if (sheetIndex >= 0) return sheetRows(doc, strings, sh.getAttribute('name'));
  let title = table[0]?.A || '',
    lines = table
      .filter((r) => /^\d+$/.test(r.A))
      .map((r) => ({
        n: +r.A,
        name: r.B || '',
        spec: r.C || '',
        qty: r.D || '',
        due: parsePlanDate(r.E),
        code: r.F || '',
        note: r.G || '',
        raw: r.E,
        extra: r.H,
      }));
  if (
    !lines.length ||
    lines.length > 2000 ||
    lines.some((l) => !validateLine(l) || (l.raw && !l.due)) ||
    new Set(lines.map((l) => l.n)).size !== lines.length
  )
    throw Error('请核对序号、品名、数量及供货日期，使用现有液压计划列序。');
  let headerNo = title.match(/[A-Za-z]+-\d+/)?.[0] || '',
    fileNo = file.name.match(/液压(\d+)\.xlsx$/i)?.[1],
    fileDate = parsePlanDate(file.name),
    warning = '';
  if (fileNo && ('YY-' + fileNo !== headerNo || (fileDate && fileDate !== parsePlanDate(title))))
    warning =
      '文件名为 ' +
      file.name +
      '，表头为 ' +
      headerNo +
      '（' +
      parsePlanDate(title) +
      '）。暂按表头展示，生成前请核对。';
  return {
    sheetNames,
    headerNo,
    fileNo: fileNo ? 'YY-' + fileNo : '',
    warning,
    no: title.match(/[A-Za-z]+-\d+/)?.[0] || '',
    date: parsePlanDate(title),
    src: file.name.includes('液压') ? '液压' : '',
    lines,
    file: file.name,
  };
}
export { original, parsePlanDate, sheetRows, columnLetter, preview, parseBook };
