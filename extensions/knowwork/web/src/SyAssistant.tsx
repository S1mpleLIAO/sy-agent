import { uploadMB } from './origin';
import { MessageExtras } from '@knowwork/web/features/chat/components/MessageList';
import { extras } from './decorations';
import { ActiveId } from './scope';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ComposeEditSquare, Sidebar, Search, X } from '@openai/apps-sdk-ui/components/Icon';
import { EmbeddedChat, type ChatContext } from '@knowwork/web/features/chat/EmbeddedChat';
import type { EmbedConfig } from '@knowwork/web/api/embed';
import { EmbedModeContext, VISITOR } from '@knowwork/web/features/embed/embedMode';
import { EMBED_CLOSE } from '@knowwork/web/features/embed/protocol';
import { Senyuan } from './Senyuan';
import { groupOf, listThreads, type Thread } from './history';
import './History.css';

type Props = { config: EmbedConfig; latest?: string; tabKey: string };

function HistoryList({
  proc,
  revision,
  active,
  choose,
  locked,
  close,
}: {
  proc: boolean;
  revision: number;
  active?: string;
  choose: (id?: string) => void;
  locked: boolean;
  close: () => void;
}) {
  const [query, setQuery] = useState('');
  const [rows, setRows] = useState<readonly Thread[]>([]);
  const [before, setBefore] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  const [failed, setFailed] = useState(false);
  const seq = useRef(0);
  const refresh = useCallback(
    async (cursor?: string | null) => {
      const request = ++seq.current;
      setBusy(true);
      setFailed(false);
      try {
        const more = await listThreads(proc, query.trim(), cursor);
        if (request !== seq.current) return;
        setRows((prev) =>
          cursor ? [...prev, ...more.items.filter((row) => !prev.some((x) => x.id === row.id))] : more.items,
        );
        setBefore(more.next);
      } catch {
        if (request === seq.current) setFailed(true);
      } finally {
        if (request === seq.current) setBusy(false);
      }
    },
    [proc, query],
  );
  useEffect(() => {
    setBusy(true);
    const timer = window.setTimeout(() => void refresh(), query ? 220 : 0);
    return () => {
      ++seq.current;
      window.clearTimeout(timer);
    };
  }, [refresh, revision, query]);
  const byDay = new Map<string, Thread[]>();
  for (const row of rows) {
    const group = groupOf(row.updatedAt);
    if (!byDay.has(group)) byDay.set(group, []);
    byDay.get(group)?.push(row);
  }
  return (
    <>
      <div className="sy-history-title">
        <strong>历史对话</strong>
        <button className="sy-icon" onClick={close} aria-label="收起历史对话" title="收起历史对话">
          <Sidebar />
        </button>
      </div>
      <button className="sy-new" disabled={locked} onClick={() => choose()}>
        <ComposeEditSquare />
        开启新对话
      </button>
      <label className="sy-search">
        <Search />
        <input
          type="search"
          maxLength={100}
          value={query}
          aria-label="搜索对话标题"
          placeholder="搜索对话标题"
          onChange={(e) => {
            setRows([]);
            setBefore(null);
            setQuery(e.target.value);
          }}
        />
      </label>
      <div className="sy-list" aria-busy={busy}>
        {[...byDay].map(([day, items]) => (
          <section key={day}>
            <h3>{day}</h3>
            {items.map((row) => (
              <button
                className="sy-thread"
                key={row.id}
                disabled={locked}
                title={row.title || '新对话'}
                aria-current={active === row.id ? 'true' : undefined}
                onClick={() => choose(row.id)}
              >
                {row.title || '新对话'}
              </button>
            ))}
          </section>
        ))}
        {failed ? (
          <button className="sy-older" onClick={() => void refresh(before)}>
            读取失败，点击重试
          </button>
        ) : busy ? (
          <p role="status">正在读取…</p>
        ) : before ? (
          <button className="sy-older" onClick={() => void refresh(before)}>
            加载更早对话
          </button>
        ) : !rows.length ? (
          <p>{query ? '没有找到相关对话' : proc ? '暂无旧版记录' : '暂无对话'}</p>
        ) : null}
      </div>
    </>
  );
}

const narrow = () => window.matchMedia('(max-width: 760px)');
export function SyAssistant({ config, latest, tabKey }: Props) {
  const [proc, setProc] = useState(false);
  const [compact, setCompact] = useState(() => narrow().matches);
  const [collapsed, setCollapsed] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const open = compact ? drawer : !collapsed;
  const [procId, setProcId] = useState<string>();
  const [generalId, setGeneralId] = useState(latest);
  useEffect(() => {
    try {
      if (generalId) sessionStorage.setItem(tabKey, generalId);
      else sessionStorage.removeItem(tabKey);
    } catch { /* The server can still resume drafts from history. */ }
  }, [tabKey, generalId]);
  const [ctx, setCtx] = useState<{ id: string; context?: ChatContext }>();
  useEffect(() => {
    function update(e: Event) {
      setCtx((e as CustomEvent<{ id: string; context?: ChatContext }>).detail);
    }
    window.addEventListener('sy:plan-context', update);
    return () => window.removeEventListener('sy:plan-context', update);
  }, []);
  const procRev = 0;
  const [generalRev, setGeneralRev] = useState(0);
  const [procKey, setProcKey] = useState(0);
  const [generalKey, setGeneralKey] = useState(0);
  const locked = false;
  const [used, setUsed] = useState(true);
  const side = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const updateGeneral = useCallback(() => setGeneralRev((n) => n + 1), []);

  const started = useCallback(
    async (id: string) => {
      setGeneralId(id);
      updateGeneral();
    },
    [updateGeneral],
  );
  useEffect(() => {
    const mq = narrow();
    const resize = () => {
      setCompact(mq.matches);
      setDrawer(false);
    };
    mq.addEventListener('change', resize);
    return () => mq.removeEventListener('change', resize);
  }, []);
  useEffect(() => {
    if (!compact || !drawer) return;
    side.current?.querySelector('button')?.focus();
    const listener = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setDrawer(false);
    };
    window.addEventListener('keydown', listener);
    return () => {
      window.removeEventListener('keydown', listener);
      toggle.current?.focus();
    };
  }, [compact, drawer]);
  function choose(id?: string) {
    if (proc && locked) return;
    if (!id || id !== generalId) setCtx(undefined);
    if (proc && !id) {
      setProc(false);
      setGeneralId(undefined);
      setGeneralKey((n) => n + 1);
      setDrawer(false);
      return;
    }
    if (proc) {
      if (!id || id !== procId) {
        setProcId(id);
        setProcKey((n) => n + 1);
      }
    } else if (!id || id !== generalId) {
      setGeneralId(id);
      setGeneralKey((n) => n + 1);
    }
    setDrawer(false);
  }
  const { title, greeting, starters, answerMode } = config;
  return (
    <div className="kw-embed sy-history-shell">
      {compact && open && (
        <button
          tabIndex={-1}
          className="sy-shade"
          aria-label="关闭历史面板"
          onClick={() => setDrawer(false)}
        />
      )}
      {open && (
        <aside ref={side} className="sy-history" aria-label={proc ? '旧版采购记录' : '智能助手历史'}>
          <HistoryList
            key={String(proc)}
            proc={proc}
            revision={proc ? procRev : generalRev}
            active={proc ? procId : generalId}
            choose={choose}
            locked={proc && locked}
            close={() => (compact ? setDrawer(false) : setCollapsed(true))}
          />
        </aside>
      )}
      <main className="sy-main" inert={compact && drawer}>
        <header className="kw-embed-header">
          {(!open || compact) && (
            <button
              className="sy-icon"
              ref={toggle}
              title="展开历史对话"
              aria-label="展开历史对话"
              aria-expanded={open}
              onClick={() => (compact ? setDrawer(true) : setCollapsed(false))}
            >
              <Sidebar />
            </button>
          )}
          <div className="sy-switch">
            <button
              aria-pressed={!proc}
              onClick={() => {
                setUsed(true);
                setProc(false);
              }}
            >
              智能对话
            </button>
            <button aria-pressed={proc} onClick={() => setProc(true)}>
              旧版记录
            </button>
          </div>
          {(!open || compact) && (
            <button
              className="sy-icon"
              disabled={proc && locked}
              title="开启新对话"
              aria-label="开启新对话"
              onClick={() => choose()}
            >
              <ComposeEditSquare />
            </button>
          )}
          <button
            className="sy-icon"
            aria-label="收起"
            title="收起"
            onClick={() => window.parent.postMessage({ type: EMBED_CLOSE }, '*')}
          >
            <X />
          </button>
        </header>
        <div className="sy-pane" hidden={!proc}>
          <Senyuan key={procKey} thread={procId} />
        </div>
        {used && (
          <div className="sy-pane" hidden={proc}>
            <EmbedModeContext.Provider value={{ ...VISITOR, attachments: true }}>
              <ActiveId.Provider value={generalId}>
              <MessageExtras.Provider value={extras}>
              <EmbeddedChat
                key={generalKey}
                answerMode={answerMode}
                conversationId={generalId}
                context={ctx && ctx.id === generalId ? ctx.context : undefined}
                onCreated={started}
                onTurnEnd={updateGeneral}
                heading={greeting ? undefined : title}
                hint={greeting || undefined}
                starters={starters}
                footnote={'采购计划请发送 .xlsx 原件（≤ ' + uploadMB + ' MB） · 导入与生成均需确认'}
              />
            </MessageExtras.Provider>
              </ActiveId.Provider>
            </EmbedModeContext.Provider>
          </div>
        )}
      </main>
    </div>
  );
}
