import type { Candidate, Draft, Field, Line, Match, Pick, Plan } from './procurementTypes';
import { bytes } from './procurementBridge';
function fresh(l: Line, fields: Field[]): Draft {
  return {
    rows: [{ vendor: '', qty: l.remaining }],
    link: '',
    reason: '',
    checked: false,
    review: false,
    close: false,
    over: false,
    extension: Object.fromEntries(
      fields
        .filter((f) => f.type !== 'Attach' && (f.default || f.type === 'Check'))
        .map((f) => [f.key, f.default || '0']),
    ),
    files: {},
  };
}

export type Group = {
  plan: Plan;
  choices: Match;
  drafts: Record<string, Draft>;
  selected: string[];
  checked: boolean;
  changed: string[];
};
export function rows(g: Group) {
  const picked = new Set(g.selected);
  return g.choices.matches.filter((c) => picked.has(String(c.n)));
}
export function applyPicks(g: Group, picks: Pick[], tell: (text: string) => void): Group {
  const target = g.drafts,
    m = g.choices,
    byNum = new Map(g.plan.lines.map((l) => [String(l.n), l])),
    picked = new Set(g.selected);
  const result = { ...target };
  const ignored: string[] = [];
  for (const p of picks) {
    const d = result[p.line],
      l = byNum.get(p.line);
    if (!d || !l || !picked.has(p.line)) {
      ignored.push(p.line);
      continue;
    }
    const link =
      p.link &&
      m.matches.find((c) => String(c.n) === p.line)?.possible.some((x) => x.id === p.link && !x.blocked)
        ? p.link
        : '';
    if (!link && (!p.rows.length || p.link)) {
      ignored.push(p.line);
      continue;
    }
    result[p.line] = {
      ...d,
      bulk: false,
      link,
      checked: false,
      review: false,
      over: false,
      close: false,
      reason: '',
      rows: link
        ? d.rows
        : p.rows.map((r) => ({ ...r, qty: r.qty || (p.rows.length === 1 ? l.remaining : '') })),
    };
  }
  tell(
    '助手已将建议填入草稿，请核对后再确认。' +
      (ignored.length ? '未套用第 ' + ignored.join('、') + ' 行，请手动选择。' : ''),
  );
  return { ...g, drafts: result, changed: [...g.changed, ...picks.map((p) => p.line)] };
}

export function group(plan: Plan, choices: Match, selected: string[]): Group {
  const drafts: Record<string, Draft> = {};
  const byNum = new Map(plan.lines.map((l) => [String(l.n), l]));
  for (const c of choices.matches) {
    const k = String(c.n);
    if (!selected.includes(k) || !byNum.has(k) || drafts[k]) throw Error('供应商推荐行不匹配，请刷新重试');
    const draft = fresh(byNum.get(k)!, choices.fields);
    if (c.bulkVendor?.trim() && !c.review && !c.flags.length && !c.possible.length) {
      draft.bulk = true;
      draft.rows[0]!.vendor = c.bulkVendor;
    }
    drafts[k] = draft;
  }
  if (choices.matches.length !== selected.length) throw Error('供应商推荐不完整，请重试');
  return { plan, choices, selected, drafts, changed: [], checked: false };
}

export function pending(g: Group, c: Candidate) {
  const k = String(c.n),
    d = g.drafts[k]!;
  if (((c.review || c.flags.length) && !d.review) || (c.possible.length && !d.checked)) return true;
  if (d.link) return !d.checked || !c.possible.some((p) => p.id === d.link && !p.blocked);
  if (!d.rows.length || d.rows.some((r) => !r.vendor.trim() || !(Number(r.qty) > 0))) return true;
  const amount = g.plan.lines.find((l) => String(l.n) === k)!.remaining;
  const delta = Math.round((d.rows.reduce((n, r) => n + Number(r.qty), 0) - Number(amount)) * 1e6);
  if ((delta && !d.reason.trim()) || (delta > 0 && !d.over)) return true;
  return g.choices.fields.some(
    (f) =>
      f.required &&
      f.type !== 'Check' &&
      !(f.type === 'Attach' ? d.files[f.key] : d.extension[f.key]?.trim()),
  );
}

export function newNames(g: Group) {
  const choices = g.choices,
    drafts = g.drafts,
    relevant = rows(g);
  const news = [
    ...new Set(
      relevant.flatMap((c) => {
        const d = drafts[String(c.n)]!;
        return d.link
          ? []
          : d.rows.map((r) => r.vendor.trim()).filter((v) => v && !choices?.suppliers.includes(v));
      }),
    ),
  ];
  return news;
}

export async function serialize(g: Group, newVendors: boolean) {
  const { plan, drafts } = g,
    relevant = rows(g),
    byNum = new Map(plan.lines.map((l) => [String(l.n), l]));
  const vendors: Record<string, string> = {},
    links: Record<string, unknown> = {},
    reviews: Record<string, string> = {},
    acknowledged: Record<string, string[]> = {},
    parts: Record<string, unknown> = {};
  for (const c of relevant) {
    const k = String(c.n),
      d = drafts[k]!,
      l = byNum.get(k)!;
    if (d.review) reviews[k] = c.review;
    if (d.link) {
      const x = c.possible.find((x) => x.id === d.link && !x.blocked);
      if (!x || !d.checked) throw Error('请重新确认关联台账');
      links[k] = { id: x.id, rev: x.rev, confirmed: true };
      parts[k] = { rev: l.allocRev };
      continue;
    }
    if (d.checked) acknowledged[k] = c.possible.map((x) => x.id).sort();
    const rows = d.rows.map((r) => ({ qty: r.qty, vendor: r.vendor.trim() }));
    vendors[k] = rows[0]!.vendor;
    const extensionFiles: Record<string, unknown> = {};
    for (const [key, f] of Object.entries(d.files))
      extensionFiles[key] = { name: f.name, data: await bytes(f) };
    parts[k] = {
      rows,
      bulk: d.bulk === true,
      rev: l.allocRev,
      reason: d.reason.trim(),
      over: d.over,
      close: d.close,
      extension: d.extension,
      extensionFiles,
    };
  }
  const batch = {
    no: plan.no,
    rev: plan.rev,
    numbers: relevant.map((c) => byNum.get(String(c.n))!.n),
    vendors,
    links,
    parts,
    acknowledged,
    reviews,
    confirmed: true,
    add_supplier: newVendors,
  };

  return batch;
}
