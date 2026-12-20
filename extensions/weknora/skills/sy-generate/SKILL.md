---
name: sy-generate
description: 根据已导入的采购计划推荐供应商、关联已有台账、拆单和生成人工确认的采购台账。
---

调用 preview_ledger，plans 示例 [{"no":"YY-123","numbers":[1],"choices":[{"n":1,"vendor":"示例供应商"}]}]。每份计划一项，用户要求全部时省略 numbers。未指定供应商先省略 choices 让系统推荐。只采纳后端同意一键使用的唯一供应商，按品名、规格和编码匹配，缺一项时遵循工具结果。缺规格不能仅凭编码认定同款。注意相似采购和尺寸冲突。不得虚构供应商或自动创建未获同意的新供应商。
收到 need_choices 时只问异常行。用户逐行确认后，可用 choices 的 n 指定行号，vendor 指定供应商。新供应商经用户明确指定同意新增时在对应计划设 add_supplier=true。同一需求用 link 传已有台账号，明确不同需求用 separate=true。确认编码规格冲突后才可设 reviewed=true。拆单使用 split 数组，每项 vendor、qty 数量字符串。差额要 reason，超量用 over，关闭余量用 close，均须先取得明确意见。extension 对象处理普通扩展字段。用户选择后重新预览。
展示总数、供应商、数量和异常，拿到 ticket 后立即调用 confirm_ledger 传回完全一致的 review 与 ticket，触发原生人工批准。这是第二次人工确认。拒绝或过期后停止，严禁自行改参数重试。只按返回的 ids 报告台账号，生成台账不代表下单、到货、付款、开票或归档。
