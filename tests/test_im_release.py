"""Independent release policy and private runtime boundaries for channel plugins."""
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import im_plugins as plugins


class PluginReleaseTests(unittest.TestCase):
    @mock.patch.object(plugins.os, 'chown')
    def test_compose_only_exposes_the_private_bridge(self, chown):
        data = {'services': {'app': {'volumes': ['data-files:/data/files'],
                                     'env_file': ['.env']}}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins.attach(data, root)
            plugins.attach(data, root)
            app, side = data['services']['app'], data['services'][plugins.SERVICE]
            self.assertEqual(sum(':/run/sy-im' in v for v in app['volumes']), 1)
            self.assertFalse(side.get('ports'))
            self.assertNotIn('.env', side.get('env_file', []))
            self.assertNotIn('docker.sock', str(side))
            self.assertNotIn('/data/files',str(side))
            self.assertNotIn('DB_PASSWORD',str(side))
            self.assertIn('ALL', side['cap_drop'])
            self.assertTrue(side['read_only'])
            self.assertEqual(side['user'], '1000:1000')
            for folder in ('sockets', 'state'):
                chown.assert_any_call(root / folder, 1000, 1000)
            chown.assert_any_call(root/'manager.py', 0, 1000)
            self.assertEqual((root/'manager.py').stat().st_mode & 0o777, 0o440)
            self.assertEqual((root/'plugins').stat().st_mode & 0o777, 0o750)
            self.assertEqual((root/'sockets').stat().st_mode & 0o777,0o700)

    @mock.patch.object(plugins.os, 'chown')
    def test_rollback_does_not_reinstall_same_source_on_up(self, chown):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            new, old = "a"*16, "b"*16
            plugins.record(state, old, rolled_back_from=new)
            chown.assert_any_call(state/'desired', 0, 1000)
            self.assertFalse(plugins.needs_release(state, old, new))
            self.assertFalse(plugins.needs_release(state, old, old))
            self.assertTrue(plugins.needs_release(state, old, "c"*16))
            plugins.record(state, old)
            self.assertTrue(plugins.needs_release(state, old, new))
            self.assertEqual((state/'desired').read_text().strip(), old)

    def test_cli_receives_no_unvalidated_path(self):
        import argparse
        parser = argparse.ArgumentParser(exit_on_error=False)
        plugins.register(parser.add_subparsers(dest='action'))
        args = parser.parse_args(['plugin','reload','dingtalk'])
        self.assertEqual(args.channel,'dingtalk')
        self.assertEqual(parser.parse_args(['plugin','status']).channel,'dingtalk')
        import contextlib,io
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parser.parse_args(['plugin','reload','../app'])
