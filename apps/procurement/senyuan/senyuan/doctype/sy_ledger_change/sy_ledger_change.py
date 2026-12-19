import frappe
from frappe.model.document import Document

class SYLedgerChange(Document):
    def validate(self):
        if not self.is_new() or not self.flags.from_ledger:
            frappe.throw('修改记录由系统生成，禁止修改。')

    def on_trash(self):
        frappe.throw('禁止删除修改记录。')
