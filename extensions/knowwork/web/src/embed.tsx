import '@knowwork/web/styles/index.css';
import '@knowwork/web/styles/tokens.css';
import '@knowwork/web/styles/ui.css';
import '@knowwork/web/styles/app.css';
import '@knowwork/web/styles/chat.css';
import '@knowwork/web/styles/mentions.css';
import '@knowwork/web/styles/preview.css';
import '@knowwork/web/styles/theme.css';
import { createRoot } from 'react-dom/client';
import { useState, useEffect } from 'react';
import { BrowserRouter } from 'react-router';
import { Providers } from '@knowwork/web/app/Providers';
import { getConversation, listConversations } from '@knowwork/web/api/conversations';
import { fetchEmbedConfig, type EmbedSession, type EmbedConfig } from '@knowwork/web/api/embed';
import { setEmbedToken } from '@knowwork/web/api/embedAuth';
import { request, seg } from '@knowwork/web/api/http';
import { useWorkspaceStore } from '@knowwork/web/stores/workspace';
import { EMBED_READY } from '@knowwork/web/features/embed/protocol';
import { tokenFromHost } from '@knowwork/web/features/embed/loginToken';
import { SyAssistant } from './SyAssistant';
import { parentOrigin } from './origin';

// This entry hosts the stock EmbeddedChat. Other embed modes and admin routes use stock index.html.
function ProcurementEmbed(){
  const [ready, show] = useState<{ config: EmbedConfig; latest?: string; tabKey: string }>();
  const [failed, fail] = useState(false);
  useEffect(()=>{
    let stopped=false;
    let timer=0;
    const key=decodeURIComponent(location.pathname.split('/').pop()||'');
    const close=()=>{ window.clearTimeout(timer); setEmbedToken(null); if(!stopped) { show(undefined); fail(true); } };
    async function connect(config:EmbedConfig, first:boolean){
      if(stopped) return;
      const token=await tokenFromHost();
      if(stopped) return;
      const session=await request<EmbedSession>('/api/sy/v1/channels/'+seg(key)+'/sessions',
        {method:'POST',body:{token},quietUnauthorized:true});
      if(stopped) return;
      if(!session.token||!session.workspaceId||!Number.isFinite(session.expiresAt)||session.expiresAt<=Date.now()/1000) throw Error('无效会话');
      setEmbedToken(session.token);
      useWorkspaceStore.setState({id:session.workspaceId});
      timer=window.setTimeout(()=>void connect(config,false).catch(close),
        Math.max(30,session.expiresAt-Date.now()/1000-600)*1000);
      if(first){
        const page=await listConversations();
        const tabKey = ['sy:active', session.workspaceId, session.channelId].join(':');
        let latest = page.items[0]?.id;
        // Only remember the active id in this tab. Revalidate it under the current identity.
        try {
          const saved = sessionStorage.getItem(tabKey);
          if (saved && /^[a-zA-Z0-9_.:-]{1,160}$/.test(saved) &&
              (page.items.some(c => c.id === saved) || (await getConversation(saved))?.id === saved))
            latest = saved;
        } catch { /* Deleted, no longer visible or storage unavailable. */ }
        if (!stopped) show({ config, latest, tabKey });
      }
    }
    async function open(){
      if(!key||window.parent===window) throw Error('请从采购系统进入');
      const config=await fetchEmbedConfig(key);
      if(stopped) return;
      if(config.access!=='member') throw Error('仅支持成员渠道');
      const {title,color,position}=config;
      window.parent.postMessage({type:EMBED_READY,title,color,position},parentOrigin);
      await connect(config,true);
    }
    void open().catch(close);
    return ()=>{ stopped=true; window.clearTimeout(timer); setEmbedToken(null); };
  },[]);
  if(failed) return <div role="alert">采购授权未生效，请在工作台重新登录。</div>;
  return ready?<SyAssistant {...ready}/>:<div role="status">正在连接采购助手…</div>;
}
createRoot(document.getElementById('root')!).render(<BrowserRouter><Providers><ProcurementEmbed/></Providers></BrowserRouter>);
