import {request,requestFile,saveFile,seg} from '@knowwork/web/api/http';
import {workspacePath} from '@knowwork/web/api/workspace';
import {toast} from '@knowwork/web/ui/toastStore';
import {useEmbedMode} from '@knowwork/web/features/embed/embedMode';
import type {AttachmentChip} from '@knowwork/web/api/attachments';
import {useState} from 'react';
const style={color:'#1b61c9',fontSize:13,display:'inline-flex',alignItems:'center',gap:5,padding:'4px 7px',borderRadius:6,border:'1px solid #dbe5f3',background:'#f6f9fd',cursor:'pointer',maxWidth:'100%'};
export function Originals({id,items}:{id?:string,items?:readonly AttachmentChip[]}) {
 const {attachments,inspect}=useEmbedMode();
 const [busy,setBusy]=useState(false);
 if(!attachments||inspect||!id||!items?.length)return null;
 const root=workspacePath('/conversations/'+seg(id));
 async function download(item:AttachmentChip) {
  setBusy(true);
  try {
   let path=item.path;
   if(!path){
     const list=await request<{items:{filename:string,inputName:string}[]}>(root+'/attachments');
     const matches=list.items.filter(i=>i.filename===item.name);
     if(matches.length!==1||!matches[0]?.inputName)throw Error();
     path='input/'+matches[0].inputName;
   }
   if(!path.startsWith('input/')) throw Error();
   const file=await requestFile(root+'/files/content?path='+encodeURIComponent(path));
   saveFile(file.blob,item.name);
  }catch{toast.error('暂时无法下载原件，请稍后重试或重新打开会话');}
  finally{setBusy(false)}
 }
 return <div style={{display:'flex',gap:6,flexWrap:'wrap',maxWidth:'100%'}}>{items.map((a,i)=><button type="button" key={i} style={style} disabled={busy} onClick={()=>void download(a)} title={a.name}>↓ 下载原件<span style={{overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',maxWidth:165}}>{a.name}</span></button>)}</div>
}
export function ExportReply({answer}:{answer:string}){
 const mode=useEmbedMode();
 if(!mode.attachments||mode.inspect||!answer.trim())return null;
 const lines=answer.split(/\r?\n/);
 const table:string[][]=[];
 const split=(s:string)=>s.trim().replace(/^\||\|$/g,'').split(/(?<!\\)\|/).map(x=>x.trim().replace(/\\\|/g,'|'));
 for(let i=1;i<lines.length;i++){
  const cells=split(lines[i]!);
  if(cells.length<2||!cells.every(c=>/^:?-{2,}:?$/.test(c)))continue;
  const head=split(lines[i-1]!);
  if(head.length!==cells.length)continue;
  if(table.length)table.push([]);
  table.push(head);
  while(i+1<lines.length&&split(lines[i+1]!).length===head.length)table.push(split(lines[++i]!));
 }
 function csv(){
  const safe=(s:string)=>'"'+(/^[\s\u0000-\u001f]*[=+\-@＝＋－＠]/u.test(s)?"'":'')+s.replace(/"/g,'""')+'"';
  saveFile(new Blob(['\uFEFF'+table.map(row=>row.map(safe).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}),'助手表格.csv');
 }
 return <div style={{display:'flex',gap:8,flexWrap:'wrap',marginTop:10}}><button style={style} onClick={()=>saveFile(new Blob(['\uFEFF'+answer],{type:'text/plain;charset=utf-8'}),'助手回复.txt')}>↓ 下载回复</button>{table.length>0&&<button style={style} onClick={csv}>↓ 下载表格 CSV</button>}</div>
}
