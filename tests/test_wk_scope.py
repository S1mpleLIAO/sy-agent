"""WeKnora edits are deltas. Run without Frappe or customer data."""
from pathlib import Path
from copy import deepcopy
import importlib.util
import unittest
ROOT=Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('wk_scope', ROOT / 'apps/procurement/senyuan/wk_scope.py')
scope = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scope)
merge = scope.merge


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.initial=[dict(no='SIM',numbers=[1,2],choices=[dict(n=1,vendor="A"),dict(n=2,vendor="B")])]

    def edit(self,op,**kw):
        return merge(self.initial,[dict(no='SIM',**kw)],op,lambda no:list(range(1,15)))

    def test_missing_and_empty_are_not_all(self):
        for op in ('replace','add','remove','unknown'):
            for args in ({},{'numbers':[]},{'numbers':[True]},{'numbers':[1,1]}):
                with self.assertRaises(ValueError):
                    self.edit(op,**args)
        with self.assertRaises(ValueError):
            self.edit('all',numbers=[])
        self.assertEqual(len(self.edit('all')[0]['numbers']),14)

    def test_vendor_only(self):
        original=deepcopy(self.initial)
        r=self.edit('assign',choices=[dict(n=2,vendor="C")])[0]
        self.assertEqual(r['numbers'],[1,2])
        self.assertEqual([c['vendor'] for c in r['choices']],['A','C'])
        self.assertEqual(self.initial,original)
        with self.assertRaises(ValueError):
            self.edit('assign',choices=[dict(n=3,vendor='D')])
        with self.assertRaises(ValueError):
            self.edit('assign',numbers=[],choices=[dict(n=2,vendor='D')])

    def test_preserves_other_plan_and_split(self):
        self.initial.append(dict(no="SIM2",numbers=[3],choices=[]))
        parts=[dict(vendor='B',qty='5'),dict(vendor='C',qty='7')]
        result=self.edit('assign',choices=[dict(n=2,split=parts)])
        self.assertEqual(result[1],self.initial[1])
        self.assertEqual(result[0]['choices'][1],dict(n=2,split=parts))
        restored=merge(result,[], 'resume',None)
        self.assertEqual(result,restored)
        self.assertIsNot(result,restored)
        with self.assertRaises(ValueError):
            merge([],[], 'resume',None)

    def test_add_remove_and_clear(self):
        self.initial=self.edit('add',numbers=[3])
        self.assertEqual(self.initial[0]['numbers'],[1,2,3])
        self.initial=self.edit('remove',numbers=[2])
        self.assertEqual(self.initial[0]['numbers'],[1,3])
        self.assertEqual(self.initial[0]['choices'],[dict(n=1,vendor='A')])
        self.assertEqual(self.edit('remove',numbers=[1,3]),[])

    def test_supplier_consent_is_not_transferred(self):
        self.initial[0]['add_supplier']=True
        self.assertTrue(self.edit('remove',numbers=[1])[0]['add_supplier'])
        self.assertFalse(self.edit('assign',choices=[dict(n=1,vendor='C')])[0]['add_supplier'])

    def test_ambiguous_or_missing_draft(self):
        with self.assertRaises(ValueError):
            merge([],self.initial,'assign',None)
        with self.assertRaises(ValueError):
            self.edit('assign',choices=[dict(n=1,link='SIM01',vendor='A')])
        with self.assertRaises(ValueError):
            self.edit('replace',numbers=[1],choices=[dict(n=2,vendor='A')])
