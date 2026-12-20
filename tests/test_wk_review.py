"""Exercise WeKnora review state with a synthetic Frappe cache and a write spy."""
import importlib.util
import sys
import unittest
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch


class Cache(dict):
    def get_value(self, key, **kwargs):
        return deepcopy(self.get(key))

    def set_value(self, key, value, expires_in_sec):
        self[key] = deepcopy(value)

    def delete_value(self, key):
        self.pop(key, None)

    def lock(self, *args, **kwargs):
        return nullcontext()


def require(ok, message):
    if not ok:
        raise ValueError(message)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / 'apps/procurement/senyuan'
        self.f = NS(session=NS(user='first'), local=NS(site='test', response_headers={}),
                    flags=NS(), cache=Cache(), whitelist=lambda **kw: lambda fn: fn)
        self.write = Mock(return_value={'ids': ['SIM-1']})
        common = NS(require=require, PLAN='SY Plan', ensure_read=Mock())
        ns = '_test_wk'
        spec = importlib.util.spec_from_file_location(ns + '.wk_review', root / 'wk_review.py')
        self.m = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {
            'frappe': self.f, ns: NS(__path__=[str(root)], __spec__=None),
            ns + '.access': NS(check=Mock()), ns + '.services': NS(common=common),
            ns + '.services.confirmation': NS(_apply_confirmed=self.write)
        }):
            spec.loader.exec_module(self.m)
        self.plan = dict(no='TEST', numbers=[1, 2], choices=[dict(n=1, vendor='A'), dict(n=2, vendor='B')])

    def preview(self, op='replace', revision=None, session='s1', plans=None):
        def propose(batch):
            rows = [[n] for n in batch['plans'][0]['numbers']]
            return self.m._review('ledger', {'ticket': 'private'}, 'test', ['序号'], rows, [])
        req = dict(_context=dict(session=session, message='m1'), operation=op, revision=revision)
        if op not in ['inspect', 'resume']:
            req['plans'] = plans if plans is not None else [self.plan]
        return self.m.run('preview_ledger', req, None, propose)

    def submit(self, preview, session='s1', message='m1'):
        req = dict(_context=dict(session=session, message=message),
                   ticket=preview['ticket'], review=preview['review'])
        return self.m.run('confirm_ledger', req, None, None)

    def test_full_list_display_and_single_use(self):
        p = self.preview(plans=[dict(no='TEST', numbers=list(range(1, 15)))])
        with self.assertRaises(ValueError):
            self.submit(p)
        detail = self.m.details(p['ticket'])
        self.assertEqual(detail['rows'], [[i] for i in range(1, 15)])
        self.assertNotIn('ticket', detail)
        self.m.displayed(p['ticket'])
        self.assertEqual(self.submit(p)['ids'], ['SIM-1'])
        with self.assertRaises(ValueError):
            self.submit(p)
        self.write.assert_called_once_with('private')
        self.assertEqual(self.preview('inspect')['draft'], [])

    def test_user_thread_message_and_summary_must_match(self):
        p = self.preview()
        self.m.displayed(p['ticket'])
        self.assertEqual(self.preview('inspect', session='s2')['draft'], [])
        with self.assertRaises(ValueError):
            self.submit(p, session='s2')
        with self.assertRaises(ValueError):
            self.submit(p, message='m2')
        with self.assertRaises(ValueError):
            self.submit(dict(p, review='changed'))
        self.f.session.user = 'other'
        self.assertEqual(self.preview('inspect')['draft'], [])
        with self.assertRaises(ValueError):
            self.m.details(p['ticket'])
        with self.assertRaises(ValueError):
            self.submit(p)
        self.write.assert_not_called()

    def test_restore_invalidates_old_tab_and_stale_update(self):
        p = self.preview()
        self.m.displayed(p['ticket'])
        self.f.flags = NS()
        d = self.preview('inspect')
        self.assertEqual(d['draft'][0]['choices'], self.plan['choices'])
        newer = self.preview('resume', d['revision'])
        self.assertEqual(newer['scope'], p['scope'])
        self.assertNotEqual(newer['revision'], p['revision'])
        self.assertTrue(self.preview('remove', p['revision'])['blocked'])
        with self.assertRaises(ValueError):
            self.submit(p)
        self.write.assert_not_called()

    def test_expiry_leaves_draft_only(self):
        p = self.preview()
        self.m.displayed(p['ticket'])
        with patch.object(self.m, 'time', NS(time=lambda: 10**11)):
            with self.assertRaises(ValueError):
                self.submit(p)
            self.assertEqual(self.preview('inspect')['draft'][0]['numbers'], [1, 2])
        self.write.assert_not_called()

    def test_clear_all_prevents_previous_ticket(self):
        p = self.preview()
        self.m.displayed(p['ticket'])
        result = self.preview('remove', p['revision'], plans=[dict(no='TEST', numbers=[1, 2])])
        self.assertTrue(result['blocked'])
        self.assertEqual(self.preview('inspect')['draft'], [])
        with self.assertRaises(ValueError):
            self.submit(p)
        self.write.assert_not_called()
