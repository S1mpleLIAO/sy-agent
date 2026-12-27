# 采购数据字典

本页由 `python3 scripts/schema.py` 从标准 DocType JSON 生成。修改字段定义后重新生成。站点自定义字段、权限覆盖和 Frappe 自带的 `name`、`creation`、`modified` 等字段单独管理。

## SY Archive

[模型定义](../apps/procurement/senyuan/senyuan/doctype/sy_archive/sy_archive.json) · [控制器](../apps/procurement/senyuan/senyuan/doctype/sy_archive/sy_archive.py) · 数据表 `tabSY Archive` · 主表 · 6 个字段

命名规则为 `field:archive_no`。

| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |
|---|---|---|---|---|
| `archive_no` | 历史编号 | Data | — | 必填、唯一、标准列表 |
| `sheet_name` | 工作表 | Data | — | 标准列表 |
| `row_number` | 原表行 | Int | — | 标准列表 |
| `item_title` | 品名 | Small Text | — | 必填 |
| `product_code` | 产品编码 | Data | — | — |
| `source_cells` | 原始十六列 | Long Text | — | 隐藏 |

## SY Assistant Turn

[模型定义](../apps/procurement/senyuan/senyuan/doctype/sy_assistant_turn/sy_assistant_turn.json) · [控制器](../apps/procurement/senyuan/senyuan/doctype/sy_assistant_turn/sy_assistant_turn.py) · 数据表 `tabSY Assistant Turn` · 主表 · 4 个字段

命名规则为 `hash`。

| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |
|---|---|---|---|---|
| `account_key` | 账号标识 | Data | — | 必填 |
| `thread_ref` | 会话标识 | Data | — | 必填 |
| `subject_text` | 标题 | Data | — | 必填 |
| `turn_body` | 问答记录 | Long Text | — | 必填 |

## SY Contract

[模型定义](../apps/procurement/senyuan/senyuan/doctype/sy_contract/sy_contract.json) · [控制器](../apps/procurement/senyuan/senyuan/doctype/sy_contract/sy_contract.py) · 数据表 `tabSY Contract` · 主表 · 6 个字段

命名规则为 `field:contract_no`。

| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |
|---|---|---|---|---|
| `contract_no` | 合同号 | Data | — | 必填、唯一、标准列表 |
| `supplier` | 供应商 | Link | SY Supplier | 标准列表 |
| `signed_on` | 签订日期 | Date | — | 标准列表 |
| `attachment` | 合同附件 | Attach | — | — |
| `original_name` | 文件名 | Data | — | — |
| `remarks` | 备注 | Small Text | — | — |

## SY Dialog Draft

[模型定义](../apps/procurement/senyuan/senyuan/doctype/sy_dialog_draft/sy_dialog_draft.json) · [控制器](../apps/procurement/senyuan/senyuan/doctype/sy_dialog_draft/sy_dialog_draft.py) · 数据表 `tabSY Dialog Draft` · 主表 · 2 个字段

命名规则为 `hash`。

| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |
|---|---|---|---|---|
| `revision_id` | 核对版本 | Data | — | 必填 |
| `draft_body` | 当前采购草稿 | Long Text | — | 必填 |

## SY Ledger

[模型定义](../apps/procurement/senyuan/senyuan/doctype/sy_ledger/sy_ledger.json) · [控制器](../apps/procurement/senyuan/senyuan/doctype/sy_ledger/sy_ledger.py) · 数据表 `tabSY Ledger` · 主表 · 45 个字段

命名规则为 `format:TZ-{######}`。

| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |
|---|---|---|---|---|
| `plan` | 计划编号 | Link | SY Plan | 标准列表 |
| `source_line` | 计划明细标识 | Data | — | 唯一、隐藏、标准列表 |
| `line_number` | 原序号 | Int | — | 标准列表 |
| `plan_date` | 计划日期 | Date | — | — |
| `origin_label` | 出处 | Data | — | — |
| `purchase_category` | 采购类别 | Link | SY Purchase Category | — |
| `purchaser` | 采购负责人 | Link | User | — |
| `item_title` | 品名 | Small Text | — | 必填 |
| `specification` | 规格或材质 | Small Text | — | — |
| `product_code` | 产品编码 | Data | — | — |
| `request_qty` | 需求数量 | Float | — | — |
| `unit_label` | 单位 | Data | — | — |
| `planned_date` | 计划供货时间 | Date | — | — |
| `plan_note` | 计划备注 | Small Text | — | — |
| `material_type` | 物料类别 | Data | — | — |
| `purchased_qty` | 采购数量 | Float | — | — |
| `purchase_unit` | 采购单位 | Data | — | — |
| `unit_price` | 单价 | Currency | — | — |
| `price_entered` | 单价已填写 | Check | — | — |
| `expected_date` | 预计供货时间 | Date | — | — |
| `supplier` | 供应商 | Link | SY Supplier | — |
| `contract` | 合同号 | Link | SY Contract | — |
| `office_note` | 原表 0A | Data | — | — |
| `order_state` | 下单情况 | Select | 未下单、部分下单、已下单、已取消、待确认 | 必填 |
| `arrival_state` | 到货情况 | Select | 待确认、未到货、部分到货、已到货 | 必填 |
| `payment_state` | 付款情况 | Select | 待确认、未付款、部分付款、已付款 | 必填 |
| `invoice_state` | 发票情况 | Select | 待确认、未结、部分已结、已结 | 必填 |
| `ordered_on` | 下单日期 | Date | — | — |
| `received_on` | 到货登记日 | Date | — | — |
| `remarks` | 补充说明 | Small Text | — | — |
| `change_log` | 修改记录 | Long Text | — | 隐藏 |
| `record_source` | 数据来源 | Select | Excel 导入、计划生成、手动新增 | 只读 |
| `ledger_status` | 台账状态 | Select | 待确认、进行中、待审核、已归档、已取消 | 只读 |
| `archive_ref` | 原始记录 | Link | SY Archive | 唯一、只读 |
| `legacy_contract` | 原合同号 | Data | — | 只读 |
| `approved_by` | 归档审核人 | Link | User | 只读 |
| `approved_at` | 归档审核时间 | Datetime | — | 只读 |
| `archive_method` | 归档方式 | Data | — | 只读 |
| `archive_basis` | 归档依据 | Small Text | — | 只读 |
| `prior_status` | 归档前状态 | Data | — | 只读 |
| `archived_at` | 归档时间 | Datetime | — | 只读 |
| `archived_by` | 归档操作账号 | Data | — | 只读 |
| `sy_parent_line` | 分配来源行 | Data | — | 只读、隐藏 |
| `sy_waived` | 免采数量 | Float | — | 只读、隐藏 |
| `sy_reason` | 分配原因 | Small Text | — | 只读、隐藏 |

## SY Ledger Change

[模型定义](../apps/procurement/senyuan/senyuan/doctype/sy_ledger_change/sy_ledger_change.json) · [控制器](../apps/procurement/senyuan/senyuan/doctype/sy_ledger_change/sy_ledger_change.py) · 数据表 `tabSY Ledger Change` · 主表 · 8 个字段

命名规则为 `hash`。

| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |
|---|---|---|---|---|
| `ledger` | 台账编号 | Link | SY Ledger | 必填、标准列表 |
| `operator_id` | 操作账号 | Link | User | 必填、标准列表 |
| `action_type` | 操作方式 | Data | — | 标准列表 |
| `field_label` | 修改字段 | Data | — | 标准列表 |
| `before_value` | 修改前 | Long Text | — | — |
| `after_value` | 修改后 | Long Text | — | — |
| `reason` | 备注或原因 | Small Text | — | — |
| `event_id` | 操作批次 | Data | — | — |

## SY Plan

[模型定义](../apps/procurement/senyuan/senyuan/doctype/sy_plan/sy_plan.json) · [控制器](../apps/procurement/senyuan/senyuan/doctype/sy_plan/sy_plan.py) · 数据表 `tabSY Plan` · 主表 · 12 个字段

命名规则为 `field:plan_no`。

| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |
|---|---|---|---|---|
| `plan_no` | 计划编号 | Data | — | 必填、唯一、标准列表 |
| `plan_date` | 计划日期 | Date | — | 标准列表 |
| `origin_label` | 出处 | Data | — | 标准列表 |
| `purchase_category` | 采购类别 | Link | SY Purchase Category | — |
| `purchaser` | 采购负责人 | Link | User | — |
| `original_name` | 原始文件名 | Data | — | — |
| `original_file` | 原始文件 | Attach | — | — |
| `sheet_list` | 工作表清单 | Small Text | — | — |
| `check_note` | 核对提示 | Small Text | — | — |
| `filename_no` | 文件名编号 | Data | — | — |
| `items` | 计划明细 | Table | SY Plan Item | — |
| `sy_import` | 导入版本与待处理行 | Long Text | — | 只读、隐藏 |

## SY Plan Item

[模型定义](../apps/procurement/senyuan/senyuan/doctype/sy_plan_item/sy_plan_item.json) · [控制器](../apps/procurement/senyuan/senyuan/doctype/sy_plan_item/sy_plan_item.py) · 数据表 `tabSY Plan Item` · 子表 · 10 个字段

命名规则为 `框架默认`。

| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |
|---|---|---|---|---|
| `line_number` | 原序号 | Int | — | 必填、标准列表 |
| `item_title` | 品名 | Small Text | — | 必填 |
| `specification` | 规格或材质 | Small Text | — | — |
| `product_code` | 产品编码 | Data | — | — |
| `request_qty` | 需求数量 | Float | — | — |
| `unit_label` | 单位 | Data | — | — |
| `planned_date` | 计划供货时间 | Date | — | — |
| `plan_note` | 计划备注 | Small Text | — | — |
| `extra_note` | 原表补充信息 | Small Text | — | — |
| `sy_drawing` | 图纸编号 | Data | — | 只读、隐藏 |

## SY Purchase Category

[模型定义](../apps/procurement/senyuan/senyuan/doctype/sy_purchase_category/sy_purchase_category.json) · [控制器](../apps/procurement/senyuan/senyuan/doctype/sy_purchase_category/sy_purchase_category.py) · 数据表 `tabSY Purchase Category` · 主表 · 6 个字段

命名规则为 `field:category_name`。

| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |
|---|---|---|---|---|
| `category_name` | 采购类别 | Data | — | 必填、唯一、标准列表 |
| `enabled` | 启用 | Check | — | 标准列表 |
| `source_label` | 匹配出处 | Data | — | 标准列表 |
| `plan_prefix` | 计划编号前缀 | Data | — | 标准列表 |
| `default_purchaser` | 默认负责人 | Link | User | 标准列表 |
| `remarks` | 备注 | Small Text | — | — |

## SY Supplier

[模型定义](../apps/procurement/senyuan/senyuan/doctype/sy_supplier/sy_supplier.json) · [控制器](../apps/procurement/senyuan/senyuan/doctype/sy_supplier/sy_supplier.py) · 数据表 `tabSY Supplier` · 主表 · 4 个字段

命名规则为 `field:supplier_title`。

| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |
|---|---|---|---|---|
| `supplier_title` | 供应商名称 | Data | — | 必填、唯一、标准列表 |
| `contact_name` | 联系人 | Data | — | 标准列表 |
| `contact_phone` | 联系方式 | Data | — | 标准列表 |
| `remarks` | 备注 | Small Text | — | — |
