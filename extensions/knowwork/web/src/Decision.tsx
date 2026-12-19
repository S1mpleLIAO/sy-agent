import { useRef, useState } from 'react';
import { Button } from '@openai/apps-sdk-ui/components/Button';

interface Props {
  approval: {id: string; toolName: string; reason: string; status: 'pending'};
  rememberable: false;
  onDecide: (allow: boolean) => Promise<void>;
  allowLabel: string;
  denyLabel: string;
}

export function ApprovalCard({approval, onDecide, allowLabel, denyLabel}: Props) {
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  async function decide(allow: boolean) {
    if (lock.current) return;
    lock.current = true;
    setPending(true);
    try { await onDecide(allow); }
    finally { lock.current = false; setPending(false); }
  }
  return <section className="kw-approval" aria-label={approval.toolName}>
    <div className="kw-approval-title">{approval.reason}</div>
    <div className="kw-approval-foot">
      <Button type="button" color="secondary" variant="outline" disabled={pending} onClick={()=>void decide(false)}>{denyLabel}</Button>
      <Button type="button" color="primary" disabled={pending} onClick={()=>void decide(true)}>{allowLabel}</Button>
    </div>
  </section>;
}
