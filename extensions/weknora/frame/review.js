// Read-only supplement to the native WeKnora approval dock. Never submit a decision.
(() => {
  const host='__FRAPPE_ORIGIN__';
  let active;
  function make(tag, value) {
    const el=document.createElement(tag);
    if(value!=null)el.textContent=typeof value==='string'?value:JSON.stringify(value);
    return el;
  }
  function block(s,reason) {
    s.ok=false;
    s.panel.classList.add('sy-wait');
    s.body.replaceChildren(make('strong',reason));
  }
  function ask(s) {
    if(!s.panel.isConnected || active!==s)return;
    s.nonce=String(++seq);
    parent.postMessage({source:'sy-weknora',type:'review',handle:s.handle,nonce:s.nonce},host);
  }
  let seq=0;
  addEventListener('message',e=>{
    const s=active,d=e.data;
    if(!s || e.source!==parent || e.origin!==host || d?.source!=='sy-frappe' ||
       !['review','displayed'].includes(d.type) || d.nonce!==s.nonce || d.handle!==s.handle)return;
    if(d.type==='displayed'){
      if(!d.ok){block(s,'核对失败，请拒绝并重新预览。');return;}
      s.ok=true;s.panel.classList.remove('sy-wait');
      return;
    }
    const v=d.review;
    if(!v || v.summary!==s.summary || !v.rows?.length){
      block(s,'预览已过期、被替换或无法核实，请拒绝后重新预览。');return;
    }
    if(s.ok)return;
    const list=make('details'), header=make('summary','查看完整清单（'+v.rows.length+' 项）');
    list.open=v.rows.length<=6;
    list.append(header);
    const wrap=make('div'), table=make('table'), tr=make('tr');
    wrap.className='sy-scroll';
    for(const c of v.columns)tr.append(make('th',c));
    table.append(tr);
    for(const row of v.rows){
      const r=make('tr');
      for(const cell of row)r.append(make('td',cell??''));
      table.append(r);
    }
    wrap.append(table);list.append(wrap);
    s.body.replaceChildren(make('strong',v.summary));
    for(const note of v.warnings)s.body.append(make('div',note));
    s.body.append(list,make('small','分配有误请先拒绝，再在原对话调整。仅批准本次操作。'));
    parent.postMessage({source:'sy-weknora',type:'displayed',handle:s.handle,nonce:s.nonce},host);
  });
  function scan(){
    const p=document.querySelector('.prompt-panel:has(.prompt-args)');
    if(!p){active=null;return;}
    if(active?.panel===p && active.body.isConnected)return;
    if(!/confirm_(import|ledger)|确认导入采购计划|确认生成或关联采购台账/.test(p.innerText))return;
    const args=p.querySelector('.prompt-args');
    if(!args.querySelector('textarea')){
      const btn=args.querySelector('button[aria-expanded=false]');
      if(btn && !btn.dataset.sy){btn.dataset.sy='open';btn.click();}
      return;
    }
    const txt=args.querySelector('textarea').value;
    if(!txt)return;
    let data;
    try{data=JSON.parse(txt);}catch{return;}
    const body=make('div');body.className='sy-list';
    args.before(body);args.hidden=true;
    const s=active={panel:p,body,handle:data.ticket,summary:data.review};
    block(s,'正在核对本次采购清单…');
    if(/^[a-f0-9]{36}$/.test(s.handle))ask(s);
    else block(s,'核对单编号无效，请拒绝后重新预览。');
  }
  setInterval(scan,300);
  setInterval(()=>{if(active&&!document.hidden)ask(active);},5000);
  document.addEventListener('visibilitychange',()=>{if(active&&!document.hidden)ask(active);});
  document.addEventListener('keydown',e=>{
    if(e.key==='Enter' && active && !active.ok){e.stopImmediatePropagation();e.preventDefault();}
  },true);
})();
