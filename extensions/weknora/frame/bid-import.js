// Companion for the existing library. Native search, documents, Wiki and graph stay in place.
(() => {
  if (parent !== self) return;
  const target = '__BID_KB__';
  const current = () => target && location.pathname.replace(/\/$/, '') === '/platform/knowledge-bases/' + target;
  const token = () => (sessionStorage.getItem('sy.console.active') ? sessionStorage : localStorage).getItem('weknora_token');
  const el = (tag, txt, cls) => {
    const item = document.createElement(tag);
    if (txt) item.textContent = txt;
    if (cls) item.className = cls;
    return item;
  };
  const button = (name,fn,cls) => {
    const b=el('button',name,cls);
    b.type='button'; b.onclick=fn;
    return b;
  };
  const styles = 'dialog{width:min(940px,94vw);max-height:90vh;box-sizing:border-box;padding:0;border:none;border-radius:14px;color:var(--td-text-color-primary,#172b25);background:var(--td-bg-color-container,white);box-shadow:0 22px 70px #12292332;font:14px/1.65 system-ui,sans-serif}dialog::backdrop{background:#0c1b1955}header,footer,nav,.row{display:flex;flex-wrap:wrap;align-items:center;gap:10px}header,footer{padding:14px 24px;border-bottom:1px solid #84958c30}header{font-size:18px;font-weight:650}footer{border:0;border-top:1px solid #84958c30}main{padding:18px 24px;max-height:62vh;min-height:210px;overflow:auto}nav{margin:12px 0}.fill{flex:1;min-width:0}button,input,select{font:14px/1.5 inherit;font-family:inherit;font-size:14px;padding:8px 12px;border:1px solid #839f934a;border-radius:7px;background:var(--td-bg-color-container,white);color:inherit}button{cursor:pointer;white-space:nowrap}button:hover{color:#008751;border-color:#519f80}.primary,.primary:hover{background:#008858;color:white;border-color:#008858}button:disabled{opacity:.5;cursor:wait}input[type=checkbox]{accent-color:#008858}input[type=text]{min-width:120px}label{cursor:pointer}small,p{font-size:13px;color:var(--td-text-color-secondary,#596c66)}.warn{color:#af650f}.msg{font-size:13px;color:#a4540d;margin:0 24px}.msg:not(:empty){padding:10px 0}.drop{display:block;border:1px dashed #63ab93;border-radius:10px;background:#28b37809;padding:26px;text-align:center}.row{padding:12px 0;border-bottom:1px solid #839f932f}.unit{display:flex;align-items:baseline;padding:6px;white-space:pre-wrap;overflow-wrap:anywhere}.unit:hover{background:#28b3780e}.unit:has(:not(:checked)) span{text-decoration:line-through;opacity:.55}details{width:100%}summary{color:#008858;cursor:pointer}details section{max-height:300px;overflow:auto}.footnote{font-size:12px;color:var(--td-text-color-secondary,#536a61)}h3{margin:14px 0 6px;font-size:15px}strong,span{overflow-wrap:anywhere}.green{color:#008858}.hit{padding:12px 0;border-bottom:1px solid #86998f3c}.hit button{margin:4px 6px 4px 0}.hit p{margin:6px 0}button.toggle{color:#008858;border-color:#8bc5af}';
  let active;
  function launch(mode) {
    if(!current() || !token()) return;
    active?.close();
    const login=token(), host=el('div');
    const root=host.attachShadow({mode:'open'});
    const modal=active=el('dialog');
    const head=el('header'), main=el('main'), foot=el('footer'), msg=el('div','','msg');
    const title=el('span',mode==='lookup'?'跨项目检索':'导入历史标书','fill');
    head.append(title,button('关闭',()=>modal.close()));
    msg.setAttribute('role','alert');
    modal.setAttribute('aria-label',title.textContent);
    modal.append(head,msg,main,foot);
    root.append(el('style',styles),modal);document.body.append(host);
    let timer,seq=0;
    const valid=()=>modal.open && login===token() && current();
    const guard=setInterval(()=>{if(!valid())modal.close();},800);
    modal.onclose=()=>{clearInterval(guard);clearTimeout(timer);host.remove();};
    modal.showModal();
    const note=s=>{msg.textContent=s;};
    const reset=()=>{clearTimeout(timer);seq++;main.replaceChildren();foot.replaceChildren();note('');};
    async function request(path,body) {
      if(!valid())throw Error('登录已失效');
      const file=body instanceof File;
      const r=await fetch('/api/v1/sy-bid-intake/'+target+'/'+path,{
        method:body?'POST':'GET',cache:'no-store',redirect:'error',
        headers:{Authorization:'Bearer '+login,'X-Bid-Action':'review-v1',
          'Content-Type':file?'application/octet-stream':'application/json'},
        body:file?body:JSON.stringify(body)});
      const data=await r.json().catch(()=>({}));
      if(!valid())throw Error('会话已切换');
      if(!r.ok)throw Object.assign(Error(data.error || (r.status===403?'当前账号无权限或登录已失效':'请求未完成，请重新打开任务查看')),data);
      return data;
    }
    function review(st) {
      reset();
      const d=st.draft;
      title.textContent='核对入库内容';
      const code=el('input'), project=el('input','', 'fill');
      code.value=d.code; code.placeholder='请输入采购编号';code.setAttribute('aria-label','采购编号');
      project.value=d.title;project.placeholder='请输入项目名称';project.setAttribute('aria-label','项目名称');
      const info=el('nav');info.append('项目',project,'编号',code);main.append(info);
      const warnings=d.sections.filter(s=>s.flags.length).length;
      const stat=el('div',d.sections.length+' 个二级章节　'+warnings+' 个需留意　'+d.sections.reduce((n,s)=>n+s.photos,0)+' 处图形仅保留在内网');
      main.append(stat);
      if(st.version>1)main.append(el('p','编号已存在。确认后将建立 v'+st.version+'，旧版原件保留，默认检索新版。','warn'));
      if(d.guessed)main.append(el('p','部分编号根据标题顺序推算，请核对大纲。如需调整层级，请修正原件后重新上传。','warn'));
      if(d.exceptions.length)main.append(el('p','按 Word 实际层级处理，需核对 '+d.exceptions.join('，'),'warn'));
      const toggle=el('input');toggle.type='checkbox'; toggle.checked=warnings>0;
      const label=el('label'); label.append(toggle,' 只看需留意的章节');
      const list=el('section');
      main.append(label,list);
      const check=el('input');check.type='checkbox';
      const consent=el('label',null,'fill');
      consent.append(check,' 我已核对目录及允许入库的内容，同意将所选脱敏正文、项目与章节信息用于已配置的外部模型和检索。');
      const edits=[];
      const rows=[];
      for(const s of d.sections){
        const row=el('div',null,'row'), caption=el('div',null,'fill');
        caption.append(el('small',s.chapter),el('div',s.no+' '+s.name));
        if(s.flags.length)caption.append(el('small',s.flags.join(' · '),'warn'));
        const select=el('select');select.setAttribute('aria-label',s.no+' 入库范围');
        for(const [v,name] of [['technical','技术正文与图谱'],['excerpt','脱敏正文'],['outline','仅目录']]){
          const o=el('option',name);o.value=v;select.append(o);
        }
        select.value=s.mode;select.disabled=s.locked;
        row.append(caption,select);
        const edit={no:s.no,mode:s.mode,omit:[]};
        edits.push(edit);
        select.onchange=()=>{edit.mode=select.value;check.checked=false;};
        if(s.units.length){
          const details=el('details'), content=el('section');
          details.append(el('summary','核对可用正文 · '+s.units.length+' 段，可取消勾选'),content);
          details.ontoggle=()=>{
            if(!details.open || content.childElementCount)return;
            s.units.forEach((u,i)=>{
              const l=el('label',null,'unit'),c=el('input');
              c.type='checkbox';c.checked=true;
              l.append(c,el('span',u.text));content.append(l);
              c.onchange=()=>{edit.omit=edit.omit.filter(x=>x!==i);if(!c.checked)edit.omit.push(i);check.checked=false;};
            });
          };
          row.append(details);
        }
        rows.push([row,s]);list.append(row);
      }
      toggle.onchange=()=>rows.forEach(([r,s])=>r.style.display=toggle.checked&&!s.flags.length?'none':'');
      toggle.onchange();
      project.oninput=code.oninput=()=>{check.checked=false;};
      const send=button('确认并入库',async()=>{
        if(!check.checked){note('请先核对外发范围并勾选确认。');return;}
        send.disabled=true;
        try{await request(st.id+'/confirm',{checked:true,version:st.version,revision:st.revision,title:project.value,code:code.value,sections:edits});watch(st.id);}
        catch(e){if(e.version){st.version=e.version;check.checked=false;}note(e.message+(e.version?'，将建立 v'+e.version:''));send.disabled=false;}
      },'primary');
      foot.append(consent,button('稍后核对',()=>modal.close()),send);
    }
    async function watch(id) {
      reset();
      const point=seq;
      try{
        const st=await request(id);
        if(seq!==point)return;
        if(st.phase==='review'){review(st);return;}
        main.append(el('h3',st.note));
        if(['parsing','publishing'].includes(st.phase)){
          main.append(el('p','关闭窗口后可从「导入历史标书」继续查看。'));
          timer=setTimeout(()=>watch(id),3200);
        }
        if(st.phase==='retry')foot.append(button('继续上次任务',async()=>{
          try{await request(id+'/retry',{});watch(id);}catch(e){note(e.message);}
        },'primary'));
        if(st.phase==='completed')foot.append(button('刷新知识库',()=>location.reload(),'primary'));
        foot.append(button('任务列表',home));
      }catch(e){note(e.message);foot.append(button('返回',home));}
    }
    async function home(){
      reset();
      title.textContent='导入历史标书';
      const pick=el('input');pick.type='file';pick.accept='.docx';pick.hidden=true;
      const zone=el('div',null,'drop');
      const choose=button('选择原始 Word',()=>pick.click(),'primary');
      zone.append(pick,choose,el('p','支持拖入单份 .docx，最大 150 MB。原件保存在内网。'));
      main.append(zone,el('p','上传后先检查大纲并生成脱敏预览。仅确认后才会调用模型，图片、签章及受限附件不参与检索。'));
      async function upload(file){
        if(!file || choose.disabled)return;
        if(!/\.docx$/i.test(file.name)||file.size>150*1024*1024){note('请选择 150 MB 以内的 .docx 文件');return;}
        choose.disabled=true;note('正在上传到内网…');
        try{
          const st=await request('upload',file);
          if(st.duplicate){note('相同原件已经入库 · '+st.code+' v'+st.version+'，已跳过。');choose.disabled=false;return;}
          watch(st.id);
        }catch(e){choose.disabled=false;note(e.message);}
      }
      zone.ondragover=e=>{e.preventDefault();e.stopPropagation();};
      zone.ondrop=e=>{e.preventDefault();e.stopPropagation();upload(e.dataTransfer.files[0]);};
      pick.onchange=()=>{upload(pick.files[0]);pick.value='';};
      const point=seq;
      try{
        const tasks=await request('jobs');
        if(seq!==point)return;
        if(tasks.length)main.append(el('h3','我的入库任务'));
        for(const st of tasks){
          const row=el('div',null,'row');
          row.append(el('span',new Date(st.updated*1000).toLocaleString()+' · '+st.note,'fill'),button('查看',()=>watch(st.id)));
          if(['review','invalid'].includes(st.phase))row.append(button('放弃草稿',async()=>{
            if(!confirm('放弃这次未发布的上传和预览？'))return;
            try{await request(st.id+'/discard',{});home();}catch(e){note(e.message);}
          }));
          main.append(row);
        }
      }catch(e){note(e.message);}
    }
    function lookup(){
      const bar=el('nav'),q=el('input',null,'fill'),results=el('div');
      q.placeholder='输入技术名、缩写或需求，例如 QM9790、IPMI、集群安装调试';
      q.setAttribute('aria-label','跨项目检索词');
      const go=button('检索',async()=>{
        if(go.disabled)return;
        go.disabled=true;results.replaceChildren();note('正在检索…');
        try{
          const data=await request('lookup',{query:q.value});
          note('');
          const read=(uid,num)=>button((num?'查看 '+num+' · ':'')+data.titles[uid],()=>{
            document.dispatchEvent(new CustomEvent('sy-bid-open',{detail:{kb:target,uid,num}}));
          },'toggle');
          results.append(el('h3','匹配章节 · 优先展示不同项目'));
          if(!data.results.length)results.append(el('p','没有匹配的已发布章节。'));
          for(const h of data.results.slice(0,8)){
            const hit=el('div',null,'hit');
            hit.append(read(h.uid));
            if(h.excerpt)hit.append(el('p',h.excerpt));
            if(h.matched_tags?.length)hit.append(el('p','主题 · '+h.matched_tags.join('、')));
            for(const [no,words]of h.keywords)hit.append(button(no+' · '+words.join('、'),()=>read(h.uid,no).click()));
            results.append(hit);
          }
          for(const [k,name] of [['wiki','Wiki 词条与别名'],['graph','图谱实体 · 同名归组']]){
            results.append(el('h3',name+'　'+data[k].length+' 组'));
            for(const item of data[k]){
              const det=el('details');det.append(el('summary',item.name+' · '+item.sources.length+' 份章节'));
              det.append(el('p','来源写法　'+item.labels.join('、')));
              for(const uid of item.sources)det.append(read(uid));
              results.append(det);
            }
          }
          if(data.clipped)results.append(el('p','仅展示本次原生检索返回的部分结果，可以补充型号或规格缩小范围。'));
        }catch(e){note(e.message);}finally{go.disabled=false;}
      },'primary');
      q.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)go.click();};
      bar.append(q,go);
      main.append(bar,el('small','查询使用原生混合检索，检索词会提交给已配置的向量模型。请勿输入个人信息。'),results);
      q.focus();
    }
    if(mode==='lookup')lookup();else home();
  }
  let queued=false, user;
  function mount(){
    queued=false;
    if(!current() || user!==token()){
      document.querySelectorAll('[data-bid-entry]').forEach(n=>n.remove());
      user=token();
    }
    if(!current() || !user)return;
    const bar=document.querySelector('.doc-view-toggle + .doc-filter-actions');
    if(!bar || bar.querySelector('[data-bid-entry]'))return;
    const box=el('span');box.dataset.bidEntry='';
    box.style.cssText='display:flex;gap:6px;align-items:center';
    const a=button('跨项目检索',()=>launch('lookup')), b=button('导入历史标书',()=>launch('import'));
    for(const x of [a,b])x.style.cssText='font:inherit;white-space:nowrap;border:1px solid #8fcfb4;background:var(--td-bg-color-container,#fff);color:#008858;cursor:pointer;padding:6px 10px;border-radius:7px';
    b.style.background='#008858';b.style.color='#fff';
    box.append(a,b);bar.prepend(box);
    // The public native upload path is blocked for this library only.
    const native=bar.querySelector('[data-guide="kb-detail-add-doc"]');
    if(native){native.hidden=true;native.style.display='none';native.dataset.bidHidden='';}
  }
  new MutationObserver(()=>{
    if(!current())document.querySelectorAll('[data-bid-hidden]').forEach(n=>{n.hidden=false;n.style.display='';delete n.dataset.bidHidden;});
    if(!queued){queued=true;requestAnimationFrame(mount);}
  }).observe(document.body,{subtree:true,childList:true});
  mount();
})();

