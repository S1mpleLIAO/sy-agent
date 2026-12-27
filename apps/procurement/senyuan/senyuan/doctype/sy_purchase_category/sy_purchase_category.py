import re

import frappe
from frappe.model.document import Document

from senyuan.services.assignment import eligible
from senyuan.services.common import require, text


class SYPurchaseCategory(Document):
    def validate(self):
        self.plan_prefix = text(self.plan_prefix).upper() or None
        self.source_label = text(self.source_label) or None
        require(self.category_name not in ("未分类", "待分配", "*"), "请另选类别名称。")
        require(not self.plan_prefix or re.fullmatch(r"[A-Z0-9]+", self.plan_prefix), "前缀只能包含字母和数字。")
        if not self.enabled:
            return
        for key in ("source_label", "plan_prefix"):
            if self.get(key):
                other = frappe.db.exists(self.doctype, {key: self.get(key), "enabled": 1, "name": ["!=", self.name]})
                require(not other, "该出处或计划前缀已由其他启用的采购类别使用。")
        if self.default_purchaser:
            require(eligible(self.default_purchaser), "请选择启用的森远采购员或管理员。")
