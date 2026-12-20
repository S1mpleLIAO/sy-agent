import type { AttachmentChip } from '@knowwork/web/api/attachments';
import type { Meta, Part, Receipt } from './procurementTypes';
import type { Group } from './ledgerDraft';

export type Original = AttachmentChip & { sheet?: string; meta?: Meta; skip?: boolean };
type SavedLine = {
  n: string;
  rev: string;
  selected: boolean;
  changed: boolean;
  rows: Part[];
  link: string;
  reason: string;
  extension: Record<string, string>;
  hasFiles: boolean;
};
type SavedGroup = { no: string; rev: string; lines: SavedLine[] };
export type Snapshot = { turn?: string } & (
  | { stage: 'idle' }
  | { stage: 'import'; files: Original[] }
  | { stage: 'review'; plans: SavedGroup[]; blocked: boolean }
  | { stage: 'done'; receipt: Receipt }
);

export function importDraft(files: Original[], turn?: string): Snapshot {
  return {
    stage: 'import', turn,
    files: files.map(({ name, size, path, sheet, meta, skip }) => ({ name, size, path, sheet, meta, skip })),
  };
}

export function reviewDraft(groups: Group[], turn?: string, blocked = false): Snapshot {
  const plans = groups.map(({ plan, selected, changed, drafts }) => ({
    no: plan.no,
    rev: plan.rev,
    lines: plan.lines.flatMap((line) => {
      const n = String(line.n);
      const d = drafts[n];
      if (!d) return [];
      return [{
        n, rev: line.allocRev, selected: selected.includes(n), changed: changed.includes(n),
        rows: d.rows, link: d.link, reason: d.reason, extension: d.extension,
        hasFiles: Object.keys(d.files).length > 0 || !!d.reattach,
      }];
    }),
  }));
  return { stage: 'review', turn, plans, blocked };
}

// The server has just re-read the plan, permissions, remaining amounts and matches.
// A saved choice can be carried over, but no checkbox, ticket or file object can.
export function recoverGroup(current: Group, saved: SavedGroup) {
  const lines = new Map(current.plan.lines.map((line) => [String(line.n), line]));
  const selected: string[] = [], changed: string[] = [];
  for (const s of saved.lines) {
    const fresh = current.drafts[s.n];
    if (!fresh || lines.get(s.n)?.allocRev !== s.rev)
      throw Error('计划可分配数量已变化，请结束本次核对后重新选择。');
    if (s.selected) selected.push(s.n);
    const manual = s.changed || !fresh.bulk || fresh.rows[0]?.vendor !== s.rows[0]?.vendor;
    if (manual) changed.push(s.n);
    current.drafts[s.n] = {
      ...fresh, bulk: !manual && fresh.bulk, rows: s.rows, reason: s.reason, link: s.link,
      extension: { ...fresh.extension, ...s.extension }, reattach: s.hasFiles,
    };
  }
  return { ...current, selected, changed };
}
