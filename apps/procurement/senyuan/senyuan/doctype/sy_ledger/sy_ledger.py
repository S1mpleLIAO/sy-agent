import frappe
from frappe.model.document import Document
from senyuan.lifecycle import phase

class SYLedger(Document):
    def validate(self):
        if not self.flags.via_ledger or self.ledger_status!=phase(self):
            frappe.throw('请通过采购台账页面操作。')

    def on_trash(self):
        frappe.throw('台账请使用取消功能，禁止删除。')

