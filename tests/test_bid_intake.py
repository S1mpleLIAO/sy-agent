"""Offline contracts. No intranet credentials, files or external inference."""
from pathlib import Path
import io
import sys
import unittest
import zipfile

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'scripts'),str(root/'extensions/weknora/bids')]
from insights import analyse, key, variants
from lookup import group_graph,wiki_results
from prepare import digest_json,inspect,reviewed,sensitive
from pipeline import previous,version_for
from native import topics


def word(extra=None, extra_lines=(), chapter="1 技术方案"):
    stream=io.BytesIO()
    ns='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    lines=['项目名称：集群服务验证项目','采购编号：ABC-100',chapter,'1.1 系统集成',
           '1.1.1 安装调试','联系人：王小明','由王小明负责安装。','负责人：李小花',
           '电话：13800000000','GPU 服务器布线','安装 IB 网络',*extra_lines,'1.2 证件复印件','不可发送的资料']
    with zipfile.ZipFile(stream,'w') as z:
        z.writestr('word/document.xml','<w:document xmlns:w="'+ns+'"><w:body>'+
                   ''.join('<w:p><w:r><w:t>'+s+'</w:t></w:r></w:p>' for s in lines)+
                   '<w:sectPr/></w:body></w:document>')
        z.writestr('word/styles.xml','<w:styles xmlns:w="'+ns+'"/>')
        z.writestr('word/media/fake.png',b'not available to models')
        if extra:z.writestr(extra,b'blocked')
    return stream


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.preview=inspect(word())
        self.edit=dict(revision=digest_json(self.preview),title=self.preview['title'],code='ABC-100',
            sections=[dict(no='1.1',mode='technical',omit=[2]),dict(no='1.2',mode='outline')])

    def test_private_and_omitted_not_sent(self):
        self.assertEqual(self.preview['code'],'ABC-100')
        result=str(reviewed(self.preview,self.edit))
        self.assertIn('服务器布线',result)
        for phrase in ['不可发送的资料','王小明','李小花','13800000000','安装 IB 网络','fake.png']:
            self.assertNotIn(phrase,result)

    def test_cannot_force_restricted_body(self):
        self.edit['sections'][1]['mode']='technical'
        with self.assertRaises(ValueError):reviewed(self.preview,self.edit)

    def test_cannot_replace_content_or_use_stale_review(self):
        self.edit['sections'][0]['units']=['伪造材料']
        self.assertNotIn('伪造材料',str(reviewed(self.preview,self.edit)))
        self.edit['revision']='old'
        with self.assertRaises(ValueError):reviewed(self.preview,self.edit)

    def test_invalid_uploads(self):
        for part in ['../file.xml','word/vbaProject.bin','word/embeddings/oleObject1.bin']:
            with self.assertRaises(ValueError):inspect(word(part))

    def test_restricted_parent_covers_all_children(self):
        lines=['1.1.2 人员名单','1.1.2.1 分组安排','内部成员甲',
               '1.1.3 现场交付','验收安排']
        preview=inspect(word(extra_lines=lines))
        self.assertNotIn('内部成员甲',str(preview))
        self.assertIn('验收安排',str(preview))
        locked=inspect(word(chapter='1 人员名单'))
        self.assertTrue(locked['sections'][0]['locked'])
        self.assertFalse(locked['sections'][0]['units'])

    def test_structural_number_is_not_an_ip(self):
        from prepare import unsafe_unit
        section=dict(no='4.3.2.5',text='4.3.2.5 安装调试',level=4)
        self.assertFalse(unsafe_unit(section))
        self.assertTrue(unsafe_unit(dict(section,text='4.3.2.5 地址 192.0.2.1')))
        self.assertTrue(unsafe_unit(dict(no='4.3.2.5',text='4.3.2.5 安装调试')))
        self.assertTrue(unsafe_unit(dict(section,text='192.0.2.1 网络调试')))

    def test_split_sensitive_and_price(self):
        for s in ['13 800 000 000','联系 人：某某','总价 1000 元','xxx@example.org','签 章']:
            self.assertTrue(sensitive(s))


class Normalization(unittest.TestCase):
    def test_exact_aliases_and_model_guards(self):
        for a,b in [('IB','InfiniBand'),('k8s','Kubernetes'),('CX-7','ConnectX-7'),
                    ('QM9790 交换机','qm9790交换机')]:
            self.assertEqual(key(a),key(b))
        for a,b in [('QM9790','MQM9700-NS2R'),('2小时到场','2小时修复'),('H200','H100'),
                    ('IB','IPv6'),('400G','200G'),('GPU','GPU服务器'),('CX-70','ConnectX-70')]:
            self.assertNotEqual(key(a),key(b))
        self.assertIn('K8s',variants('Kubernetes'))

    def test_only_grounded_terms_and_tags(self):
        def model(units,labels):
            return {'topics':[['安装调试','IPMI配置'],['软件验证','软件安装']],
                    'terms':{'0-0':['IPMI','H100','虚构术语'],'1-0':['多余']},'summary':'测试'}
        result=analyse([dict(no='4.3.2.5',text='IPMI配置')],[],model)
        self.assertEqual(result['terms'],{'4.3.2.5':['IPMI']})
        self.assertEqual(result['tags'],['安装调试'])

    def test_group_preserves_sources_dedupes_repeated_probes(self):
        data=dict(entities=[dict(id='a',name='IB 网络',knowledge_id='A'),
                            dict(id='b',name='InfiniBand网络',knowledge_id='B'),
                            dict(id='c',name='IB网络',knowledge_id='old')])
        r=group_graph([data,data],{'A','B'},'IB')
        self.assertEqual([(s['count'],s['sources']) for s in r],[(2,['A','B'])])

    def test_wiki_cannot_merge_different_models_by_alias(self):
        pages=[dict(title=x,page_type='entity',source_refs=['a'],aliases=['交换机']) for x in ['QM9790','MQM9700-NS2R']]
        self.assertEqual(len(wiki_results(pages,{'a'},'交换机')),2)

    def test_versions_keep_project_boundary(self):
        s={'projects':{'a':dict(version=1,active=False,code='ABC'), 'b':dict(version=2,active=True,code='ABC')}}
        self.assertEqual(version_for(s,'abc'),3)
        self.assertEqual(version_for(s,'abc-2'),1)
        self.assertEqual(previous(s,'ABC')[0][0],'b')

if __name__=='__main__':unittest.main()

