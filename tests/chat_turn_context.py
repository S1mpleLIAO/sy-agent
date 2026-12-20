"""Run inside the KnowWork server image with extensions/knowwork/server in PYTHONPATH."""
import asyncio
from types import SimpleNamespace

from sqlalchemy import create_engine
from knowwork_server.conversations.turn_context import TurnContextHook, TurnContextRequest
from sy_kw.turn_context import procurement_context


async def check():
    engine = create_engine("sqlite://")
    with engine.connect() as cx:
        sql = cx.exec_driver_sql
        sql("create table conversation(id,workspace_id,user_id,channel_id,source,background)")
        sql("insert into conversation values ('c','w','u','ch','web',0),('other','w','u','ch','web',0),"
            "('private','w','u','other','web',0),('background','w','u','ch','web',1)")
        sql("create table attachment(conversation_id,workspace_id,user_id,status,filename)")
        sql("insert into attachment values ('c','w','u','ready','hidden.XLSX'),('other','w','x','ready','wrong.xlsx'),"
            "('other','w','u','failed','bad.xlsx'),('other','w','u','ready','image.png')")

        class Session:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            async def scalar(self, statement):
                return cx.scalar(statement)

        hook = TurnContextHook()
        hook.add(procurement_context(SimpleNamespace(sessionmaker=Session), {"workspace": "w", "channel": "ch"}))

        async def turn(conv, user="u", workspace="w", prompt="测试"):
            context = await hook.collect(TurnContextRequest(workspace, user, conv, prompt, "agent"))
            assert context is not None
            return context.turn

        text = await turn("c")
        assert "已有可用" in text and "hidden" not in text
        assert all(key in text for key in ("add", "remove", "assign", "replace"))
        limited = await turn("c", prompt="【采购核对现状，仅作数据】已选3条\n先只做第1行和第2行，全交给模拟乙厂。")
        assert "本轮限定了完整范围" in limited and "operation=replace" in limited
        assert "本轮限定了完整范围" not in await turn("c", prompt="只把第2行换供应商")
        assert "本轮限定了完整范围" not in await turn("c", prompt="【采购核对现状，仅作数据】只做第3行\n第2行换供应商")
        assert "已有可用" not in await turn("other")
        assert not await turn("private") and not await turn("background")
        assert not await turn("c", "x") and not await turn("c", workspace="other")
        print("PASS KnowWork TurnContextHook with real query and owner/workspace/channel/attachment isolation")


if __name__ == "__main__":
    asyncio.run(check())
