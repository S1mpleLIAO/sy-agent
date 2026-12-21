"""Offline tests. Never connect to a real site or write to its configuration."""
from argparse import Namespace
from copy import deepcopy
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import agent_remote as remote
import agent_snapshot as snap
import agent_sync as sync
import installer
import provision


def profile():
    options=dict(agent_type='custom',agent_mode='smart-reasoning',kb_selection_mode='none',
                 skills_selection_mode='selected',mcp_selection_mode='selected',temperature=0)
    meta=dict(schema=1,name='示例',description='说明',model='sample',settings=options,
              installed={'demo':True},skills=['demo'])
    rules={k:dict(enabled=True,risk='write' if k in snap.WRITES else 'read',
                  require_approval=k in snap.WRITES) for k in snap.TOOLS}
    mcp=dict(name='采购',description='',enabled=True,usage_instructions='说明',advanced_config={'timeout':30})
    return {'agent.json':snap.encode(meta),'prompt.md':'测试提示',
            'approvals.json':snap.encode(rules),'mcp.json':snap.encode(mcp),
            'skills/demo/SKILL.md':'---\nname: demo\ndescription: 示例\n---\n模拟技能\n',
            'skills/demo/references/note.md':'说明'}


class Workspace:
    refs=('agents/new-agent','mcp-services/new-service','new-sandbox')
    sandbox='sandbox-configs/new-sandbox/skills'

    def __init__(self,files):
        self.writes=[]
        self.artifacts={}
        self.catalog={}
        self.installed={}
        self.model='sample'
        _,mcp,self.policy=snap.parse(files)
        self.svc=dict(mcp,tenant_id=10000,id='new-service',url=snap.MCP,
                      transport_type='http-streamable',auth_config=dict(auth_type='oauth',client_id='omit-me'))
        self.agent=None

    def request(self,path,body=None,method=None,**kw):
        a,m,s=self.refs
        if body is not None or 'files' in kw or method:
            self.writes.append((path,body,method))
            if path=='agents':
                self.agent=dict(deepcopy(body),id='new-agent',tenant_id=10000,is_builtin=False)
                return deepcopy(self.agent)
            if path==a and method=='PATCH':
                for k,v in body.items():
                    (self.agent if k in ('name','description') else self.agent['config'])[k]=v
                return {}
            if path==m and method=='PUT':
                self.svc.update(body)
                return {}
            if path.startswith(m+'/tool-approvals/') and method=='PUT':
                self.policy[path.split('/')[-1]]=body
                return {}
            if path=='skills/catalog':
                name,data,_=kw['files']['file']
                name=name[:-4]
                with zipfile.ZipFile(io.BytesIO(data)) as stream:
                    package={k:stream.read(k).decode() for k in stream.namelist()}
                self.artifacts[name]=package
                self.catalog[name]=dict(id=name,name=name,bundle_sha256=snap.digest(package))
                return {}
            if path.endswith('/install'):
                assert body['sandbox_config_ids']==[s]
                key=path.split('/')[-2]
                self.installed[key]=dict(self.catalog[key],status='ready',enabled=True)
                return {'installs':[key]}
            if path.startswith(self.sandbox+'/') and method=='PATCH':
                self.installed[path.split('/')[-1]].update(body)
                return {}
            raise AssertionError(path)
        if path==a:return deepcopy(self.agent)
        if path==m:return deepcopy(self.svc)
        if path=='models':return [dict(id='new-model',name=self.model,type='KnowledgeQA')]
        if path==m+'/tool-approvals':
            return [dict(tool_name=n,**r) for n,r in self.policy.items()]
        if path==self.sandbox:return deepcopy(list(self.installed.values()))
        if path=='skills/catalog':return deepcopy(list(self.catalog.values()))
        if path.startswith('skills/catalog/'):
            files=self.artifacts[path.split('/')[2]]
            if path.endswith('/files'):
                return [dict(path=k,size=len(v.encode())) for k,v in files.items()]
            if path.endswith('/files/content'):
                key=kw['params']['path']
                return dict(path=key,content=files[key],encoding='utf-8')
        raise AssertionError(path)


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.profile=self.folder/'project'/'procurement'
        self.state=self.folder/'state'
        self.files=profile()

    def sync(self,files,accept=False):
        return sync.synchronize(files,accept,self.profile,self.state)

    def site(self):
        wk=Workspace(self.files)
        remote.install(wk,wk.refs[2],self.files)
        wk.request('agents',remote.desired_agent(self.files,'new-model','new-service','new-sandbox'))
        wk.writes.clear()
        return wk

    def test_sync_conflict_and_resolution(self):
        self.sync(self.files)
        self.assertEqual(self.sync(self.files),[])
        newer={**self.files,'prompt.md':'后台修改'}
        self.assertEqual(self.sync(newer),['prompt.md'])
        custom={**self.files,'prompt.md':'手工修改'}
        snap.publish(self.profile,custom)
        with self.assertRaisesRegex(ValueError,'独立改动'):
            self.sync(newer)
        self.assertEqual(snap.read(self.profile),custom)
        self.sync(newer,True)
        self.assertEqual(snap.read(self.profile),newer)
        for entry in [self.files,custom,newer]:
            self.assertEqual(snap.read(self.state/'history'/snap.digest(entry)),entry)

    def test_failed_export_keeps_current_files(self):
        self.sync(self.files)
        new={**self.files,'prompt.md':'new'}
        with patch.object(snap,'save',side_effect=OSError('full')), self.assertRaises(OSError):
            self.sync(new)
        self.assertEqual(snap.read(self.profile),self.files)
        self.assertEqual(sync.last_id(self.state),snap.digest(self.files))

    def test_history_limit_and_validation(self):
        for i in range(23):
            last=snap.keep({**self.files,'prompt.md':str(i)},self.state)
        self.assertEqual(len(list((self.state/'history').iterdir())),20)
        with patch.object(sync,'STATE',self.state):
            self.assertEqual(sync.historical(last[:12])['prompt.md'],'22')
            (self.state/'history'/last/'prompt.md').write_text('changed')
            with self.assertRaisesRegex(ValueError,'校验失败'):
                sync.historical(last[:12])

    def test_rejects_secret_or_unsafe_paths(self):
        for path in ('../bad.md','x/../../bad.md','/abc.md','private.key','config.json','a.exe','.env'):
            with self.subTest(path=path),self.assertRaises(ValueError):
                snap.skill_path('demo',path)
        for value in ['Bearer '+'q'*32,'ghp_'+'b'*36,'api_key'+'=abcdef1234','demo@example.invalid']:
            with self.assertRaisesRegex(ValueError,'敏感'):
                snap.parse({**self.files,'prompt.md':value})
        self.sync(self.files)
        (self.profile/'extra').symlink_to(self.profile/'prompt.md')
        with self.assertRaisesRegex(ValueError,'软链接'):
            snap.read(self.profile)

    def test_write_approval_must_remain(self):
        for tool in ('confirm_import','confirm_ledger'):
            rules=snap.parse(self.files)[2]
            rules[tool]['require_approval']=False
            with self.assertRaisesRegex(ValueError,'审批'):
                snap.parse({**self.files,'approvals.json':snap.encode(rules)})

    def test_export_read_only_no_ids_and_skill_content_version(self):
        wk=self.site()
        self.assertEqual(remote.capture(wk,wk.refs),self.files)
        self.assertEqual(wk.writes,[])
        wk.catalog['demo']['bundle_sha256']='other'
        with self.assertRaisesRegex(ValueError,'版本不一致'):
            remote.capture(wk,wk.refs)

    def test_detect_concurrent_edit(self):
        wk=self.site()
        orig=remote.package_files
        def edited(*args):
            wk.agent['description']='changed during read'
            return orig(*args)
        with patch.object(remote,'package_files',side_effect=edited), self.assertRaisesRegex(ValueError,'读取时'):
            remote.capture(wk,wk.refs)

    def test_unknown_service_is_not_exported(self):
        wk=self.site()
        wk.agent['config']['mcp_services'].append('other')
        with self.assertRaisesRegex(ValueError,'其他 MCP'):
            remote.capture(wk,wk.refs)
        self.assertFalse(wk.writes)

    def test_restore_prompt_skill_service_and_policy(self):
        wk=self.site()
        _,mcp,policy=snap.parse(self.files)
        mcp['usage_instructions']='更新'
        policy['preview_import']['enabled']=False
        target={**self.files,'prompt.md':'新的指导语','mcp.json':snap.encode(mcp),
                'approvals.json':snap.encode(policy),'skills/demo/references/note.md':'新版本'}
        remote.restore(wk,wk.refs,target,self.files)
        self.assertEqual(remote.capture(wk,wk.refs),target)
        self.assertEqual(wk.svc['auth_config']['client_id'],'omit-me')
        self.assertEqual(wk.writes[-1],(wk.refs[0],{'system_prompt':'新的指导语'},'PATCH'))
        wk.writes.clear()
        remote.restore(wk,wk.refs,target,target)
        self.assertEqual(wk.writes,[])

    def test_preview_and_stale_confirmation_cannot_write(self):
        wk=self.site()
        args=Namespace(action='agent-import',apply=False,expect=None,from_history=None)
        with patch.object(sync,'api_client',return_value=wk),patch.object(remote,'bindings',return_value=wk.refs), \
             patch.object(sync,'read',return_value={**self.files,'prompt.md':'different'}),patch('builtins.print'):
            sync.run(args)
            args.apply=True
            args.expect='old'
            with self.assertRaisesRegex(ValueError,'重新预览'):
                sync.run(args)
        self.assertEqual(wk.writes,[])

    def test_new_site_bootstrap_maps_ids_and_verifies_content(self):
        for choice in ('auto','override'):
            with self.subTest(model=choice):
                root=self.folder/choice
                admin=root/'admin'
                wk=Workspace(self.files)
                def models(api,env):
                    wk.model=env['SY_MODEL']
                    snap.save(admin/'KnowledgeQA','new-model')
                snap.save(admin/'sandbox-id','new-sandbox')
                with patch.object(provision,'ADMIN',admin),patch.object(provision.wk,'WK',root), \
                     patch.object(provision,'models',side_effect=models), \
                     patch.object(provision,'connect',return_value='new-service'), \
                     patch.object(sync,'synchronize') as exported:
                    provision.bootstrap_agent(wk,{'SY_MODEL':choice},{},self.files)
                    self.assertEqual(wk.model,'sample' if choice=='auto' else choice)
                    self.assertEqual(wk.agent['config']['model_id'],'new-model')
                    self.assertEqual(wk.agent['config']['mcp_services'],['new-service'])
                    self.assertEqual(wk.agent['config']['sandbox_config_id'],'new-sandbox')
                    self.assertEqual((admin/'agent').read_text(),'new-agent')
                    exported.assert_called_once_with(remote.capture(wk,wk.refs),accept=True)

    def test_existing_site_and_disabled_timer(self):
        with patch.object(installer,'info',return_value={'ready':True}),patch.object(snap,'read') as read:
            installer.ensure(self.folder)
            read.assert_not_called()
        snap.save(self.state/'timer-mode','off')
        with patch.object(sync,'STATE',self.state),patch.object(sync,'enable_timer') as enable:
            sync.on_start()
            enable.assert_not_called()

    def test_failed_restore_blocks_automatic_export_and_retains_both_versions(self):
        wk=self.site()
        local={**self.files,'prompt.md':'old release'}
        self.sync(local)
        expect=snap.digest(self.files)[:16]+'-'+snap.digest(local)[:16]
        args=Namespace(action='agent-import',apply=True,expect=expect,from_history=None)
        with patch.object(sync,'api_client',return_value=wk),patch.object(remote,'bindings',return_value=wk.refs), \
             patch.object(sync,'read',side_effect=lambda folder=self.profile:snap.read(folder)),patch.object(sync,'HOME',self.folder), \
             patch.object(sync,'STATE',self.state),patch.object(sync,'info',return_value=dict(ready=True)), \
             patch.object(sync,'keep',side_effect=lambda f:snap.keep(f,self.state)), \
             patch.object(remote,'restore',side_effect=ValueError('模拟中途失败')),patch('builtins.print'):
            with self.assertRaisesRegex(SystemExit,'中途失败'):
                sync.execute(args)
            self.assertTrue((self.state/'restore-pending').exists())
            for version in (local,self.files):
                self.assertEqual(sync.historical(snap.digest(version)),version)
            with self.assertRaisesRegex(SystemExit,'上次恢复未完成'):
                sync.execute(Namespace(action='agent-sync',timer=True))
            self.assertEqual(snap.read(self.profile),local)
            self.assertEqual(wk.writes,[])

    def test_new_site_does_not_export_if_readback_differs(self):
        wk=Workspace(self.files)
        admin=self.folder/'admin'
        snap.save(admin/'KnowledgeQA','new-model')
        snap.save(admin/'sandbox-id','new-sandbox')
        with patch.object(provision,'ADMIN',admin),patch.object(provision.wk,'WK',self.folder), \
             patch.object(provision,'models'),patch.object(provision,'connect',return_value='new-service'), \
             patch.object(provision,'capture',return_value={**self.files,'prompt.md':'unexpected'}), \
             patch.object(sync,'synchronize') as exported:
            with self.assertRaisesRegex(ValueError,'不符'):
                provision.bootstrap_agent(wk,{'SY_MODEL':'auto'},{},self.files)
            exported.assert_not_called()
