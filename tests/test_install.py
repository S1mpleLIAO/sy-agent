"""Fresh install and reuse guards. No Docker, network, credentials or live site needed."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import images
import installer
import instance
import upstream
import topology


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.temp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env=self.temp/'.env'
        self.base='SY_SERVER_IP=127.0.0.2\nSY_CLIENT_IP=127.0.0.1\nKNOWWORK_ADMIN_EMAIL=admin@example.org\n'
        self.env.write_text(self.base)

    def test_literal_env_and_defaults(self):
        self.env.write_text(self.base+"FRAPPE_ADMIN_PASSWORD='literal$(never_run)#ok'\n")
        parsed=installer.settings(self.env)
        self.assertEqual(parsed['SY_FRAPPE_PORT'],'18384')
        self.assertEqual(parsed['FRAPPE_ADMIN_PASSWORD'],'literal$(never_run)#ok')
        self.assertFalse(parsed['DEEPSEEK_API_KEY'])

    def test_bad_arguments(self):
        for line in ['OTHER=x','SY_SERVER_IP=127.0.0.2','SY_PROJECT=../a','SY_FRAPPE_PORT=18385',
                     'SY_KNOWWORK_PORT=0','SY_PROXY=file:///bin','SY_HOST_SUBNET=127.0.0.0/24']:
            with self.subTest(key=line.partition('=')[0]):
                self.env.write_text(self.base+line+'\n')
                with self.assertRaises(ValueError):
                    installer.settings(self.env)

    def test_refuse_unknown_site(self):
        (self.temp/'site_config.json').write_text('{}')
        with patch.object(installer,'SITE_DIR',self.temp),patch.object(installer,'META',self.temp/'unknown'), \
             patch.object(installer,'info',return_value={}),patch.object(installer,'warm') as warm:
            with self.assertRaisesRegex(ValueError,'已有站点'):
                installer.ensure(self.temp)
            warm.assert_not_called()

    def test_ready_site_cannot_fall_through_to_bootstrap(self):
        with patch.object(installer,'info',return_value={'ready':True}), \
             patch.object(installer,'check_site') as check,patch.object(installer,'private_files') as init:
            installer.ensure(self.temp)
            check.assert_called_once()
            init.assert_not_called()

    def test_fresh_build_before_live_compose_exists(self):
        # Compose is rendered only after images are ready on a new host.
        with patch.object(upstream,'source'),patch.object(upstream,'locks',return_value={'frappe':{'revision':'ref'}}), \
             patch.object(images,'dependency',return_value='repo@sha256:'+'b'*64), \
             patch.object(upstream.subprocess,'run') as build:
            upstream.build_frappe(self.temp)
            cmd=build.call_args.args[0]
            self.assertEqual(cmd[-1],self.temp/'frameworks/frappe')
            self.assertIn(topology.image(),cmd)
            self.assertIn('FRAPPE_REV=ref',cmd)
            self.assertFalse((self.temp/'runtime').exists())

    def test_external_volumes_never_adopt_unrelated_data(self):
        from subprocess import CompletedProcess
        with patch.object(installer.subprocess,'run',return_value=CompletedProcess([],0,b'[{"Labels":{}}]')), \
             patch.object(installer,'run') as create:
            with self.assertRaisesRegex(ValueError,'拒绝接管'):
                installer.resources({'id':'new-owner'})
            create.assert_not_called()

    def test_overlay_contains_all_source_images_and_isolated_names(self):
        with patch.object(instance,'info',return_value={'project':'preview-suite'}):
            result=images.overlay({'server':'example/server:src','host':'example/host:src','web':'example/web:src'})
        for key in ('server','host','web'):
            self.assertIn('example/'+key+':src',result)
        self.assertIn('preview-suite-knowwork_pg-data',result)
        self.assertNotIn('sy-knowwork_pg-data',result)
        self.assertNotIn('/static:',result)

    def test_source_namespace_is_separate_from_private_runtime(self):
        with patch.object(instance,'info',return_value={'project':'sy-agent'}):
            self.assertEqual(instance.names(),('sy-frappe_default','sy-login','sy-knowwork'))
        with patch.object(instance,'info',return_value={'project':'bad/name'}):
            with self.assertRaises(ValueError):instance.command()

    def test_provider_not_registered_without_key(self):
        from provision import models
        from unittest.mock import Mock
        api=Mock()
        models(api,{'DEEPSEEK_API_KEY':''})
        api.assert_not_called()
