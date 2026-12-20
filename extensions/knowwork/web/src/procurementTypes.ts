import type { AttachmentChip } from '@knowwork/web/api/attachments';
export type Props = {
  id?: string;
  attachments: readonly AttachmentChip[];
  refCode: string;
  scopeFailed: boolean;
  busy: boolean;
  latest: boolean;
  recentCount?: number;
  turns: readonly string[];
  turn?: string;
};
export type Line = {
  n: string | number;
  name: string;
  spec: string;
  qty: string;
  unit: string;
  due: string;
  code: string;
  note: string;
  drawing?: string;
  flags?: string[];
  remaining: string;
  progress: string;
  allocRev: string;
};
export type Workbook = {
  issue?: string;
  key?: string;
  sheet: string;
  sheets: string[];
  no: string;
  date: string;
  fileday: string;
  fileno: string;
  src: string;
  lines: Line[];
  warning: boolean;
  pending: { row: number; reason: string; values: string[] }[];
};
export type Plan = { no: string; date: string; src: string; rev: string; lines: Line[]; warning?: string };
export type Candidate = {
  bulkVendor?: string;
  n: string | number;
  options: { vendor: string; count: number; last: string; kind: string; id: string }[];
  possible: {
    id: string;
    vendor: string;
    rev: string;
    blocked: string;
    qty: string;
    spec: string;
    code: string;
    day: string;
    arrival: string;
    contract: string;
  }[];
  flags: { id: string; reason: string; spec: string; code: string }[];
  review: string;
};
export type Field = {
  key: string;
  type: string;
  label: string;
  options: string[];
  required: boolean;
  default: string;
};
export type Match = { matches: Candidate[]; suppliers: string[]; fields: Field[] };
export type Part = { vendor: string; qty: string };
export type Draft = {
  bulk?: boolean;
  reattach?: boolean;
  rows: Part[];
  link: string;
  review: boolean;
  checked: boolean;
  reason: string;
  over: boolean;
  close: boolean;
  extension: Record<string, string>;
  files: Record<string, File>;
};
export type Pick = { line: string; rows: Part[]; link: string };
export type Operation = 'replace' | 'add' | 'remove' | 'assign';
export type Offer = {
  operation?: Operation;
  kind?: string;
  no?: string;
  rev?: string;
  numbers?: Array<string | number>;
  picks?: Pick[];
  adjustOnly?: boolean;
};
export type Preview = {
  rows?: Array<{ reason?: string; changes?: string[]; no: string }>;
  lineCount?: number;
  ticket?: string;
  summary?: string[][];
  warnings?: string[];
  exists?: string;
  changes?: string[];
  count?: number;
};
export type Receipt = {
  plans?: string[];
  kind: string;
  plan: string;
  ids: string[];
  links: number;
  time: string;
  turn?: string;
};
export type Meta = { no: string; date: string; src: string };

export type Api = <T>(action: string, data?: unknown) => Promise<T>;
export type Submit = (ticket: string, onExpired?: () => void) => Promise<void>;
