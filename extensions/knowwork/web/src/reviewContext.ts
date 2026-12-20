import type { Group } from './ledgerDraft';
import type { Receipt } from './procurementTypes';

// Only the current member's visible draft goes into the native, dismissible context.
// Never include an attachment, free-form remarks, preview tickets or proposal codes.
export function field(value: string) {
  return value.replace(/[\u0000-\u001f\u007f【】]/g, ' ').trim().slice(0, 80);
}

export function ledgerContext(groups: Group[], status: string) {
  const count = groups.reduce((n, g) => n + g.selected.length, 0);
  const names = groups.map((g) => field(g.plan.no));
  const label = (names.length === 1 ? names[0] : names.length + ' 份计划') + ' · 已选 ' + count + ' 条 · ' + status;
  const ranges = groups.map((g, i) => names[i] + ' 已选原序号[' + g.selected.join(',') + ']').join('，');
  const detail: string[] = [];
  for (const g of groups) {
    for (const k of g.selected) {
      const d = g.drafts[k]!;
      const allocation = d.link ? '关联已有台账' :
        d.rows.map((r) => JSON.stringify(field(r.vendor) || '待选') + '×' + field(String(r.qty))).join('、');
      detail.push((groups.length > 1 ? field(g.plan.no) : '') + '第' + k + '行 ' + allocation);
    }
  }
  const data = ranges + '。供应商及数量 ' + detail.join('，');
  const text = data.length > 2200 ? data.slice(0, 2200) + '…摘要不完整，请勿推算完整范围，使用增量操作。' : data;
  return { label, text: label + '。' + text };
}

export function receiptContext(r: Receipt) {
  const names = (r.plans || [r.plan]).map(field);
  const label = (names.length === 1 ? names[0] : names.length + ' 份计划') +
    (r.kind === 'generate' ? ' · 已完成本批生成 · 新增 ' + (r.ids.length - r.links) + ' 条，关联 ' + r.links + ' 条'
      : ' · 已导入计划');
  return { label, text: label + '。计划 ' + names.join('、') };
}
