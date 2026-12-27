"""Synthetic numbering, redaction and access tests. No site data or model calls."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from bid_library import ET, W, outline, spans, parse, trim_edges, DOC, xml
import zipfile


def part(tag, inner):
    return parse(f'<w:{tag} xmlns:w="{W[1:-1]}">{inner}</w:{tag}>'.encode())


def para(title, level, auto=False):
    num=f'<w:numPr><w:ilvl w:val="{level-1}"/><w:numId w:val="2"/></w:numPr>' if auto else ''
    return f'<w:p><w:pPr><w:outlineLvl w:val="{level-1}"/>{num}</w:pPr><w:r><w:t>{title}</w:t></w:r></w:p>'


class SectionTest(unittest.TestCase):
    def test_auto_and_nested_table(self):
        nums=part('numbering','<w:abstractNum w:abstractNumId="0">'+''.join(
            f'<w:lvl w:ilvl="{i}"><w:numFmt w:val="decimal"/><w:lvlText w:val="{pattern}"/></w:lvl>'
            for i,pattern in enumerate(['%1.','%1.%2.','%1.%2.%3.']))+
            '</w:abstractNum><w:num w:numId="2"><w:abstractNumId w:val="0"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="4"/></w:lvlOverride></w:num>')
        nested='<w:tbl><w:tr><w:tc>'+para('不应计数',2,True)+'</w:tc></w:tr></w:tbl>'
        doc=part('body',para('技术',1,True)+para('设备',2,True)+nested+para('售后',3,True)+para('其他',2,True))
        items=outline(doc,part('styles',''),nums)
        self.assertEqual([(h.number,end)for h,end in spans(doc,items)],[('4.1',4),('4.1.1',4),('4.2',5)])

    def test_explicit_numbers_and_conflict(self):
        doc=part('body',para('4.3.6.售后',3))
        self.assertEqual(outline(doc,part('styles',''),part('numbering',''))[0].number,'4.3.6')
        link='<w:p><w:hyperlink w:anchor="_Toc9"><w:r><w:t>4.3.5. 售后</w:t></w:r></w:hyperlink></w:p>'
        conflict=part('body',link+para('4.3.6.售后',3).replace('<w:r>','<w:bookmarkStart w:name="_Toc9"/><w:r>'))
        with self.assertRaises(ValueError):
            outline(conflict,part('styles',''),part('numbering',''))

    def test_section_boundaries(self):
        root=part('document','<w:body><w:p><w:r><w:br w:type="page"/><w:t>甲</w:t><w:br w:type="page"/></w:r></w:p><w:p><w:r><w:drawing/></w:r></w:p><w:p/><w:sectPr/></w:body>')
        with tempfile.TemporaryDirectory() as tmp:
            dst=Path(tmp)/'sample.docx'
            with zipfile.ZipFile(dst,'x') as z:z.writestr(DOC,xml(root))
            trim_edges(dst)
            with zipfile.ZipFile(dst) as z:
                doc=parse(z.read(DOC))
                self.assertEqual(len(list(doc.iter(W+'br'))),1)
                self.assertEqual(len(list(doc.iter(W+'drawing'))),1)


class PermissionTest(unittest.TestCase):
    def setUp(self):
        self.portal=Mock(WORKSPACE=123)
        spec=importlib.util.spec_from_file_location('reader',ROOT/'extensions/weknora/bid_reader.py')
        self.r=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'portal':self.portal}):
            spec.loader.exec_module(self.r)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.r.ROOT=Path(tmp.name)
        self.kb='a'*8+'-1111-1111-1111-'+'a'*12
        self.uid=self.kb.replace('a','b')
        self.doc=dict(id=self.uid,knowledge_base_id=self.kb,tenant_id=123,file_hash='x',metadata={'section_id':'a-4.3','source_digest':'v'})
        self.r.native=Mock(return_value=self.doc)
        (self.r.ROOT/'index.json').write_text(json.dumps({'kb':self.kb,'docs':{self.uid:dict(key='a-4.3',title='例',project='示例',hash='x',source='v',items={'4.3':{'info':{}}})}}))

    def call(self, tail):
        return self.r.handle(dict(PATH_INFO=self.r.PREFIX+self.kb+'/'+self.uid+'/'+tail,REQUEST_METHOD='GET'),Mock(),lambda _,status=200:status)

    def test_permissions(self):
        self.portal.authorize.return_value=False
        self.assertEqual(self.call('sections'),403)
        self.r.native.assert_not_called()
        self.portal.authorize.return_value=True
        self.assertEqual(self.call('sections'),200)
        self.assertEqual(self.call('4.2/word'),404)
        self.assertEqual(self.call('../word'),404)
        self.doc['file_hash']='changed'
        self.assertEqual(self.call('sections'),403)


class SectionTreeTest(unittest.TestCase):
    def test_parent_uses_word_order_and_stops_before_peer(self):
        import bid_library as lib
        body=part('body',para('4.3 服务',2)+para('4.3.2 集成',3)+para('4.3.2.5 安装',4)+para('4.3.2.5.1 测试',5)+para('4.3.3 验收',3))
        heads=outline(body,part('styles',''),part('numbering',''))
        items=list(lib.section_tree(body,heads))
        self.assertEqual([(h.number,end,parent) for h,end,parent in items],
                         [('4.3',5,''),('4.3.2',4,'4.3'),('4.3.2.5',4,'4.3.2'),('4.3.2.5.1',4,'4.3.2.5'),('4.3.3',5,'4.3')])

    def test_nonstandard_numbers_require_explicit_review(self):
        import bid_library as lib
        body=part('body',para('4.3 服务',2)+para('4.3.6 售后',3)+para('4.3.6.1.4 计划',4)+para('4.3.6.4.1 硬件',5))
        hs=outline(body,part('styles',''),part('numbering',''))
        with self.assertRaises(ValueError):
            list(lib.section_tree(body,hs))
        approved={'4.3.6.1.4':'4.3.6','4.3.6.4.1':'4.3.6.1.4'}
        self.assertEqual(list(lib.section_tree(body,hs,approved))[-1][-1],'4.3.6.1.4')

    def test_trimming_does_not_drop_explicit_spaces(self):
        doc=part('document','<w:body>'+para('4.2.1.5 标题',4)+'<w:p><w:r><w:t xml:space="preserve">   </w:t></w:r></w:p><w:p/><w:sectPr/></w:body>')
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'sample.docx'
            with zipfile.ZipFile(f,'x') as z:z.writestr(DOC,xml(doc))
            trim_edges(f)
            with zipfile.ZipFile(f) as z:
                self.assertEqual([t.text for t in parse(z.read(DOC)).iter(W+'t')],['4.2.1.5 标题','   '])
