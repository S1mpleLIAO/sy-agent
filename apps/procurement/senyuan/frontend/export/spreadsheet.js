import { esc, today, labels, toast } from '../components/controls.js';
import { ui } from '../state.js';
import { get } from '../workspace/navigation.js';
import { planHeaders, planMatches, asLines, filtered } from '../filters/search.js';
import { extensions, extKey } from '../forms/extra-fields.js';
import { columns } from '../tables/list.js';
function exportPlanLines() {
  const results = asLines(planMatches());
  if (!results.length) return toast('未找到可导出的明细');
  const keys = Object.keys(planHeaders);
  exportSheet(
    [Object.values(planHeaders), ...results.map((r) => keys.map((k) => r[k] ?? ''))],
    keys,
    '采购计划明细',
  );
}
function download(blob, name) {
  let a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 20000);
}
const utf = new TextEncoder(),
  dec = new TextDecoder();
function pack(parts) {
  let files = [],
    dirs = [],
    offset = 0,
    size = 0;
  const u16 = (n) => [n & 255, (n >>> 8) & 255],
    u32 = (n) => [...u16(n), ...u16(n >>> 16)];
  for (let [path, str] of Object.entries(parts)) {
    let data = utf.encode(str),
      name = utf.encode(path),
      crc = -1;
    for (let b of data) {
      crc ^= b;
      for (let i = 0; i < 8; i++) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
    }
    let h = [
        20,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        33,
        0,
        ...u32(~crc),
        ...u32(data.length),
        ...u32(data.length),
        ...u16(name.length),
        0,
        0,
      ],
      start = new Uint8Array([80, 75, 3, 4, ...h, ...name]),
      end = new Uint8Array([80, 75, 1, 2, 20, 0, ...h, ...Array(10).fill(0), ...u32(offset), ...name]);
    files.push(start, data);
    dirs.push(end);
    size += end.length;
    offset += start.length + data.length;
  }
  return new Blob(
    [
      ...files,
      ...dirs,
      new Uint8Array([
        80,
        75,
        5,
        6,
        0,
        0,
        0,
        0,
        ...u16(dirs.length),
        ...u16(dirs.length),
        ...u32(size),
        ...u32(offset),
        0,
        0,
      ]),
    ],
    { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' },
  );
}
function exportRows() {
  let a = ui.selected.size ? [...ui.selected].map(get) : filtered();
  if (!a.length) return toast('没有可导出的记录');
  const extras = extensions().filter((f) => f.export),
    core = [...columns, 'importDay', 'ordered', 'received'],
    keys = [...core, ...extras.map(extKey)],
    names = [...core.map((k) => labels[k]), ...extras.map((f) => f.label)];
  exportSheet(
    [names, ...a.map((r) => keys.map((k) => (k === 'vendor' ? r.vendor || r.sheet || '' : (r[k] ?? ''))))],
    keys,
    '采购台账',
  );
}
function excelLetter(i) {
  let out = '';
  for (i++; i; i = Math.floor((i - 1) / 26)) out = String.fromCharCode(65 + ((i - 1) % 26)) + out;
  return out;
}
function exportSheet(data, keys, sheet) {
  let xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
    ns = 'http://schemas.openxmlformats.org/',
    o = ns + 'officeDocument/2006/relationships',
    s = ns + 'spreadsheetml/2006/main',
    rel = (t, path) =>
      xml +
      '<Relationships xmlns="' +
      ns +
      'package/2006/relationships"><Relationship Id="rId1" Type="' +
      o +
      '/' +
      t +
      '" Target="' +
      path +
      '"/></Relationships>',
    mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.';
  let body = data
    .map(
      (r, j) =>
        '<row r="' +
        (j + 1) +
        '">' +
        r
          .map((v, i) => {
            let ref = excelLetter(i) + (j + 1);
            return typeof v === 'number' || (keys[i] === 'price' && /^\d+(\.\d+)?$/.test(v))
              ? '<c r="' + ref + '"><v>' + v + '</v></c>'
              : '<c r="' +
                  ref +
                  '" t="inlineStr"><is><t xml:space="preserve">' +
                  esc(v).replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g, '') +
                  '</t></is></c>';
          })
          .join('') +
        '</row>',
    )
    .join('');
  let book = pack({
    '[Content_Types].xml':
      xml +
      '<Types xmlns="' +
      ns +
      'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="' +
      mime +
      'sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="' +
      mime +
      'worksheet+xml"/></Types>',
    '_rels/.rels': rel('officeDocument', 'xl/workbook.xml'),
    'xl/workbook.xml':
      xml +
      '<workbook xmlns="' +
      s +
      '" xmlns:r="' +
      o +
      '"><sheets><sheet name="' +
      sheet +
      '" sheetId="1" r:id="rId1"/></sheets></workbook>',
    'xl/_rels/workbook.xml.rels': rel('worksheet', 'worksheets/sheet1.xml'),
    'xl/worksheets/sheet1.xml':
      xml +
      '<worksheet xmlns="' +
      s +
      '"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><cols>' +
      keys
        .map(
          (k, i) =>
            '<col min="' +
            (i + 1) +
            '" max="' +
            (i + 1) +
            '" width="' +
            (['spec', 'file', 'note', 'memo'].includes(k) ? 36 : 21) +
            '" customWidth="1"/>',
        )
        .join('') +
      '</cols><sheetData>' +
      body +
      '</sheetData><autoFilter ref="A1:' +
      excelLetter(keys.length - 1) +
      data.length +
      '"/></worksheet>',
  });
  download(book, '森远采购-' + sheet + '-' + today + '.xlsx');
  toast('已导出 ' + (data.length - 1) + ' 条记录');
}
export { exportPlanLines, download, utf, dec, pack, exportRows, excelLetter, exportSheet };
