import { esc, uniq, error } from '../components/controls.js';
import { ui } from '../state.js';
import { uid } from '../workspace/navigation.js';
import { original } from '../plans/workbook.js';
import { download } from '../export/spreadsheet.js';
import { to64, rpc } from '../api/workbench.js';
import { fileLimit, uploadMB } from '../settings.js';
const extensions = () => ui.state.extensions || [];
const extKey = (f) => 'ex_' + f.key;
function extFilters() {
  return extensions()
    .filter((f) => f.filter)
    .map((f) => {
      const k = extKey(f),
        list = uniq(ui.state.rows.map((r) => r[k]).filter((v) => v !== '' && v != null));
      return (
        '<select aria-label="' +
        esc(f.label) +
        '" style="max-width:180px" onchange="filters[\'' +
        k +
        '\']=this.value;refine()"><option value="">全部' +
        esc(f.label) +
        '</option>' +
        list
          .map(
            (v) =>
              '<option value="' +
              esc(v) +
              '" ' +
              (ui.filters[k] === v ? 'selected' : '') +
              '>' +
              esc(v) +
              '</option>',
          )
          .join('') +
        '</select>'
      );
    })
    .join('');
}
function extForm(r, archived = false, requiredOnly = false) {
  const fields = extensions().filter((f) => !requiredOnly || (f.required && f.edit));
  if (!fields.length) return '';
  return (
    '<h3>扩展信息</h3><div class="grid sy-extras">' +
    fields
      .map((f) => {
        const k = extKey(f),
          v = r[k] ?? f.default ?? '',
          t = f.type;
        const label = esc(f.label) + (f.required && !archived ? ' <span style="color:#c14b28">*</span>' : '');
        const flags =
          ' data-extension="' +
          f.key +
          '" aria-label="' +
          esc(f.label) +
          '" ' +
          (f.required && !archived && t !== 'Check' && !(t === 'Attach' && v) ? 'required ' : '');
        let control = '';
        if (t === 'Attach' && v)
          control =
            '<button type="button" class="link" data-doc="' +
            esc(r.ledger) +
            '" data-field="' +
            f.key +
            '" onclick="downloadExt(this)">' +
            esc(v) +
            '</button>';
        if (!f.edit || archived)
          control = control || '<div style="white-space:pre-wrap">' + esc(v || '—') + '</div>';
        else if (t === 'Attach')
          control += '<input type="file" accept=".pdf,.doc,.docx,.png,.jpg,.jpeg" ' + flags + '>';
        else if (t === 'Check')
          control =
            '<input type="checkbox" ' + flags + (v === '是' || String(v) === '1' ? ' checked' : '') + '>';
        else if (t === 'Select')
          control =
            '<select ' +
            flags +
            '><option value="">请选择</option>' +
            f.options
              .map(
                (x) =>
                  '<option value="' + esc(x) + '" ' + (x === v ? 'selected' : '') + '>' + esc(x) + '</option>',
              )
              .join('') +
            '</select>';
        else if (t === 'Text' || t === 'Small Text')
          control = '<textarea ' + flags + ' maxlength="10000">' + esc(v) + '</textarea>';
        else if (t === 'Link') {
          const id = 'ext-options-' + uid();
          control =
            '<input type="text" autocomplete="off" value="' +
            esc(v) +
            '" list="' +
            id +
            '" ' +
            flags +
            ' onfocus="findExt(this)" oninput="findExt(this)"><datalist id="' +
            id +
            '"></datalist>';
        } else {
          const tp = t === 'Date' ? 'date' : ['Int', 'Float', 'Currency'].includes(t) ? 'number' : 'text';
          control =
            '<input type="' +
            tp +
            '" value="' +
            esc(v) +
            '" ' +
            flags +
            ' maxlength="' +
            f.length +
            '" step="' +
            (t === 'Int' ? '1' : 'any') +
            '" ' +
            (f.nonNegative ? 'min="0"' : '') +
            '>';
        }
        return (
          '<label class="field" style="min-width:0;overflow-wrap:anywhere">' + label + control + '</label>'
        );
      })
      .join('') +
    '</div>'
  );
}
function findExt(el) {
  clearTimeout(el.lookup);
  const query = el.value;
  el.lookup = setTimeout(async () => {
    try {
      const rows = await rpc('lookup_extra', null, { key: el.dataset.extension, query });
      if (el.isConnected && el.value === query) el.list.replaceChildren(...rows.map((v) => new Option(v, v)));
    } catch (e) {
      error(e.message);
    }
  }, 190);
}
async function downloadExt(button) {
  try {
    const r = await rpc('download_extra', null, { ledger: button.dataset.doc, key: button.dataset.field });
    download(original(r.name, r.content), r.name);
  } catch (e) {
    error(e.message);
  }
}
async function readExt(form, row = {}) {
  const extension = {},
    extensionFiles = {};
  for (const el of form.querySelectorAll('[data-extension]')) {
    const key = el.dataset.extension;
    if (el.type === 'file') {
      const file = el.files[0];
      if (!file) continue;
      if (file.size > fileLimit) throw Error('单个附件不能超过 ' + uploadMB + ' MB');
      extensionFiles[key] = { name: file.name, data: await to64(file) };
    } else {
      let value = el.type === 'checkbox' ? (el.checked ? '是' : '否') : el.value;
      if (value !== row['ex_' + key]) extension[key] = value;
    }
  }
  return { extension, extensionFiles };
}
export { extensions, extKey, extFilters, extForm, findExt, downloadExt, readExt };
