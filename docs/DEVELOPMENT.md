# 开发指南

[回到项目首页](../README.md) · [字段字典](DATA_MODEL.md) · [本地组装和测试](BUILD.md) · [升级与回滚](UPGRADE.md)

## 1. 先找到负责这件事的代码

以下路径相对于 [apps/procurement/senyuan](../apps/procurement/senyuan)。

| 文件 | 维护内容 | 排查入口 |
| --- | --- | --- |
| `hooks.py`、`access.py` | 应用注册，安装前创建角色，限制访客及无采购角色账号 | `install_role`、`permitted`、`check`，以及 `before_request` |
| `www/procurement.py`、`www/procurement.html` | 登录后工作台，注入 CSRF、管理员标记和渠道标识 | 页面加载顺序和 URL 版本参数 |
| `frontend/main.js`、`state.js`、`workspace/navigation.js` | 入口、共享状态、页面导航 | 页面事件在 main.js 统一导出，逻辑看各模块 |
| `frontend/plans/`、`suppliers/selection.js`、`api/confirmation.js` | 原件、人工导入、供应商选择和确认 | 批量导入、拆单与关联回归 |
| `public/plan-batch.js` | 多份工作簿逐份核对、选表、调整元数据、显示重复差异 | `mountPlanBatch` 单一源码，组装时复制到 KnowWork 组件目录 |
| `frontend/assistant/bridge.js` | 当前工作台与采购嵌入页的消息桥 | 检查来源、窗口、动作后调用 `senyuan.dialog.flow` |
| `api.py`、`agent.py` | Frappe 白名单和兼容入口 | 业务改动进入下方服务目录 |
| `services/plans.py`、`plan_import.py`、`documents.py` | 计划、工作簿解析、查重、原件 | `inspect_plan`、`batch_import`、`save_plan` |
| `services/suppliers.py`、`allocation.py`、`ledger.py` | 推荐入口、拆分余量、台账写入 | `recommend_suppliers`、`balance`、`generate`、`change` |
| `services/access.py`、`confirmation.py`、`tickets.py` | 身份、预览、回执 | `principal`、`prepare`、`confirm` |
| `services/common.py`、`workspace.py`、`query.py` | 通用校验、数据读取、筛选 | `workspace`、`plan_rows` |
| `services/reviews.py`、`audit.py` | 审核、变更明细 | 结合 `lifecycle.py` 的 `save` 查看 |
| `sourcing.py` | 匹配依据、历史采购证据、异常、已有台账关联和一键采用资格 | `norm`、`match`、`candidates`、`bulk_vendor`、`verify` |
| `lifecycle.py`、`batch_archive.py` | 常规保存、状态计算、逐字段审计、批量审核归档 | `phase`、`save`、`record`。批量归档单独锁定并批量写入，需同时覆盖测试 |
| `extra_fields.py` | 扩展字段元数据、值的类型校验、权限、附件及 Link 选项 | `schema`、`parse`、`apply`、`bind`、`download` |
| `native.py`、`native_auth.py` | 供 KnowWork 调用的采购方法和成员授权 | `METHODS`、`authorize`、`remember` |
| `dialog.py` | 采购核对卡、预览票据、按用户和会话区分回执 | `proposal`、`get_matches`、`issue`、`approve`、`flow` |
| `www/syassistant.py`、`identity.py` | 普通成员登录票据与管理员授权 | `login_ticket`、`admin_gate`、`profile`，两种身份用途不同 |
| `chat_history.py` | 查看旧版采购对话 | 新版历史从 KnowWork 读取 |
| `senyuan/doctype/`、`modules.txt`、`patches.txt` | 标准元数据、控制器、模块和迁移入口 | 实际业务模型在第二层 `senyuan` 中 |

工作台的 `public/workbench.js` 从 `frontend/main.js` 打包。列表与筛选在 `tables/`、`filters/`，台账操作在 `ledger/`，扩展字段和导出在 `forms/`、`export/`。`public/dialog-1218.js` 仅供独立兼容页使用。修改工作台后按[构建说明](BUILD.md)更新生成文件并调整模板静态资源版本。

## 2. 从需求到台账的关键关系

```mermaid
erDiagram
    SY_PLAN ||--|{ SY_PLAN_ITEM : items
    SY_PLAN o|--o{ SY_LEDGER : plan
    SY_PLAN_ITEM o|--o{ SY_LEDGER : allocation
    SY_SUPPLIER o|--o{ SY_LEDGER : supplier
    SY_SUPPLIER o|--o{ SY_CONTRACT : supplier
    SY_CONTRACT o|--o{ SY_LEDGER : contract
    SY_ARCHIVE o|--o{ SY_LEDGER : archive_ref
    SY_LEDGER ||--o{ SY_LEDGER_CHANGE : ledger
```

图中 `allocation` 表示业务关联。`source_line` 和 `sy_parent_line` 是 Data 字段，数据库不会替业务代码自动验证这个关联。`SY Assistant Turn` 独立于采购单据。

- **标识**。计划主键来自 `plan_no`。子表由 Frappe 维护 `parent`、`parenttype`、`parentfield` 和 `idx`。原 Excel 序号 `line_number` 用于展示，追踪分配要用子行 `name`。不同需求即使产品编码相同也不能合行。台账的 `name` 按 `TZ-{######}` 编号。
- **拆分**。新建分配写 `sy_parent_line`。首笔满足条件时也写唯一字段 `source_line`，旧记录及关联已有台账也可能只带 `source_line`。统计用 `sy_parent_line or source_line`，不能只按计划号、产品编码或首笔统计。手工或历史记录允许暂时没有计划关系。
- **剩余量**。`remaining = max(0, request_qty − 有效分配采购量 − 确认放弃量)`。已取消的台账不占分配。计划 30 件，甲 10、乙 15，剩 5。如选择关闭剩余并写原因，5 计入 `sy_waived`。超量需写原因并另行确认。拆分后不能把多笔 `request_qty` 相加当作需求。
- **日期**。`plan_date` 是计划业务日期。计划和台账的系统 `creation` 分别表示记录建档时间。工作台对有原件的导入计划展示导入时间。`planned_date` 保留计划供货日期，`expected_date` 允许后续跟进。历史迁入时间不能当作历史实际采购时间。
- **状态**。常规路径在 `lifecycle.phase` 内计算。`已到货 + 已付款 + 已结` 对应待审核，有审核人和时间后才归档。历史归档保留原口径，取消及待确认另有分支。`SY Ledger Change` 控制器拒绝直接修改或删除已有审计，批量归档也要写日志。
- **并发**。业务版本 `rev` 来自 `modified`。分配版本 `allocRev` 来自关联台账及修改时间。被他人修改后应重新核对。生成预览不能当作正式回执，提交时再次校验分配和候选。

## 3. 四种新增需求怎么做

### A. 加一个普通字段，例如物流单号

1. 在隔离开发站的 Customize Form 选择 `SY Ledger`，加一个 `Data` 类型的 Custom Field。记下实际生成的字段名，例如 `custom_tracking_no`。
2. 按需要勾选 In List View、In Standard Filter。检查字段是否隐藏、只读、受权限级别限制或启用了依赖条件。动态元数据只接受可读、非系统生成且通过 `schema()` 检查的字段。
3. 刷新工作台，确认 `api.workspace` 返回 `extensions` 和行值 `ex_custom_tracking_no`。依次验证编辑、重新读取、筛选、导出及修改记录。导出还受 DocType 导出权限和 `report_hide` 影响，附件不随列表导出。
4. 在 KnowWork 先调用 `senyuan.native.fields`，再用 `native.query` 的 `show` 或 `extension` 验证精确查询。已有技能的修改能力以实际工具和确认卡为准。
5. 这个 Custom Field 保存在站点数据库里。需要交给其他环境时，增加按字段名筛选的 fixtures 并在开发站导出，或通过版本化迁移创建。当前仓库尚未配置这些 fixtures。不要同时把同名字段又加到标准 JSON。新增必填字段前先安排老记录的回填和导入默认值。

当前支持 Data、Date、Check、Select、Small Text、Text、Currency、Int、Float、Link、Attach。回写权限、类型校验和附件处理仍在后端。这个能力只为 `SY Ledger` 开发。

### B. 加一个影响流程的标准字段，例如承诺交货日期

在开发站执行 `./manage dev-on`，按[后台建模流程](BUILD.md#在后台创建标准-doctype)修改标准 DocType，或按项目现有模式编辑 `sy_ledger.json`。标准字段要同时维护 `fields` 与 `field_order`、字段类型和权限，更新时间按 Frappe 导出结果管理。首次部署先允许旧值为空。需要回填时用可重复执行的补丁登记在 `patches.txt`，逐条定义旧数据语义。

接着检查 `api.start_ledger / change / workspace`、`agent.generate`、`lifecycle.save`。对照工作台的编辑、列表、筛选、导出代码。要支持按承诺日期问答，再改 `native.DATES` 和查询投影、`sy-query`。普通扩展字段的自动发现机制不会自动发现新增的标准字段。

新建完整单据时，在开发站选模块 `Senyuan`，新建标准 DocType，核对生成的 JSON、控制器和测试骨架。为负责人、角色、权限、状态变化、回滚和附件逐项定规则。生产站不打开开发模式。

```bash
# 在开发站的 bench 目录执行，DEV_SITE 指定独立测试站点
bench --site "$DEV_SITE" migrate

# 回到本项目仓库根目录执行
python3 -B scripts/schema.py
python3 -B scripts/check.py
python3 -B -m unittest discover -s tests -v
```

### C. 修改推荐逻辑

以缺编码为例，先在 `tests/test_procurement.py` 写清单一供应商、不同供应商、不同编码、疑似重复、失效供应商的预期。然后改 `sourcing.py`。候选推荐和确认时的复核要一致。

`options` 是可选项，`defaultVendor` 是完全匹配时的预填，`bulkVendor` 决定能否点击一键采用。人工和对话卡都读取这些字段。多供应商、编码或规格冲突、图号矛盾、疑似同一需求时应保留人工判断。界面不能根据第一条候选、第一屏或历史次数自行选定。已输入、拆分、取消勾选及选择关联的明细应保留原操作。

### D. 增加一个技能，例如查延期风险

先判断能否用现有 `native.query` 表达，能复用时优先增加示例和验收用例。需要新方法时，先在 Frappe 中定义权限、过滤、分页和返回字段，再决定是否加入 `native_auth.METHODS`。`agent.guard` 对整个本站的 `/api/v2/mcp` 生效。新方法须登记白名单，不要开放任意 DocType 和写入接口。

| 业务 | 技能源码 | 目前的调用 |
| --- | --- | --- |
| 采购查询与字段解释 | [sy-query](../skills/sy-query/SKILL.md) | `senyuan.native.query` 和 `senyuan.native.fields` |
| 导入采购计划 | [sy-import](../skills/sy-import/SKILL.md) | `senyuan.native.plan_import` 发起核对，附件由卡片读取 |
| 生成采购台账 | [sy-generate](../skills/sy-generate/SKILL.md) | `senyuan.native.build_ledger` 返回候选与操作提议 |

KnowWork 通过 `mcp__syfrappe__call_method` 调用业务方法。新增写入类能力还应定义草稿、预览、本人确认、一次性票据、提交复查和审计。现有对话桥仅接受 `receipts / offer / inspect / plans / plan / matches / preview / approve`。增加动作时需同步前端消息桥与 `dialog.flow`。模型本身不能提交确认。

技能正文更新后，在测试工作区核对同名草稿，逐份导入并发布，检查启用状态和渠道授权。发布版本、测试结果和回滚版本要写入当次发布记录。`apps/procurement/skills/sy-query` 供旧版 `agent.ai_parse` 读取。KnowWork 技能源文件位于根目录的 `skills/`。

## 4. 提交前至少复测

| 场景 | 期望 |
| --- | --- |
| 一份和多份计划，含无默认工作表、重复计划、编号差异和暂存行 | 先核对、后提交。保留原件，重复项明确提示。计划导入不生成台账 |
| 两个入口处理相同需求 | 候选、批量采用资格、冲突和剩余量一致 |
| 关联已有记录、拆单、取消及超量 | 保留唯一关系，不重复生成，数量和日志一致 |
| 过期预览、重复点击、切换账号或会话 | 拒绝无效确认，无额外写入。通过回执核对结果 |
| 改预计供货时间，再批量审核 | 计划日期保持原值，审计可追溯，非待审核记录被拒绝 |
| 无采购角色、采购员、管理员分别登录 | 页面、工具、原件和后台权限符合角色，两个成员的历史互不可见 |

以上是发布验收清单。离线测试仅覆盖其中一部分，涉及账号、数据库、模型和真实附件的场景需在隔离测试站使用模拟数据验证。

## 采购任务卡维护说明

入口位于 `extensions/knowwork/web/src`。KnowWork 原生会话承载文件和消息，采购扩展在同一个任务区域更新内容。采购工作台沿用自己的批量导入组件，推荐、校验、写入仍共用 Frappe 采购服务。

| 文件 | 负责内容 |
| --- | --- |
| `ProcurementCard.tsx` | 当前会话、附件选择、两次提交、续办和回执 |
| `ImportReview.tsx` | 识别原件、切换工作表、计划信息、异常与批量查重 |
| `LedgerReview.tsx` | 多计划合并核对、调整范围、供应商汇总、最终确认 |
| `OrderLine.tsx` | 行编辑、拆分、相似记录关联、扩展字段、表格与回执 |
| `ledgerDraft.ts` | 草稿、缺项校验、分配序列化和助手提议 |
| `useReviewPreview.ts` | 延时校验，修改后立即隐藏旧票据，忽略迟到的响应 |
| `procurementTypes.ts`、`procurementBridge.ts` | 消息类型、同源校验、按会话读取原件及调用 Frappe |
| `Decision.tsx`、`ProcurementCard.css` | 确认控件和响应式排版 |

第一步仅在点击“确认导入计划”后才保存原件与有效计划。已有计划不覆盖。第二步预填服务端认可的唯一推荐，冲突或疑似重复必须人工核对。展开全部可以改选、拆分、暂不处理或恢复某一行。只有点击“确认生成台账”才写入或关联。已导入的计划独立存在，第二步中断后可按编号继续。

对话接口 `dialog.issue` 逐份校验扩展字段，将最多 10 份计划交给同一张预览票据。`dialog.approve` 校验会话，`services.confirmation` 在一次请求内重新校验和写入。不得由消息文本触发批准。预览票据过期或计划被他人修改时重新核对。先查回执再判断是否重试。

浏览器回归使用 `scripts/test_browser.sh`。设置 `WEB_DIST`、`PLAYWRIGHT_PACKAGE` 和本机已有的 `TEST_IMAGE`。构建时采用开发站来源地址的包需额外设置 `TEST_FRAPPE_ORIGIN` 与构建值一致。测试容器断网，浏览器只使用模拟响应。话术与控件名称同步修改 `sy-import` 和 `sy-generate` 并核对该工作区已发布版本。
