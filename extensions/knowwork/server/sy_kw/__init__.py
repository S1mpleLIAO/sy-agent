"""Independent KnowWork extension, loaded via package metadata."""
import json
import logging
import os
from pathlib import Path

logger = logging.getLogger('sy_kw')

class Extension:
    name = 'sy-procurement'
    license_module = None
    model_modules = ()
    rls_tables = ()
    migrations = None

    def setup_api(self, ctx):
        from .history import history_router
        from .member import member_router
        from .turn_context import procurement_context
        cfg = json.loads(Path(os.environ.get('SY_KW_CONFIG','/opt/sy-conf/targets.json')).read_text())
        if not all(cfg.get(k) for k in ('workspace','channel','server','url')):
            raise RuntimeError('缺少工作区、成员渠道或 MCP 服务配置')
        ctx.turn_context.add(procurement_context(ctx, cfg))
        routers = [history_router(ctx,cfg),member_router(ctx,cfg)]
        logger.warning('SY_KW_API_READY version=0.2.0')
        return routers

    def setup_worker(self, ctx):
        logger.warning('SY_KW_WORKER_READY version=0.2.0')

    async def start(self):
        pass

    async def aclose(self):
        pass

extension = Extension()
