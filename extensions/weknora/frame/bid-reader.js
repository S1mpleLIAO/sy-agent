// Keep WeKnora's native document drawer and native download (the scrubbed copy).
// Only open local originals on an explicit action and only within the owning KB.
(() => {
  if (parent !== self) return;
  const route = () => location.pathname.match(/^\/platform\/knowledge-bases\/([a-f0-9-]{36})\/?$/)?.[1];
  const token = () => (sessionStorage.getItem('sy.console.active') ? sessionStorage : localStorage).getItem('weknora_token');
  async function get(kb, path, binary=false, signal) {
    if (!kb || route()!==kb || !token()) throw Error('请重新打开知识库');
    const res=await fetch('/api/v1/sy-bid/'+kb+'/'+path,{
      headers:{Authorization:'Bearer '+token()},cache:'no-store',redirect:'error',signal
    });
    if (!res.ok) throw Error(res.status===403?'当前账号无权查看原件，或原件版本已变更。':'暂时无法读取原件，请稍后重试。');
    return binary ? res.blob() : res.json();
  }
  const el=(tag, label, cls)=>{
    const n=document.createElement(tag);
    if(label) n.textContent=label;
    if(cls) n.className=cls;
    return n;
  };
  let active;
  async function open(kb, doc, number) {
    active?.close();
    const modal=el('dialog');
    active=modal;
    modal.setAttribute('aria-label','标书原文');
    modal.style.cssText='width:min(1080px,94vw);max-width:95vw;height:91vh;max-height:93vh;border:1px solid #d9e4df;border-radius:14px;padding:0;margin:auto;background:white;color:#1e3029;box-shadow:0 16px 64px #10291f40;';
    const ui=el('section');
    modal.append(ui);
    const panel=ui.attachShadow({mode:'open'});
    const css=el('style',`
      :host {display:flex;flex-direction:column;height:100%;font:14px/1.6 system-ui,sans-serif}
      header,nav,footer{display:flex;align-items:center;gap:8px;padding:12px 20px;flex-wrap:wrap}
      header{border-bottom:1px solid #e7ece9}
      strong{font-size:17px;flex:1} nav{padding-block:10px}
      button,select{font:inherit;border:1px solid #dbe4de;background:white;border-radius:7px;cursor:pointer;color:#20332a;padding:6px 12px;max-width:100%}
      select{min-width:0;flex:1 1 260px;text-overflow:ellipsis}
      button:hover,button[aria-pressed=true]{background:#eaf8f1;border-color:#9bd2b9;color:#057a4a}
      .primary{background:#087e52;color:white;border-color:#087e52}
      .primary:hover{background:#086645;color:white}
      .notice{color:#a4540c;background:#fff7e8;padding:8px 20px}
      main{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain;background:#f4f6f5}
      article{box-sizing:border-box;max-width:900px;margin:18px auto;padding:25px clamp(15px,4vw,54px);background:white;overflow-wrap:anywhere}
      h3{font-size:18px;margin:22px 0 12px}p{font-size:16px;line-height:1.9;margin:8px 0;white-space:pre-wrap}
      table{border-collapse:collapse;min-width:55%;font-size:14px}td{border:1px solid #cbd8d1;padding:6px}
      iframe{display:block;width:100%;height:100%;border:none}
      footer{font-size:13px;color:#64776e;padding-block:9px}
      .stats{flex:1} @media(max-width:600px){nav,header{padding:8px}select{flex-basis:100%}}
    `);
    const title=el('header'), nav=el('nav'), close=el('button','关闭'), select=el('select');
    const main=el('main'), info=el('footer'), stats=el('span','正在读取章节…','stats');
    const pdf=el('button','图文预览'), plain=el('button','原文文字'), word=el('button','下载原版 Word','primary');
    const note=el('div','','notice');
    note.hidden=true;nav.style.display='none';
    title.append(el('strong',doc.title),close);
    select.setAttribute('aria-label','选择章节');
    nav.append(select,plain,pdf,word);
    info.append(stats,el('span','内网原件可能含敏感信息，请勿发给外部模型。'));
    panel.append(css,title,nav,note,main,info);
    document.body.append(modal);
    const session=token();
    let preview,controller,revision=0;
    const revoke=()=>{if(preview)URL.revokeObjectURL(preview);preview=null;};
    const valid=()=>modal.open && route()===kb && token()===session;
    const guard=setInterval(()=>{if(!valid())modal.close();},1000);
    close.onclick=()=>modal.close();
    const leave=()=>modal.close();
    window.addEventListener('pagehide',leave);
    modal.onclose=()=>{
      clearInterval(guard);controller?.abort();revoke();modal.remove();
      window.removeEventListener('pagehide',leave);
      if(active===modal)active=null;
    };
    modal.showModal();
    const path=doc.id+'/';
    try{
      const data=await get(kb,path+'sections');
      if(!valid() || data.title!==doc.title) return modal.close();
      for(const [idx,x] of data.sections.entries()){
        const option=el('option',(idx?'':'整节　')+x.name);
        option.value=x.number;select.append(option);
      }
      if(number){
        select.value=number;
        if(select.selectedIndex<0)return modal.close();
      }
      nav.style.display='';
      const detail=el('div');detail.hidden=true;
      detail.style.cssText='padding:7px 16px;font-size:13px;line-height:1.65;background:#16835b0d;color:var(--td-text-color-primary,#205446)';
      nav.after(detail);
      let insights;
      function describe(){
        if(!insights)return;
        const terms=insights.terms[select.value]||[];
        const tags=insights.tags.join('、');
        detail.replaceChildren();
        if(!insights.active)detail.append(el('strong','历史版本 · 请核对后引用'));
        if(tags)detail.append(el('div','章节主题　'+tags));
        if(terms.length)detail.append(el('div','本节关键词　'+terms.slice(0,10).join('、')));
        detail.hidden=!detail.childElementCount;
        select.title=terms.join('、');
      }
      fetch('/api/v1/sy-bid-intake/'+kb+'/detail/'+doc.id,{headers:{Authorization:'Bearer '+session},cache:'no-store'})
        .then(r=>r.ok?r.json():null).then(data=>{
          if(!valid() || !data)return;
          insights=data;
          for(const opt of select.options)opt.title=(insights.terms[opt.value]||[]).join('、');
          describe();
        }).catch(()=>{});
      let mode='text';
      async function view(which){
        controller?.abort();controller=new AbortController();
        const id=++revision;
        mode=which;const item=data.sections[select.selectedIndex];describe();
        revoke();main.replaceChildren();main.scrollTop=0;
        note.hidden=!item.note;note.textContent=item.note;
        stats.textContent='正在读取原文…';
        pdf.setAttribute('aria-pressed',String(which==='pdf'));
        plain.setAttribute('aria-pressed',String(which==='text'));
        try{
          const body=await get(kb,path+item.number+'/'+mode,mode==='pdf',controller.signal);
          if(!valid()||id!==revision)return;
          if(mode==='pdf'){
            const frame=el('iframe');frame.title=item.name;
            preview=URL.createObjectURL(body);frame.src=preview+'#zoom=page-width';
            main.append(frame);
          }else{
            const article=el('article');
            for(const [type,line] of body){
              if(type==='table'){
                const table=el('table');
                for(const row of line){
                  const tr=el('tr');
                  for(const cell of row)tr.append(el('td',cell));
                  table.append(tr);
                }
                article.append(table);
              }else article.append(el(type==='h'?'h3':'p',line));
            }
            main.append(article);
          }
          stats.textContent=item.photos+' 张图片　'+item.tables+' 个表格　'+(mode==='text'?'图片与版式请看图文预览':'分页以 Word 打开效果为准');
        }catch(err){if(id===revision)stats.textContent=err.message;}
      }
      plain.onclick=()=>view('text');pdf.onclick=()=>view('pdf');
      select.onchange=()=>view(mode);
      word.onclick=async()=>{
        const item=data.sections[select.selectedIndex];word.disabled=true;
        try{
          const blob=await get(kb,path+item.number+'/word',true);
          if(select.value!==item.number)return;
          if(!valid())return;
          const a=el('a');a.href=URL.createObjectURL(blob);
          a.download=(data.project+' '+item.name).replace(/[\\/:*?"<>|]/g,'-').slice(0,110)+'.docx';
          panel.append(a);a.click();a.remove();
          setTimeout(()=>URL.revokeObjectURL(a.href),45000);
        }catch(err){stats.textContent=err.message;}finally{word.disabled=false;}
      };
      await view(data.sections[0].photos && !data.sections[0].tables && data.sections.length===1 ? 'pdf':'text');
    }catch(err){stats.textContent=err.message;}
  }
  // The original drawer paginates by 25 and doesn't put chunk ids on the DOM.
  // Require the displayed position AND a matching text anchor before linking.
  const anchor = value=>value.replace(/[^\p{L}\p{N}]/gu,'').toLowerCase();
  const chain=(byNo, num)=>{
    const path=[];
    while(num && byNo.has(num) && path.length<9){
      const item=byNo.get(num);
      path.unshift(item);
      num=item.parent;
    }
    return path;
  };
  const chapterCSS=`
    :host{display:block;margin:10px 0 14px;font:13px/1.6 system-ui,sans-serif;color:var(--td-text-color-secondary,#596d67)}
    section{display:flex;flex-direction:column;gap:7px;padding:9px 12px;border-radius:7px;background:var(--td-bg-color-secondarycontainer,#f5f8f7)}
    .path{overflow-wrap:anywhere;font-size:12px}
    b{font-weight:550;color:var(--td-text-color-primary,#253e35)}
    i{font-style:normal;opacity:.6;margin:0 6px}
    div{display:flex;align-items:center;flex-wrap:wrap;gap:6px 10px}
    button,select{font:inherit;cursor:pointer;border-radius:5px}
    button{padding:3px 9px;border:1px solid #b9dacb;background:var(--td-bg-color-container,#fff);color:var(--td-brand-color,#008858)}
    button:hover,button:focus-visible{border-color:currentColor}
    select{max-width:100%;min-width:0;flex:1 1 170px;padding:4px;border:1px solid var(--td-component-stroke,#d9e3df);background:var(--td-bg-color-container,#fff);color:inherit}
  `;
  function decorate(card,state,row){
    const {kb,doc,byNo}=state;
    const choices=row.numbers.map(n=>byNo.get(n)).filter(Boolean);
    if(!choices.length)return;
    const box=el('div');box.dataset.syChapter=row.id;
    const panel=box.attachShadow({mode:'open'});
    const section=el('section'),path=el('span',null,'path'),bar=el('div');
    const sub=el('button','查看完整小节'),up=el('button','查看完整父章节');
    const choose=el('select');
    choose.setAttribute('aria-label','片段内的章节');
    for(const item of choices){
      const opt=el('option',item.name);opt.value=item.number;choose.append(opt);
    }
    if(choices.length>1){
      choose.value=choices.find(item=>!choices.some(x=>x.parent===item.number)).number;
      bar.append(choose);
    }
    function show(){
      const item=byNo.get(choose.value);
      const trail=chain(byNo,item.number);
      const label=doc.title.match(/[（(]([^()（）]+)[）)]$/)?.[1]||doc.title;
      path.replaceChildren(el('span',label));
      for(const x of trail)path.append(el('i','›'),el(x===item?'b':'span',x.name));
      box.dataset.syNumber=item.number;
      sub.textContent=item.parent?'查看完整小节':'查看完整章节';
      sub.title=item.name;
      up.hidden=!item.parent;
      up.title=byNo.get(item.parent)?.name||'';
      sub.onclick=()=>open(kb,doc,item.number);
      up.onclick=()=>{if(item.parent)open(kb,doc,item.parent);};
    }
    choose.onchange=show;show();
    bar.append(sub,up);section.append(path,bar);
    panel.append(el('style',chapterCSS),section);
    card.querySelector('.chunk-header').after(box);
  }
  function syncCards(state,drawer){
    const cards=drawer.querySelectorAll('.chunk-item');
    if(!cards.length)return;
    if(!state.nav){
      if(state.request)return;
      state.request=get(state.kb,state.doc.id+'/navigation').then(data=>{
        if(data.title!==state.doc.title || !state.valid())return;
        state.nav=data.chunks;
        state.byNo=new Map(data.sections.map(x=>[x.number,x]));
        syncCards(state,drawer);
      }).catch(()=>{ /* The native drawer stays usable if the original is unavailable. */ });
      return;
    }
    for(const card of cards){
      const n=Number(card.querySelector('.chunk-index')?.textContent.match(/\d+\s*$/)?.[0]);
      const row=state.nav[n-1],prior=card.querySelector('[data-sy-chapter]');
      const body=card.querySelector(':scope > .md-content');
      const ok=row?.anchor && body && anchor(body.textContent).includes(anchor(row.anchor));
      if(ok && prior?.dataset.syChapter===row.id)continue;
      prior?.remove();
      if(ok)decorate(card,state,row);
    }
    // Show the selected heading above the native parent text without modifying it.
    const selected=drawer.querySelector('.chunk-item:has(.icon-action-btn.is-active[title="查看父块上下文"]) [data-sy-number]');
    const popup=document.querySelector('.chunk-context-popup-overlay .chunk-popup-head');
    if(popup && selected){
      const hint=chain(state.byNo,selected.dataset.syNumber).map(s=>s.name).join(' › ');
      let line=popup.nextElementSibling;
      if(!line?.hasAttribute('data-sy-trail')){
        line=el('div');line.dataset.syTrail='';
        line.style.cssText='padding:10px 16px 4px;font-size:12px;line-height:1.6;color:var(--td-text-color-secondary,#587266)';
        popup.after(line);
      }
      if(line.textContent!==hint)line.textContent=hint;
    }
  }
  document.addEventListener('sy-bid-open',async event=>{
    const {kb,uid,num}=event.detail||{};
    if(!kb||kb!==route()||!token()||!uid)return;
    const session=token();
    try{
      const catalog=await get(kb,'catalog');
      const doc=catalog.find(d=>d.id===uid);
      if(doc && route()===kb && token()===session)await open(kb,doc,num);
    }catch{ /* session ended */ }
  });
  const seen=new WeakMap();
  let queued=false;
  function refresh(){
    queued=false;
    const kb=route();
    for(const header of document.querySelectorAll('.doc-main-drawer.t-drawer--open .doc-drawer-header')){
      const drawer=header.closest('.doc-main-drawer');
      const name=header.querySelector('.doc-drawer-header-title')?.textContent?.trim();
      const session=token();
      const prev=seen.get(header);
      if(prev && prev.kb===kb && prev.name===name && prev.session===session){
        if(prev.doc)syncCards(prev,drawer);
        continue;
      }
      header.querySelector('[data-sy-bid]')?.remove();
      drawer.querySelectorAll('[data-sy-chapter]').forEach(e=>e.remove());
      seen.delete(header);
      if(!kb||!name||!session)continue;
      const state={kb,name,session,valid:()=>seen.get(header)===state && header.isConnected && token()===session && route()===kb};
      seen.set(header,state);
      get(kb,'catalog').then(catalog=>{
        const hits=catalog.filter(doc=>doc.title===name);
        if(hits.length!==1 || !state.valid())return;
        const doc=state.doc=hits[0];
        const button=el('button','查看原文');
        button.dataset.syBid='true';
        button.title='查看详细原文、图文预览及下载原版 Word';
        button.style.cssText='white-space:nowrap;border:1px solid #9ed9bd;background:#effaf4;color:#007d4c;border-radius:6px;padding:5px 10px;cursor:pointer;font-size:13px;flex:none';
        button.onclick=()=>open(kb,doc);
        const actions=header.querySelector('.header-actions');
        if(actions)header.insertBefore(button,actions);
        syncCards(state,drawer);
      }).catch(()=>{ /* Other libraries keep the native controls only. */ });
    }
  }
  const observer=new MutationObserver(()=>{
    if(queued||!route())return;
    queued=true;requestAnimationFrame(refresh);
  });
  observer.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['class']});
  refresh();
})();
