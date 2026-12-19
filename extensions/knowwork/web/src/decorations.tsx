import { useContext } from 'react';
import type { AttachmentChip } from '@knowwork/web/api/attachments';
import { selectTimeline, selectRunState } from '@knowwork/web/features/chat/events/selectors';
import type { ChatState } from '@knowwork/web/features/chat/events/types';
import { Originals, ExportReply } from './SenyuanFiles';
import { ProcurementCard } from './ProcurementCard';

import { ActiveId } from './scope';
function OriginalsForThread({ items }: {items?: readonly AttachmentChip[]}) {
  const id = useContext(ActiveId);
  return <Originals id={id} items={items}/>;
}
function Task({state}: {state:ChatState}) {
  const id = useContext(ActiveId);
  const turn = state.runOrder.at(-1);
  const last = turn ? state.runs[turn] : undefined;
  const files = selectTimeline(state).flatMap(entry=>entry.type==='user' && entry.message.status==='sent'
      ? entry.message.attachments ?? [] : []);
  const recent = last?.asked.flatMap(m=>m.attachments || []).filter(f=>/\.xlsx$/i.test(f.name)) ?? [];
  // Older published Skills still return a textual card reference. Treat it only as a hint.
  // No task can be approved here. The business API revalidates owner and one-use ticket.
  const hint = last?.steps.map(s=>s.resultPreview||'').reverse().join(' ') || '';
  const refCode = (hint+' '+(last?.answer||'')).match(/\bSYD-([a-f0-9]{16})\b/i)?.[1]?.toLowerCase() || '';
  return <ProcurementCard id={id} attachments={files} refCode={refCode} turn={turn}
    latest={recent.length>0} recentCount={recent.length} busy={selectRunState(state)!=='idle'}/>;
}
export const extras = {
  AttachmentActions: OriginalsForThread, AnswerActions: ExportReply, Tail: Task,
  formatAnswer: (text:string)=>text.replace(/\bSYD-[a-f0-9]{16}\b/gi,'').trim(),
};
