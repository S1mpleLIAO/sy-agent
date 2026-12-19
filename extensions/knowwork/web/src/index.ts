import type { Register } from '@knowwork/web/slots/registry';
import { createElement, useContext } from 'react';
import { ActiveId } from './scope';

function TaskEntry({conversationId,running}:{conversationId:string;running:boolean}){
  const current = useContext(ActiveId);
  if(!current || current!==conversationId) return null;
  return createElement('button',{type:'button',className:'sy-task-entry',
    onClick:(event:React.MouseEvent<HTMLButtonElement>)=>{
      event.currentTarget.closest('.kw-chat')?.querySelector('.syd')?.scrollIntoView({block:'nearest'});
    }},running?'正在处理采购任务…':'查看本次采购任务');
}
export function install(register:Register){
  register('chat.top',{Component:TaskEntry});
}
