"""No access by email, client-supplied user id, visitor or global administrator."""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, tuple_
from knowwork_server.conversations.models import Conversation
from knowwork_server.access.vocab import WORKSPACE_RESOURCE, Action
from knowwork_server.db.base import in_workspace

def history_router(ctx,cfg):
    router=APIRouter(prefix='/api/workspaces/{workspace_id}/sy/v1',tags=['sy-procurement'])
    member=ctx.principal('conversations:use')

    @router.get('/history')
    async def history(workspace_id:str, who=Depends(member),
                      q:str=Query('',max_length=100), limit:int=Query(30,ge=1,le=60),
                      before:str|None=Query(None,max_length=140)):
        if not (who.is_embedded and who.visitor is None and who.user_id!=who.channel_id
                and who.channel_id==cfg['channel'] and workspace_id==cfg['workspace']==who.workspace_id
                and ctx.access.engine.healthy and ctx.access.check(who.user_id,workspace_id,WORKSPACE_RESOURCE,Action.USE)):
            raise HTTPException(403,'只允许当前渠道已授权成员查看本人对话')
        C=Conversation
        query=select(C.id,C.title,C.updated_at).where(
            C.workspace_id==workspace_id, C.channel_id==who.channel_id, C.source=='web',
            C.user_id==who.user_id,C.background.is_(False))
        if q.strip():
            query=query.where(C.title.icontains(q.strip(),autoescape=True))
        if before:
            try:
                stamp,key=before.split('|',1)
                when=datetime.fromisoformat(stamp)
                if not key or when.tzinfo is None: raise ValueError()
            except ValueError:
                raise HTTPException(422,'分页参数无效') from None
            query=query.where(tuple_(C.updated_at,C.id)<tuple_(when,key))
        with in_workspace(workspace_id):
            async with ctx.sessionmaker() as db:
                rows=(await db.execute(query.order_by(C.updated_at.desc(),C.id.desc()).limit(limit+1))).all()
        items=[dict(id=k,title=t,updatedAt=d.isoformat()) for k,t,d in rows[:limit]]
        cursor=items[-1]['updatedAt']+'|'+items[-1]['id'] if len(rows)>limit else None
        return dict(items=items,next=cursor)

    return router
