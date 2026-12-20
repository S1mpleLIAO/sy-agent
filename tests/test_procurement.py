"""Offline smoke tests. No Frappe site, browser identity, Redis or external model."""
import sys
import types
from pathlib import Path
import unittest
import tempfile
from unittest.mock import Mock, patch
from types import SimpleNamespace as Record

app = Path(__file__).resolve().parents[1]/'apps/procurement'
sys.path.insert(0,str(app))
frappe = types.ModuleType('frappe')
frappe.whitelist = lambda **kwargs:lambda fn:fn
frappe.sessions = types.ModuleType('frappe.sessions')
frappe.utils = types.ModuleType('frappe.utils')
frappe.utils.now = frappe.utils.today = lambda: '2026-01-01'
filemanager = types.ModuleType('frappe.utils.file_manager')
filemanager.save_file = Mock(side_effect=AssertionError('unexpected write'))
frappe.throw = Mock(side_effect=ValueError('invalid request'))
frappe.get_list = Mock()
with patch.dict(sys.modules,{'frappe':frappe,'frappe.sessions':frappe.sessions,
        'frappe.utils':frappe.utils,'frappe.utils.file_manager':filemanager}):
    from senyuan import sourcing, agent, lifecycle, dialog
    from senyuan.services import plan_import, ledger, query


class PrivateQueryTermsTests(unittest.TestCase):
    def test_site_terms_are_local(self):
        with tempfile.TemporaryDirectory() as td:
            file = Path(td) / "sy-query-terms.json"
            file.write_text('["示例部件", "  DEMO-ABC  "]', encoding="utf-8")
            with patch.object(query.frappe, "get_site_path", return_value=str(file), create=True) as site:
                self.assertEqual(query.local_terms("查示例部件", []), ["示例部件"])
                self.assertIn("demo-abc", query._site_terms())
                site.assert_called_with("private", "sy-query-terms.json")

    def test_new_site_uses_visible_rows_without_private_file(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(query.frappe, "get_site_path", return_value=str(Path(td) / "missing"), create=True):
                self.assertIn("示例泵业", query.local_terms("查示例泵业", [{"vendor":"示例泵业"}]))
                self.assertNotIn("示例泵业", query.local_terms("查示例泵业", []))
                self.assertEqual(query.local_terms("查加急", []), ["加急"])


def sample(**changes):
    row = dict(item_title='测试件',specification='A10',product_code='QA01',plan_note='',
        unit_label='件',planned_date='2026-02-01',name='ROW',plan='',ledger_status='进行中',order_state='已下单',
        plan_date='2025-11-01',supplier='样例甲',line_number=1,request_qty=5)
    return Record(**(row|changes))


def recommendation(line,*rows):
    plan = Record(name='PLAN',plan_date='2026-01-01',items=[line])
    frappe.get_list.return_value = list(rows)
    with patch.dict(sys.modules,{'senyuan.agent':agent}):
        return sourcing.candidates(plan,[line])[0]


class Rules(unittest.TestCase):
    def test_exact_prefill(self):
        self.assertEqual(recommendation(sample(),sample())['defaultVendor'],'样例甲')

    def test_missing_code(self):
        line = sample(product_code='')
        rec = recommendation(line,sample(),sample(name='R2'))
        self.assertEqual(rec['bulkVendor'],'样例甲')
        self.assertFalse(rec['defaultVendor'])
        self.assertEqual(line.product_code,'')

    def test_missing_spec(self):
        self.assertEqual(recommendation(sample(specification='—'),sample())['bulkVendor'],'样例甲')

    def test_conflict(self):
        for other in [sample(supplier='样例乙'),sample(product_code='QA02'),sample(supplier='')]:
            self.assertFalse(recommendation(sample(product_code=''),sample(),other)['bulkVendor'])

    def test_duplicate(self):
        rec=recommendation(sample(product_code=''),sample(),sample(name='R2',plan_date='2026-01-01',
            source_line=None,unit_label='',modified='1',contract=None,legacy_contract=None,
            arrival_state='',payment_state='',invoice_state=''))
        self.assertTrue(rec['possible'])
        self.assertFalse(rec['bulkVendor'])

    def test_status(self):
        row=sample(arrival_state='已到货',payment_state='已付款',invoice_state='已结',
                   approved_by='',approved_at='')
        row.get=vars(row).get
        self.assertEqual(lifecycle.phase(row),'待审核')
        row.approved_by='样例'; row.approved_at='2026-02-08'
        self.assertEqual(lifecycle.phase(row),'已归档')
        row.order_state='已取消'
        self.assertEqual(lifecycle.phase(row),'已取消')

    def test_partial_allocation(self):
        row=sample(request_qty=10)
        result=agent.balance(row,{'ROW':(4,2,[])})
        self.assertEqual(str(result['remaining']),'4')

    def test_quantity_matches_keep_source_and_unit(self):
        row=dict(n=7,name='模拟泵',spec='泵-A',qty='5 件',code='X1',row=14)
        canonical=plan_import.canonical_lines
        for qty in ('5.0件','05.000件','5件','５　件'):
            self.assertEqual(canonical([row]),canonical([dict(row,qty=qty)]))
        for change in (dict(n=8),dict(spec='泵-B'),dict(code='X2'),dict(qty='5套'),
                       dict(qty='5'),dict(qty='5.000001件'),dict(qty='50件')):
            self.assertNotEqual(canonical([row]),canonical([row | change]))
        self.assertNotEqual(canonical([dict(row,qty='5 mW')]), canonical([dict(row,qty='5 MW')]))
        self.assertEqual((row['row'],row['qty']),(14,'5 件'))

    def test_same_day_lookalikes_require_a_fresh_review(self):
        import hashlib
        day='2026-01-01'
        def upload(n):
            return dict(key=str(n),no='P'+str(n),date=day,src='模拟')
        docs={str(n):dict(no='P'+str(n),date=day,fileno='',fileday='',sheet='计划',
             lines=[dict(n=3,name='模拟泵',qty=qty)],pending=[],file=str(n).encode(),filename=str(n)+'.xlsx')
             for n,qty in enumerate(['5件','5.0 件','5.00件'])}
        comparable=plan_import.canonical_lines(docs['0']['lines'])
        history=[(Record(name='P0',plan_date=day),comparable,'other')]
        with patch.object(plan_import,'plan_history',return_value=history), \
             patch.object(plan_import,'take',side_effect=lambda kind,key:docs[key]), \
             patch.object(plan_import,'token',side_effect=lambda kind,payload:payload['data']), \
             patch.object(plan_import,'save_plan',side_effect=lambda d:{'plan':d['no']}) as save:
            result=plan_import.preview_import(upload(1))
            self.assertIn('P0',''.join(result['warnings']))
            self.assertEqual('P1',plan_import.run_import(result['ticket'])['plan'])
            save.reset_mock()
            self.assertEqual('P0',plan_import.preview_import(upload(0))['exists'])
            batch=plan_import.batch_import([upload(1),upload(2)])
            self.assertEqual(2,batch['count'])
            self.assertIn('P2',''.join(batch['warnings']))
            self.assertEqual(['P1','P2'],plan_import.batch_import(batch['ticket'],True)['plans'])
            save.reset_mock()
            history.append((Record(name='LATER',plan_date=day),comparable,'other'))
            for fn in (lambda:plan_import.run_import(result['ticket']),
                       lambda:plan_import.batch_import(batch['ticket'],True)):
                with self.assertRaises(ValueError):
                    fn()
            save.assert_not_called()
            history.append((Record(name='SAME-FILE',plan_date=day),comparable,hashlib.sha256(b'1').hexdigest()))
            self.assertEqual('SAME-FILE',plan_import.preview_import(upload(1))['exists'])
            history.clear()
            docs['2']['file']=docs['1']['file']
            self.assertNotIn('ticket',plan_import.batch_import([upload(1),upload(2)]))

    def test_batch_versions(self):
        docs={}
        rows=[]
        for j,no in enumerate(['PLAN-1','PLAN-1','PLAN-2']):
            key=str(j)
            rows.append(dict(key=key,no=no,date='2026-01-01',src='样例',confirmed=True))
            docs[key]=dict(no=no,date='2026-01-01',fileno='',fileday='',sheet='计划',
                lines=[dict(n=1,name='模拟件'+key)],pending=[],file=key.encode(),filename=key+'.xlsx')
        with patch.object(plan_import,'plan_history',return_value=[]), \
             patch.object(plan_import,'take',side_effect=lambda kind,key:docs[key]), \
             patch.object(plan_import,'token',return_value='preview') as make, \
             patch.object(plan_import,'save_plan') as save:
            result=agent.batch_import(rows)
            self.assertEqual(result['count'],1)
            self.assertEqual([x['no'] for x in make.call_args.args[1]['data']],['PLAN-2'])
            with self.assertRaises(ValueError):
                agent.batch_import(rows,commit=True)
            save.assert_not_called()


class LedgerFlow(unittest.TestCase):
    """Run the real allocation and generation logic with in-memory persistence."""
    def setUp(self):
        from contextlib import ExitStack
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.row=sample()
        plan=Record(name='DEMO',items=[self.row],plan_date='2026-01-01',origin_label='样例',
                    check_note='')
        ex=Record(schema=lambda: [],prepare=Mock(return_value=[]),
                  apply_prepared=Mock(return_value=([],{})),bind=Mock())
        stack.enter_context(patch.dict(sys.modules,{'senyuan':Record(extra_fields=ex),'senyuan.sourcing':sourcing}))
        def replace(target,name,**kwargs):
            return stack.enter_context(patch.object(target,name,create=True,**kwargs))
        replace(frappe,'db',exists=Mock(return_value=True))
        replace(ledger,'check')
        replace(ledger,'ensure_read')
        replace(ledger,'allocations',return_value={})
        replace(ledger.a,'locked',return_value=plan)
        replace(ledger.a,'fields',return_value=dict(n=1,name='测试件',qty='5件'))
        replace(ledger,'start_ledger',side_effect=[Record(name='DEMO-A'),Record(name='DEMO-B')])
        replace(ledger,'supplier',side_effect=lambda s:s)
        self.saved=replace(ledger,'save')
        self.verified=replace(sourcing,'verify',return_value=({'1':'样例甲'},{}))
        self.part=dict(rev=ledger.balance(self.row,{})['allocRev'],
                       rows=[dict(vendor='样例甲',qty='2'),dict(vendor='样例乙',qty='3')])
        self.data=dict(no='DEMO',numbers=[1],rev='r',parts={'1':self.part})

    def test_split_preview_and_commit(self):
        preview,ids=ledger.generate(self.data)
        self.assertFalse(ids)
        self.saved.assert_not_called()
        committed,ids=ledger.generate(self.data,write=True)
        self.assertEqual(committed,preview)
        self.assertEqual(ids,['DEMO-A','DEMO-B'])
        docs=[call.args[0] for call in self.saved.call_args_list]
        self.assertEqual([(d.supplier,d.purchased_qty) for d in docs],[('样例甲',2),('样例乙',3)])
        self.assertEqual([d.sy_parent_line for d in docs],['ROW','ROW'])
        self.assertEqual([d.source_line for d in docs],['ROW',None])

    def test_stale_allocation_rejected(self):
        self.part['rev']='old'
        with self.assertRaises(ValueError):
            ledger.generate(self.data,write=True)
        self.saved.assert_not_called()

    def test_excess_quantity_needs_explicit_confirmation(self):
        self.part.update(reason='测试超量')
        self.part['rows'][0]['qty']='4'
        with self.assertRaises(ValueError):
            ledger.generate(self.data,write=True)
        self.saved.assert_not_called()
        self.part['over']=True
        self.assertEqual(len(ledger.generate(self.data,write=True)[1]),2)

    def test_link_existing_keeps_original_record(self):
        prior=sample(name='EXISTING',purchased_qty=5)
        self.verified.return_value=({}, {'1':prior})
        self.part.pop('rows')
        with patch.object(ledger,'phase',return_value=prior.ledger_status):
            ledger.generate(self.data)
            self.assertFalse(prior.plan)
            self.saved.assert_not_called()
            _,ids=ledger.generate(self.data,write=True)
        self.assertEqual(ids,['EXISTING'])
        self.assertEqual((prior.plan,prior.source_line),('DEMO','ROW'))
        self.assertEqual(self.saved.call_count,1)


class DialogBatch(unittest.TestCase):
    def setUp(self):
        def require(ok, message):
            if not ok:
                raise ValueError(message)

        self.prepare = Mock(return_value={"ticket": "inner"})
        self.commit = Mock(return_value={"ids": ["first", "second"]})
        self.saved = {}
        fields = [dict(key="transport", label="运输方式", edit=True, required=True, type="Data")]
        stub = patch.multiple(
            dialog, a=Record(require=require), ex=Record(schema=lambda: fields, parse=Mock()),
            sy_prepare=self.prepare, sy_confirm=self.commit,
            sy_token=lambda kind, item: self.saved.update(item) or "ticket",
            sy_take=lambda *args: self.saved,
            cache_name=lambda *args: "local", frappe=Record(db=Record(after_commit=Mock())),
        )
        stub.start()
        self.addCleanup(stub.stop)
        self.data = dict(kind="generate", batches=[
            dict(no="first", numbers=[1], links={"1": {"id": "linked"}}, parts={"1": {}}),
            dict(no="second", numbers=[1], parts={"1": {"extension": {"transport": "自提"}}}),
        ])

    def test_validate_every_plan_before_preview(self):
        self.data["batches"][1]["parts"]["1"] = {}
        with self.assertRaisesRegex(ValueError, "运输方式"):
            dialog.issue(self.data, "original")
        self.prepare.assert_not_called()
        self.commit.assert_not_called()

    def test_one_ticket_one_thread(self):
        ticket = dialog.issue(self.data, "original")
        self.prepare.assert_called_once_with(self.data)
        self.commit.assert_not_called()
        with self.assertRaises(ValueError):
            dialog.approve(ticket, "different")
        self.commit.assert_not_called()
        receipt = dialog.approve(ticket, "original")
        self.commit.assert_called_once_with("inner")
        self.assertEqual(receipt["plans"], ["first", "second"])
        self.assertEqual(receipt["links"], 1)
        self.assertEqual(len(receipt["ids"]), 2)

    def test_old_ticket_cannot_be_relabelled_with_current_version(self):
        ticket = dialog.issue(dict(self.data, draftVersion='earlier'), "original")
        with self.assertRaisesRegex(ValueError, "失效"):
            dialog.approve(dict(ticket, draftVersion='latest'), "original")
        self.commit.assert_not_called()

    def test_limit_plans(self):
        for batches in [[], self.data["batches"] * 6]:
            with self.assertRaises(ValueError):
                dialog.issue({"kind": "generate", "batches": batches}, "original")
        self.prepare.assert_not_called()


class DialogDraftTests(unittest.TestCase):
    def setUp(self):
        self.mod = dialog.dialog_drafts
        self.store = {}
        self.issue = Mock(return_value={"ticket": "ticket"})
        self.approve = Mock(return_value={"kind": "import", "plan": "original", "turn": "run-4", "ids": []})

        def store(key, snapshot):
            version = str(1 + int(self.store.get(key, ("0", None))[0]))
            self.store[key] = version, snapshot
            return version

        for stub in [
            patch.object(self.mod, "_key", side_effect=lambda t: t),
            patch.object(self.mod, "_get", side_effect=lambda key, **kw: self.store.get(key, ("0", None))),
            patch.object(self.mod, "_save", side_effect=store),
            patch.object(self.mod, "frappe", Record(db=Mock(), session=Record(user="a"), has_permission=lambda *a, **k: True)),
        ]:
            stub.start()
            self.addCleanup(stub.stop)

    def dispatch(self, action, v="0", thread="one", **data):
        return self.mod.dispatch(action, thread, dict(data, draftVersion=v), self.issue, self.approve)

    def test_cancel_does_not_reopen_an_old_version(self):
        self.dispatch("draft_save", snapshot={"stage": "import", "files": [{"name": "a.xlsx", "size": 12}]})
        self.assertIsNone(self.dispatch("draft_read", thread="two")["snapshot"])
        self.dispatch("draft_save", "1", snapshot={"stage": "idle", "turn": "run-1"})
        for action in ("draft_save", "preview", "approve"):
            self.assertEqual(self.dispatch(action, "1"), {"outdated": True})
        self.assertEqual(self.dispatch("approve", "2"), {"outdated": True})
        self.assertEqual(self.dispatch("draft_read")["snapshot"], {"stage": "idle", "turn": "run-1"})
        self.issue.assert_not_called()
        self.approve.assert_not_called()

    def test_import_restores_metadata_but_never_authority_or_bytes(self):
        f = dict(name="a.xlsx", size=12, sheet="计划", path="input/a.xlsx", skip=True,
                 meta={"no": "YY-1", "date": "2026-12-01", "src": "液压"}, ack=True, filedata="unused")
        self.dispatch("draft_save", snapshot=dict(stage="import", turn="run-4", files=[f], ticket="unused"))
        result = self.dispatch("draft_read")["snapshot"]
        self.assertEqual(result["files"][0]["meta"], f["meta"])
        self.assertTrue(result["files"][0]["skip"])
        self.assertNotIn("ticket", result)
        self.assertNotIn("ack", result["files"][0])
        self.assertNotIn("filedata", result["files"][0])
        receipt = self.dispatch("approve", "1")
        self.assertEqual(receipt["draftVersion"], "2")
        self.assertEqual(self.dispatch("draft_read")["snapshot"]["stage"], "done")
        self.assertEqual(self.dispatch("approve", "1"), {"outdated": True})
        self.approve.assert_called_once()

    def test_preview_must_match_the_actual_saved_selection(self):
        row = {"vendor": "模拟厂", "qty": "5"}
        line = dict(n="1", rev="a", rows=[row], selected=True, link="")
        body = dict(stage="review", plans=[dict(no="P", rev="r", lines=[line])])
        batch = dict(no="P", rev="r", numbers=[1], parts={"1": dict(rev="a", rows=[row])})
        self.assertTrue(self.mod._matches(body, dict(kind="generate", batches=[batch])))
        for changed in ({"numbers": [1, 2]}, {"rev": "old"}, {"parts": {"1": dict(rev="a", rows=[])}}):
            self.assertFalse(self.mod._matches(body, dict(kind="generate", batches=[dict(batch, **changed)])))
        self.store["one"] = ("1", dict(body, blocked=True))
        self.assertEqual(self.dispatch("preview", "1", kind="generate", batches=[batch]), {"outdated": True})
        self.issue.assert_not_called()


if __name__=='__main__':
    unittest.main()

