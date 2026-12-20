import { useContext } from 'react';
import type { AttachmentChip } from '@knowwork/web/api/attachments';
import { selectTimeline, selectRunState } from '@knowwork/web/features/chat/events/selectors';
import type { ChatState, StepView } from '@knowwork/web/features/chat/events/types';
import { Originals, ExportReply } from './SenyuanFiles';
import { ProcurementCard } from './ProcurementCard';

import { ActiveId } from './scope';
function OriginalsForThread({ items }: {items?: readonly AttachmentChip[]}) {
  const id = useContext(ActiveId);
  return <Originals id={id} items={items}/>;
}
function buildsLedger(step: StepView) {
  if (step.kind !== 'tool' || step.name !== 'mcp__syfrappe__call_method') return false;
  try {
    return JSON.parse(step.arguments)?.method === 'senyuan.native.build_ledger';
  } catch {
    return false;
  }
}
function Task({state}: {state:ChatState}) {
  const id = useContext(ActiveId);
  const turn = state.runOrder.at(-1);
  const last = turn ? state.runs[turn] : undefined;
  const files = selectTimeline(state).flatMap(entry=>entry.type==='user' && entry.message.status==='sent'
      ? entry.message.attachments ?? [] : []);
  const recent = last?.asked.flatMap(m=>m.attachments || []).filter(f=>/\.xlsx$/i.test(f.name)) ?? [];
  // A failed or empty scope change supersedes earlier cards, including earlier calls in this turn.
  // Older conversations without tool metadata still use the textual card hint.
  const build = last?.steps.findLast(buildsLedger);
  const hint = build
    ? (build.status === 'done' ? build.resultPreview || '' : '')
    : [...(last?.steps || [])].reverse().map((s) => s.resultPreview).concat(last?.answer).join(' ');
  // A tool call about an earlier plan must never skip review of this turn's new original.
  const refCode = recent.length ? '' : hint.match(/\bSYD-([a-f0-9]{16})\b/i)?.[1]?.toLowerCase() || '';
  return <ProcurementCard id={id} attachments={files} refCode={refCode} turn={turn} turns={state.runOrder}
    scopeFailed={!recent.length && !!build && !refCode}
    latest={recent.length>0} recentCount={recent.length} busy={selectRunState(state)!=='idle'}/>;
}
export const extras = {
  AttachmentActions: OriginalsForThread, AnswerActions: ExportReply, Tail: Task,
  formatAnswer: (text:string)=>text.replace(/\bSYD-[a-f0-9]{16}\b/gi,'').trim(),
};
