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
        self.base='SY_SERVER_IP=127.0.0.2\nSY_CLIENT_IP=127.0.0.1\nWEKNORA_ADMIN_EMAIL=admin@example.org\nDEEPSEEK_API_KEY=test\nSILICONFLOW_API_KEY=test\n'
        self.env.write_text(self.base)

    def test_new_agent_from_versioned_profile(self):
        from agent_remote import desired_agent
        from agent_snapshot import read
        data=read()
        config=desired_agent(data,'fresh-model','fresh-service','fresh-sandbox')['config']
        self.assertEqual(config['system_prompt'],data['prompt.md'])
        self.assertEqual(config['model_id'],'fresh-model')
        self.assertEqual(config['sandbox_config_id'],'fresh-sandbox')

    def test_literal_env_and_defaults(self):
        self.env.write_text(self.base+"FRAPPE_ADMIN_PASSWORD='literal$(never_run)#ok'\n")
        parsed=installer.settings(self.env)
        self.assertEqual(parsed['SY_FRAPPE_PORT'],'18384')
        self.assertEqual(parsed['FRAPPE_ADMIN_PASSWORD'],'literal$(never_run)#ok')
        self.assertTrue(parsed['DEEPSEEK_API_KEY'])

    def test_bad_arguments(self):
        for line in ['OTHER=x','SY_SERVER_IP=127.0.0.2','SY_PROJECT=../a','SY_FRAPPE_PORT=18386',
                     'SY_WEKNORA_PORT=0','SY_PROXY=file:///bin','SY_HOST_SUBNET=127.0.0.0/24']:
            with self.subTest(key=line.partition('=')[0]):
                self.env.write_text(self.base+line+'\n')
                with self.assertRaises(ValueError):
                    installer.settings(self.env)

    def test_refuse_unknown_site(self):
        (self.temp/'site_config.json').write_text('{}')
        with patch.object(installer,'SITE_DIR',self.temp),patch.object(installer,'META',self.temp/'unknown'), \
             patch.object(installer,'info',return_value={}),patch.object(installer,'private_files') as warm:
            with self.assertRaisesRegex(ValueError,'已有站点'):
                installer.ensure(self.temp)
            warm.assert_not_called()

    def test_ready_site_cannot_fall_through_to_bootstrap(self):
        with patch.object(installer,'info',return_value={'ready':True}), \
             patch.object(installer,'private_files') as init:
            installer.ensure(self.temp)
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

    def test_isolated_images_and_compose(self):
        import wk_stack as wk
        with patch.object(instance,'info',return_value={'project':'preview-suite'}):
            self.assertIn('preview-suite-weknora',wk.command())
            for tag in [topology.image(),*wk.tags().values()]:
                self.assertTrue(tag.startswith('preview-suite/'))

    def test_source_namespace_is_separate_from_private_runtime(self):
        with patch.object(instance,'info',return_value={'project':'sy-agent'}):
            self.assertEqual(instance.names(),('sy-frappe_default','sy-login','sy-weknora'))
        with patch.object(instance,'info',return_value={'project':'bad/name'}):
            with self.assertRaises(ValueError):instance.command()

    def test_reject_missing_model_key(self):
        self.env.write_text(self.base.replace('SILICONFLOW_API_KEY=test',''))
        with self.assertRaisesRegex(ValueError,'密钥'):
            installer.settings(self.env)

    def test_fresh_does_not_use_retired_services(self):
        import yaml
        from wk_stack import WK_GROUP
        template=yaml.safe_load((ROOT/'docker/weknora/compose.yaml.in').read_text())
        self.assertEqual(set(template['services']),set(WK_GROUP))
        self.assertFalse(any(s.get('ports') for s in template['services'].values()))
        sockets=[k for k,s in template['services'].items() if '/var/run/docker.sock' in str(s.get('volumes'))]
        self.assertEqual(sockets,['wk-skill-gate'])
        for file in ['.env.example','scripts/installer.py','scripts/site_setup.py','scripts/provision.py','scripts/images.py']:
            self.assertNotIn('knowwork',(ROOT/file).read_text().lower())

    def test_missing_volume_blocks_existing_site(self):
        import wk_stack
        import subprocess
        with patch.object(wk_stack.subprocess,'run',return_value=subprocess.CompletedProcess([],1)):
            with self.assertRaisesRegex(ValueError,'数据卷'):
                wk_stack.require_volumes()

    def test_roles_approvals_and_skills(self):
        import provision
        self.assertEqual({k for k in provision.TOOLS if k.startswith('confirm_')},{'confirm_import','confirm_ledger'})
        files=provision.read()
        agent,_,policy=provision.parse(files)
        self.assertEqual(set(policy),provision.TOOLS)
        for key in agent['installed']:self.assertIn('skills/'+key+'/SKILL.md',files)
        sql=(ROOT/'scripts/wk_views.sql.in').read_text()
        for expr in ["p.resolved_by=p.user_id","p.response->>'approved'='true'","p.request->>'service_id'='{svc}'"]:
            self.assertIn(expr,sql)

    def test_redirect_never_follows_other_origin(self):
        from wk_api import redirect
        from unittest.mock import Mock
        browser=Mock()
        with patch('wk_api.info',return_value={'frappe':'http://a','weknora':'http://b'}):
            with self.assertRaises(ValueError):
                redirect(browser,'http://third.example.org/authorize')
        browser.get.assert_not_called()
