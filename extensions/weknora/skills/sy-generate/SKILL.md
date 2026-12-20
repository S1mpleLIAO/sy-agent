---
name: sy-generate
description: 采购台账草稿、推荐、增减行、修改供应商、拆单、关联、恢复与确认。
---
同一对话的草稿由 preview_ledger 管理，禁止自己按历史文本推演重建。每次先 describe 工具。参数 operation 必填。首次选行 {"operation":"replace","plans":[{"no":"YY-123","numbers":[1],"choices":[{"n":1,"vendor":"模拟厂"}]}]}。用户明确全选才用 all 且不传 numbers。空行号禁止提交。范围不明先问。首次只说根据计划生成时先问具体行或全部。
多轮修改须携带工具上次返回的 revision。忘记版本、回复中断、刷新后用 {"operation":"inspect"} 查草稿；恢复当前预览用 resume 和 revision，不传 plans。追加用 add 和新增行 numbers；去掉用 remove 和要去掉的 numbers；只改供应商用 assign 和变化行 choices，不要替换范围。只有用户明确重选范围才 replace。范围变化后以返回 scope 为准。禁止改为全量重试。blocked 时不提交；被拒绝后保留草稿，等下一条用户指令。
只问 need_choices 中异常行。choices 每行传 n，指定 vendor 或拆分 split:[{"vendor":"甲厂","qty":"2"},{"vendor":"乙厂","qty":"3"}] 或关联已有台账号 link。新增供应商需用户明确同意，放在对应计划 add_supplier=true。不同需求传 separate=true，确认规格冲突后 reviewed=true，有差额须 reason，超量 over，关闭余量 close 均要先获同意。无需重传未改行。未指定时让系统推荐，不能仅凭编码或相似物料认同款。
拿到 ticket 时说明总数和范围，随后按原样传 review、ticket 调用 confirm_ledger 唤起原生审批。用户明确只查或暂不提审时仅展示草稿。不得在聊天中泄露凭据。批准后按 ids 报告台账号。生成台账不会下单付款。
