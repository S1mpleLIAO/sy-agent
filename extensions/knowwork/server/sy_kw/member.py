"""Redeem a Frappe one-use JWT through the ORIGINAL member endpoint.
Only the new, native session decides the KnowWork user, never a browser userId.
"""
import hmac
import httpx
from fastapi import APIRouter, HTTPException, Request
from knowwork_server.kernel.tokens import TokenError
from pydantic import BaseModel, ConfigDict, Field
from knowwork_server.channels.models import Channel
from knowwork_server.channels.web_identity import verify, Rejected
from knowwork_server.channels.web_tokens import EmbedTokens
from knowwork_server.channels.supervisor import ChannelSecrets
from knowwork_server.db.base import in_workspace
from knowwork_server.knowledge.crypto import SecretBox
from knowwork_server.tools.mcp.store import SECRET_PURPOSE
from knowwork_server.tools.mcp.connections import McpConnections
from knowwork_server.tools.mcp.models import McpServerRow

class Ticket(BaseModel):
    model_config=ConfigDict(extra='forbid')
    token:str=Field(min_length=1,max_length=8192)

def member_router(ctx,cfg):
    router=APIRouter(prefix='/api/sy/v1',tags=['sy-procurement'])
    master=ctx.settings.master_key.get_secret_value()
    issuer=EmbedTokens.from_master_key(master)
    vault=ChannelSecrets(master)
    connections=McpConnections(ctx.sessionmaker,SecretBox.from_master_key(master,SECRET_PURPOSE))
    ws,cid,sid=cfg['workspace'],cfg['channel'],cfg['server']

    @router.post('/channels/{web_key}/sessions')
    async def exchange(web_key:str, ticket:Ticket, request:Request):
        previous=None
        prior=request.headers.get('Authorization','')
        if prior:
            scheme,_,bearer=prior.partition(' ')
            if scheme.lower()!='bearer':
                raise HTTPException(403,'无法确认上次登录')
            try:
                previous=issuer.verify(bearer)
            except TokenError:
                raise HTTPException(403,'请刷新采购助手') from None
            if previous.workspace_id!=ws or previous.channel_id!=cid or previous.visitor is not None:
                raise HTTPException(403,'上次登录渠道不匹配')
        with in_workspace(ws):
            async with ctx.sessionmaker() as db:
                channel=await db.get(Channel,cid)
                if not (channel and channel.workspace_id==ws and channel.audience=='member' and
                        channel.enabled and channel.platform=='web' and channel.public_config.get('web_key')==web_key):
                    raise HTTPException(403,'成员入口无效')
                secret=vault.open(channel).get('secret','')
        try:
            claims=verify(ticket.token,secret)
        except Rejected:
            raise HTTPException(403,'登录信息已失效') from None
        if not (claims.subject.startswith('sy-') and 'sy-procurement' in claims.groups):
            raise HTTPException(403,'没有采购授权')
        # Only a fixed loopback origin and the server-configured web key. Do not forward cookies.
        origin=str(ctx.settings.public_base_url).rstrip('/')
        async with httpx.AsyncClient(trust_env=False,timeout=12.0) as client:
            response=await client.post(f'http://127.0.0.1:{ctx.settings.public_port}/api/embed/v1/channels/{web_key}/sessions',
                                       headers={'Origin':origin},json={'token':ticket.token})
        if response.status_code!=200:
            raise HTTPException(response.status_code if 400<=response.status_code<500 else 502,'认证失败，请重新登录')
        answer=response.json()
        who=issuer.verify(answer['token'])
        if who.workspace_id!=ws or who.channel_id!=cid or who.visitor is not None or who.user_id==cid:
            raise HTTPException(403,'渠道不匹配')
        if previous is not None and previous.user_id!=who.user_id:
            raise HTTPException(403,'账号已切换，请重新打开采购助手')
        proof=hmac.digest(secret.encode(),('sy-mcp-v1|'+claims.token_id).encode(),'sha256').hex()
        with in_workspace(ws):
            async with ctx.sessionmaker() as db, db.begin():
                srv=await db.get(McpServerRow,sid,with_for_update=True)
                if not (srv and srv.workspace_id==ws and srv.enabled and srv.url==cfg['url'] and
                        srv.auth=='user_token' and (srv.auth_config or {}).get('header','').lower()=='x-sy-member'):
                    raise HTTPException(503,'采购服务尚未配置')
                await connections.save(ws,sid,who.user_id,proof,session=db)
        return answer
    return router
