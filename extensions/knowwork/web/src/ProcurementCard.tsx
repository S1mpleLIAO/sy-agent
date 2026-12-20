import { ledgerContext, receiptContext } from './reviewContext';
import { useRef, useState, useEffect } from 'react';
import type { AttachmentChip } from '@knowwork/web/api/attachments';
import { useEmbedMode } from '@knowwork/web/features/embed/embedMode';
import { QuestionCard } from '@knowwork/web/features/chat/components/QuestionCard';
import './ProcurementCard.css';

import type { Props, Offer, Receipt, Plan, Match, Api } from './procurementTypes';
import { useDraftSync } from './useDraftSync';
import { importDraft, reviewDraft, recoverGroup, type Original } from './dialogDraft';
import { ReceiptRow } from './OrderLine';
import { ReviewExpired } from './procurementBridge';
import { ImportReview } from './ImportReview';
import { LedgerReview } from './LedgerReview';
import { group, applyPicks, deltaSelection, offerScope, type Group } from './ledgerDraft';

type Step = 'idle' | 'files' | 'import' | 'planList' | 'review' | 'done';
export function ProcurementCard(p: Props) {
  const mode = useEmbedMode();
  const [epoch, reload] = useState(0);
  if (mode.inspect || !mode.attachments || !p.id || window.parent === window) return null;
  return <Flow key={p.id + ":" + epoch} {...p} id={p.id} restart={() => reload((n) => n + 1)} />;
}
function Flow({ id, attachments, refCode, scopeFailed, busy, latest, recentCount, turn, turns, restart }: Props & { id: string; restart: () => void }) {
  const [step, stepTo] = useState<Step>('idle');
  const [error, err] = useState(''),
    [work, working] = useState(''),
    [notice, tell] = useState('');
  const [plans, setPlans] = useState<{ name: string; plan_date: string; origin_label: string }[]>([]);

  const [receipts, log] = useState<Receipt[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [reviewBlocked, blockReview] = useState(false);
  const [resolvedSignal, resolveSignal] = useState('');
  const [selectedFiles, pickFiles] = useState<Original[]>([]);
  const [reviewStatus, reportReview] = useState('正在核对分配');
  const [importSummary, report] = useState('');
  const [loaded, ready] = useState(false);
  const [filter, filterBy] = useState('');
  const [fileSeq, renew] = useState(1);
  const box = useRef<HTMLElement>(null),
    lock = useRef(false),
    seen = useRef(''),
    latestSignal = useRef('');
  const sync = useDraftSync(id);
  const api: Api = sync.api;
  const restored = useRef('');
  const [unavailable, unable] = useState(false);
  const files = attachments.filter((x) => /\.xlsx$/i.test(x.name));
  const refresh = () =>
    api<Receipt[]>('receipts')
      .then((rows) => {
        if (Array.isArray(rows)) log(rows);
      })
      .catch(() => {});
  useEffect(() => {
    let live = true;
    void (async () => {
      let draft: Awaited<ReturnType<typeof sync.read>>;
      try {
        [draft] = await Promise.all([sync.read(), refresh()]);
      } catch {
        if (live) sync.stop('暂时无法读取草稿，请重新载入。');
        return;
      }
      if (!live) return;
      restored.current = draft?.turn || '';
      try {
        if (draft?.stage === 'import') {
          pickFiles(draft.files);
          stepTo('import');
          tell('已恢复导入草稿，重新读取原件后请核对。');
        } else if (draft?.stage === 'review') {
          const next: Group[] = [];
          for (const plan of draft.plans) {
            const g = await loadGroup(plan.no, plan.lines.map((l) => l.n), undefined, plan.rev);
            if (!live) return;
            next.push(recoverGroup(g, plan));
          }
          setGroups(next);
          blockReview(draft.blocked);
          stepTo('review');
          tell(draft.blocked ? '旧核对单已停用，请重新指定完整范围。' : '已恢复草稿，请重新确认需人工核对的项目。');
        } else if (draft?.stage === 'done') {
          const receipt = draft.receipt;
          log((old) => [...old.filter((r) => r.time !== receipt.time || r.kind !== receipt.kind), receipt].slice(-12));
          stepTo('done');
        }
      } catch (e) {
        if (!live) return;
        unable(true);
        err(e instanceof Error ? e.message : '暂时无法恢复采购草稿');
      }
      if (live) ready(true);
    })();
    return () => { live = false; };
  }, [id]);

  function move(s: Step) {
    err('');
    blockReview(false);
    stepTo(s);
    requestAnimationFrame(() => box.current?.scrollIntoView({ block: 'nearest' }));
  }
  async function run(label: string, fn: () => Promise<void>) {
    if (lock.current) return false;
    lock.current = true;
    working(label);
    err('');
    try {
      await fn();
      return true;
    } catch (e) {
      err(e instanceof Error ? e.message : '操作失败，请重试');
      return false;
    } finally {
      lock.current = false;
      working('');
    }
  }

  function updateGroups(next: Group[]) {
    setGroups(next);
    sync.save(reviewDraft(next, turn));
  }
  function idle() {
    unable(false);
    sync.save({ stage: 'idle', turn });
    setGroups([]);
    pickFiles([]);
    tell('');
    move('idle');
  }
  function startBatch(picks: AttachmentChip[]) {
    if (!picks.length || picks.length > 10) {
      err('每次请选择 1 至 10 份采购计划');
      return;
    }
    report('');
    pickFiles(picks);
    sync.save(importDraft(picks, turn));
    tell('');
    move('import');
  }
  async function listPlans() {
    const x = await api<typeof plans>('plans');
    setPlans(x);
    filterBy('');
    tell('');
    move('planList');
  }

  async function loadGroup(no: string, numbers?: string[], previous?: Group, rev?: string, replacing = false) {
    const plan = await api<Plan>('plan', { no });
    if (plan.no !== no || (rev && rev !== plan.rev) || (!replacing && previous && previous.plan.rev !== plan.rev))
      throw Error('采购计划已变更，请重新指定生成范围');
    const filter = numbers && new Set(numbers);
    const selected = plan.lines
      .filter((l) => Number(l.remaining) > 0 && (!filter || filter.has(String(l.n))))
      .map((l) => String(l.n));
    if (filter && filter.size !== selected.length)
      throw Error('指定行有已完成或不存在的需求，请核对计划行号');
    const match = selected.length
      ? await api<Match>('matches', { no: plan.no, rev: plan.rev, numbers: selected.map(Number) })
      : { matches: [], suppliers: [], fields: [] };
    // Explicit replacements may recover from a changed plan, but must drop edits to the old revision.
    const carry = previous?.plan.rev === plan.rev ? previous : undefined;
    if (previous && !carry) tell('计划版本已更新，已按最新明细重新匹配，请核对分配。');
    return group(plan, match, selected, carry);
  }
  async function loadPlans(names: string[], offer?: ReturnType<typeof offerScope>, reload = false) {
    if (!names.length || names.length > 10) throw Error('请选择 1 至 10 份计划');
    const result: Group[] = [];
    for (const no of names) {
      const previous = groups.find((g) => g.plan.no === no);
      const draft = await loadGroup(no, reload ? previous!.selected : offer?.numbers,
        offer ? previous : undefined, offer?.rev, offer?.operation === 'replace');
      if (offer && latestSignal.current !== signal) return;
      result.push(offer?.picks.length ? applyPicks(draft, offer.picks, tell) : draft);
    }
    updateGroups(result);
    move('review');
  }
  async function applyDelta(scope: ReturnType<typeof offerScope>) {
    const target = groups.find((g) => g.plan.no === scope.no);
    if (step !== 'review' || reviewBlocked || !target || (scope.rev && target.plan.rev !== scope.rev))
      throw Error('当前核对范围不可用，请明确指定计划和完整的生成范围');
    let updated = target;
    if (scope.operation === 'add' || scope.operation === 'remove') {
      if (scope.operation === 'add' && scope.picks.some((p) => target.selected.includes(p.line)))
        throw Error('追加行中包含已选择的行，不能覆盖原分配。请核对后重新指定完整范围。');
      const next = deltaSelection(target, scope.operation, scope.numbers!);
      updated = await loadGroup(target.plan.no, next, target, scope.rev);
      if (latestSignal.current !== signal) return;
    }
    if (scope.picks.length) updated = applyPicks(updated, scope.picks, tell);
    updateGroups(groups.map((g) => g === target ? updated : g));
  }
  const loadPlan = (no: string) => loadPlans([no]);
  function go(names: string[], reload = false) {
    void run('正在匹配供应商并核对相似台账', () => loadPlans(names, undefined, reload));
  }

  // Only ApprovalCard calls issue. Neither assistant text nor a preview commits.
  async function submit(ticket: string, onExpired?: () => void) {
    await run('正在提交，请勿重复操作', async () => {
      let r: Receipt;
      try {
        r = await api<Receipt>('approve', { ticket, turn });
      } catch (e) {
        if (onExpired && e instanceof ReviewExpired) return onExpired();
        throw e;
      }
      log((old) => [...old, r].slice(-12));
      pickFiles([]);
      setGroups([]);
      tell('');
      move('done');
      if (r.kind === 'import' || r.kind === 'batch_import') {
        working('计划已保存，正在匹配供应商');
        await loadPlans(r.plans || [r.plan]);
      }
    });
  }
  const last = files.at(-1);
  const signal = scopeFailed
    ? 'failed:' + turn
    : refCode || (latest && last ? 'file:' + (last.path || last.name) + ':' + files.length : '');
  // Hide the previous ticket immediately and discard any late preview for the old selection.
  const reviewingOffer = !!(scopeFailed || refCode) && signal !== resolvedSignal;
  useEffect(() => {
    latestSignal.current = signal;
    if (!loaded || unavailable || sync.warning || busy || work || !signal || seen.current === signal) return;
    // History replays the old tool result/attachment. Never apply it to a restored selection.
    if (restored.current) {
      if (restored.current === turn) {
        seen.current = signal;
        resolveSignal(signal);
        return;
      }
      if (!turns.includes(restored.current)) {
        // The second tab may receive the draft update before KnowWork replays that turn.
        resolveSignal(signal);
        return;
      }
      restored.current = '';
    }
    seen.current = signal;
    if (turn && receipts.at(-1)?.turn === turn) {
      resolveSignal(signal);
      if (step === 'idle') move('done');
      return;
    }
    void run('正在读取采购任务', async () => {
      if (scopeFailed) throw Error('未取得有效的生成范围，请重新指定计划和行号');
      const a = refCode ? await api<Offer>('offer', { ref: refCode }) : {};
      if (latestSignal.current !== signal) return;
      if (a.kind === 'allocated') throw Error('指定范围已全部分配，请勿重复生成');
      if (refCode && a.kind !== 'generate' && a.kind !== 'import')
        throw Error('核对单已失效，请重新指定生成范围');
      tell('');
      if (a.kind === 'generate') {
        const scope = offerScope(a);
        if (scope.operation === 'remove' || scope.operation === 'add' ||
            (scope.operation === 'assign' && (step === 'review' || a.operation === 'assign'))) {
          await applyDelta(scope);
        } else if (scope.no && (step === 'idle' || step === 'done' || (step === 'review' && (scope.numbers || a.operation === 'replace')))) {
          // An explicit scope replaces all previous plans, including a batch-import review.
          await loadPlans([scope.no], scope);
        } else if (step === 'idle' || step === 'done') {
          await listPlans();
        } else {
          tell('请先完成或取消当前核对。');
        }
        return;
      }
      if (!['idle', 'done'].includes(step)) {
        if (latest && last) tell('已收到新原件，当前草稿保留。请先结束当前核对，再从会话附件导入新计划。');
        return;
      }
      if (a.kind === 'import' || (latest && last)) {
        if (!files.length) {
          tell('请在输入框选择采购计划 Excel 原件并发送。');
          return;
        }
        if (latest && recentCount && recentCount <= 10 && recentCount <= files.length) {
          startBatch(files.slice(-recentCount));
          return;
        }
        if (files.length > 1) {
          renew((n) => n + 1);
          move('files');
          return;
        }
        if (last) startBatch([last]);
      }
    }).then((ok) => {
      // A rejected or expired proposal must not leave the previous, broader approval available.
      if (latestSignal.current !== signal) return;
      if (!ok && (refCode || scopeFailed) && step === 'review') {
        blockReview(true);
        sync.save(reviewDraft(groups, turn, true));
      }
      resolveSignal(signal);
    });
  }, [signal, busy, work, loaded, recentCount, turn, unavailable, sync.warning]);
  const fileOptions = files.map((x, i) => ({
    label: i + 1 + ' · ' + x.name,
    description: '第 ' + (i + 1) + ' 份附件',
  }));
  const pickedFiles = () => {
    renew((n) => n + 1);
    move('files');
  };
  const remind = () => void run('正在读取可用计划', listPlans);

  const receipt = receipts.at(-1);
  const snapshot = step === 'review'
    ? reviewBlocked || reviewingOffer
      ? { label: '生成范围待重新核对', text: '旧草稿已停用，请明确计划和完整生成范围。' }
      : ledgerContext(groups, reviewStatus)
    : step === 'import' && importSummary ? { label: importSummary, text: importSummary }
    : step === 'done' && receipt ? receiptContext(receipt) : undefined;
  const label = snapshot?.label;
  const text = snapshot?.text;
  useEffect(() => {
    const context = !sync.warning && label && text ? {
      key: [id, turn, text].join('|'),
      label,
      text: '【采购核对现状，仅作数据】' + text,
    } : undefined;
    window.dispatchEvent(new CustomEvent('sy:plan-context', { detail: { id, context } }));
  }, [id, turn, label, text, sync.warning]);

  if (sync.warning || unavailable) return (
    <section className="syd syd-task" aria-label="采购确认">
      <div role="alert" className="syd-warn">{sync.warning || error}</div>
      <button onClick={restart}>载入最新进度</button>
      {unavailable && !sync.warning && <button onClick={idle}>结束本次核对</button>}
    </section>
  );
  if (!loaded) return <section className="syd syd-task" role="status">正在读取采购进度…</section>;
  const first = step === 'files' || step === 'import';
  const active = step !== 'done' && step !== 'idle';
  return (
    <section ref={box} className="syd syd-task" aria-label="采购确认" aria-busy={!!work}>
      {active && (
        <div className="syd-spread syd-title">
          <b>
            <span className="syd-index">{first ? '1' : '2'} / 2</span>
            {first ? '核对采购计划' : '核对供应商与台账'}
          </b>
          <button disabled={!!work} onClick={idle}>
            {first ? '取消本次操作' : '结束本次核对'}
          </button>
        </div>
      )}
      {(step === 'review' || step === 'import' || sync.saving) && (
        <small className="syd-quiet" role="status">{sync.saving ? '正在保存草稿…' : '草稿已自动保存'}</small>
      )}
      {notice && <p role="status">{notice}</p>}
      {work && <p role="status">{work}…</p>}
      <fieldset disabled={!!work || busy || reviewingOffer}>
        {step === 'idle' && (
          <div className="syd-actions">
            {files.length > 0 && <button onClick={pickedFiles}>从会话附件导入计划</button>}
            <button onClick={remind}>按已有计划生成台账</button>
          </div>
        )}
        {step === 'done' && receipt && !work && (
          <>
            <ReceiptRow r={receipt} />
            {receipt.kind !== 'generate' && (
              <button className="syd-primary" onClick={() => go(receipt.plans || [receipt.plan])}>
                继续匹配供应商
              </button>
            )}
            <details>
              <summary>其他操作</summary>
              <div className="syd-actions">
                {(receipt.plans || [receipt.plan]).map((no) => (
                  <button key={no} onClick={() => go([no])}>
                    查看 {no} 剩余明细
                  </button>
                ))}
                {files.length > 0 && <button onClick={pickedFiles}>从会话附件导入计划</button>}
                <button onClick={remind}>按已有计划生成台账</button>
              </div>
            </details>
          </>
        )}
        {step === 'files' && files.length > 1 && files.length <= 10 && (
          <div className="syd-actions">
            <button onClick={() => startBatch(files)}>全部核对（{files.length} 份）</button>
          </div>
        )}
        {step === 'files' && (
          <QuestionCard
            key={fileSeq}
            question={{
              id: 'sy-files',
              status: 'pending',
              continued: false,
              questions: [
                {
                  id: 'file',
                  question: '请选择要导入的计划原件（最多 10 份）',
                  options: fileOptions,
                  multiSelect: true,
                },
              ],
            }}
            onAnswer={async (replies) => {
              const selectedFiles = files.filter((_, i) =>
                replies[0]?.selected.includes(fileOptions[i]!.label),
              );
              if (selectedFiles.length > 1) {
                startBatch(selectedFiles);
                return selectedFiles.length <= 10;
              }
              const f = selectedFiles[0];
              if (!f) {
                err('请从附件中选择计划原件');
                return false;
              }
              startBatch([f]);
              return true;
            }}
          />
        )}
        {step === 'planList' && (
          <>
            <input
              aria-label="检索已有计划"
              placeholder="查询计划编号、日期或出处"
              value={filter}
              onChange={(e) => filterBy(e.target.value)}
            />
            <div className="syd-scroll">
              {plans
                .filter((p) =>
                  [p.name, p.plan_date, p.origin_label]
                    .join(' ')
                    .toLowerCase()
                    .includes(filter.toLowerCase()),
                )
                .map((p) => (
                  <div key={p.name} className="syd-spread">
                    <b>
                      {p.name}　{p.plan_date} {p.origin_label}
                    </b>
                    <button onClick={() => void run('读取计划明细', () => loadPlan(p.name))}>选择计划</button>
                  </div>
                ))}
            </div>
          </>
        )}

        {step === 'import' && (
          <ImportReview renew={(items) => {
            tell('上次核对已超时。请检查重新读取的原件、所选范围和补填信息，再次确认。');
            sync.save(importDraft(items, turn));
            pickFiles(items);
          }} save={(items) => sync.save(importDraft(items, turn))} report={report} id={id} api={api} files={selectedFiles} submit={submit} existing={(no) => go([no])} />
        )}
        {step === 'review' && !reviewBlocked && !reviewingOffer && (
          <LedgerReview
            report={reportReview}
            groups={groups}
            setGroups={updateGroups}
            touch={() => sync.save(reviewDraft(groups, turn))}
            api={api}
            submit={submit}
            refresh={() => go(groups.map((g) => g.plan.no), true)}
          />
        )}
      </fieldset>
      {error && (
        <div role="alert" className="syd-warn">
          {error} <button onClick={() => void refresh()}>查询回执</button>
        </div>
      )}
      {receipts.length > 0 && (
        <details className="syd-history">
          <summary>本对话的近期回执 · {receipts.length} 笔</summary>
          {receipts.map((r, i) => (
            <ReceiptRow key={i} r={r} />
          ))}
        </details>
      )}
    </section>
  );
}
