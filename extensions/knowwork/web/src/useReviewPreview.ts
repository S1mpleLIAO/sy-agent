import { useEffect, useState } from 'react';
import { ReviewExpired } from './procurementBridge';
import type { Preview } from './procurementTypes';

// A response belongs to exactly one immutable draft and retry. A change hides the
// old ticket synchronously, including while a slow request is still in flight.
export function useReviewPreview<T>(input: T, enabled: boolean, prepare: (draft: T) => Promise<Preview>) {
  const [round, bump] = useState(0);
  const [answer, set] = useState<{ input: T; round: number; value?: Preview; expired?: boolean; error?: string }>();
  useEffect(() => {
    if (!enabled) return;
    let active = true;
    const timer = window.setTimeout(() => {
      void prepare(input)
        .then((value) => {
          if (!value.ticket && !value.exists && !value.rows?.length)
            throw Error('未取得有效预览，请重新核对');
          if (active) set({ input, round, value });
        })
        .catch((e) => {
          if (active) set({ input, round, expired: e instanceof ReviewExpired, error: e instanceof Error ? e.message : '校验失败' });
        });
    }, 300);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [input, round, enabled]);
  const current = enabled && answer?.input === input && answer.round === round ? answer : undefined;
  return {
    value: current?.value,
    error: current?.error,
    expired: current?.expired,
    loading: enabled && !current,
    retry: () => bump((i) => i + 1),
  };
}
