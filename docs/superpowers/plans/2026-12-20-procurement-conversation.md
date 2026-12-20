# 采购助手多轮核对实施计划

> 执行者使用 Superpowers executing-plans 按项实施和验证。

**目标** 让对话识别已有的 Excel，区分调整范围和更换供应商，保持人工审核。
**架构** KnowWork 的 turn_context 提供本次会话原件信息，ChatContext 传递当前核对摘要。Frappe MCP 处理操作提议，采购扩展合并草稿，原有授权、查重、预览、点击确认和回执链路保留。
**技术栈** Frappe、KnowWork、React、Python、TypeScript 和 DeepSeek。
**需求依据** 用户确认的三个问题和 [采购验收清单](../../ACCEPTANCE.md)。

## Global Constraints
在现有开发分支执行。框架源码和补丁保持不动。外部验证只用模拟资料。保留原站数据、配置和三项技能，不上传 GitHub。

## Review Focus
- 附件已上传而尚未解析，不能误报缺失或自动提交。
- 追加不能覆盖其余行、其他计划或已拆分的数量。
- 移除最后一行和越界请求不得复用上次预览。
- 人工修改、不同对话和失败后的状态必须区分。
- 无效或过期请求不能生成台账。

### Task 1: 采购对话与生成范围
- [x] 在 tests/test_assistant_scope.py 和 tests/browser/chat-scope.cjs 添加并运行失败用例。验证 add、remove、assign、replace 的解析、越界拒绝、草稿衔接、会话摘要和确认失效。
- [x] 扩展 apps/procurement/senyuan/native.py 的 build_ledger 和 dialog.py 的 proposal，保留旧请求行为。由 extensions/knowwork/web/src/ledgerDraft.ts 计算增量选区，ProcurementCard.tsx 合并并核对最新版本。
- [x] 在 extensions/knowwork/server/sy_kw 接入按会话、用户和渠道限定的 turn_context，上传前后通过 ImportReview.tsx 与当前对话上下文区分收到、解析、查重、确认。同步 skills 下的两份采购技能。
- [x] 运行 ./manage check 和 scripts/test_browser.sh，预期全部通过，提交本地分支并做差异复核。

## 验收与清理
- [x] 在同版本空数据站用官方模型和模拟工作簿实跑上传、追加、移除、更换供应商、拆分、人工确认和重复生成。核对数据库及原件。
- [x] 更新现有服务和有改动的已发布技能，复核服务健康和数据基线，删除临时测试资源。

## 验收记录

- 在同一台开发服务器的隔离站，用模拟工作簿通过 KnowWork 原生聊天调用 DeepSeek 官方接口。按消息记录、实际工具参数、生成预览、Frappe 回执和数据库逐项比对。前端操作始终在对话内完成。
- 最后一轮先只做第 1、2 行，单独更换第 2 行供应商，追加第 3 行，移除第 2 行，再单独更换第 1 行供应商。确认后只生成第 1、3 行，第 2 行仍待采。重复请求没有新增记录。
- 另一轮核实手动编辑、拆分 12 件为 5 件和 7 件、取消草稿以及口头确认不写入。新原件优先核对，同号复传不会覆盖原计划。
- 当前选择属于页面内草稿。恢复旧对话时，若最后一次追加、移除或换供应商找不到原草稿，需要重新明确完整范围。跨标签页不保证同步，应以当前页面确认清单和提交回执为准。
- 回归通过 91 项自动化测试、KnowWork 扩展上下文隔离测试和 8 组浏览器测试。已删除验收站及其沙箱、临时卷、网络、原件和中间镜像。
