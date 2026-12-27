"""Offline synthetic fixtures. No account, model or real tender required."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'agents/tender/skills/sy-tender-review/scripts'))
from extract import pages, receipt, sections, selection
from report import export, indices
from run import build_export_name, clean_project_name, run, sanitize_part
from word import Word, W, parse


def para(s):
    return '<w:p><w:r><w:t>'+escape(s)+'</w:t></w:r></w:p>'


class TenderTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.input = self.root/'input'
        self.input.mkdir()
        self.output = self.root/'output'

    def sample(self, *markup):
        doc = self.input/'sample.docx'
        xml = ('<w:document xmlns:w="'+W[1:-1]+'"><w:body>'+''.join(markup)
               +'<w:sectPr><w:pgSz w:w="12000"/></w:sectPr></w:body></w:document>')
        with ZipFile(doc,'w') as z:
            z.writestr('word/document.xml',xml)
            z.writestr('word/media/image1.png',b'fixture-image')
            z.writestr('word/styles.xml',f'<w:styles xmlns:w="{W[1:-1]}"/>')
        return Word(doc)

    def cli(self,*args):
        buf = StringIO()
        with patch.dict(os.environ,WEKNORA_SKILL_INPUT_DIR=str(self.input),
                        WEKNORA_SKILL_OUTPUT_DIR=str(self.output)),patch.object(sys,'argv',['run.py',*args]),redirect_stdout(buf):
            run()
        return buf.getvalue()

    def test_export_name_full(self):
        self.assertEqual(
            build_export_name('DEMO/001','示例园区（三期）设备采购项目','x.docx'),
            'DEMO-001-示例园区（三期）设备采购项目-招标原文节选.docx')

    def test_export_name_without_number(self):
        self.assertEqual(
            build_export_name(None,'示例设备租赁项目','x.docx'),
            '示例设备租赁项目-招标原文节选.docx')

    def test_export_name_cleans_original_fallback(self):
        self.assertEqual(
            build_export_name(None,None,'6.招标文件-示例园区（东区）设备租赁项目定稿(1).docx'),
            '示例园区（东区）设备租赁项目-招标原文节选.docx')

    def test_sanitize_part(self):
        self.assertEqual(sanitize_part('TEST/01:A'), 'TEST-01-A')

    def test_unrelated_title_keeps_whole_span(self):
        d = self.sample(*map(para,['封面','第一篇 甲','7.2 未知名称','7.2.1 前文','□ 选项','√ 另项',
                                  '一、表内说明','7.3 其它','第二篇 乙','正文']))
        ss = sections(d)
        keep = [i for i,s in enumerate(ss) if d.text[s.start]=='7.2 未知名称']
        self.assertEqual(indices(ss,keep),list(range(1,7)))
        self.assertEqual(indices(ss,list(range(len(ss)))),list(range(10)))
        self.assertEqual(indices(ss,[0]),[0])

    def test_parent_includes_unnumbered_preamble_not_siblings(self):
        d = self.sample(*map(para,['封面','第一部分 甲','前言及条件','1.1 乙','附带条件','1.2 丙','续段']))
        self.assertEqual(indices(sections(d),[3]),[1,2,5,6])

    def test_enumeration_and_inline_subpoints(self):
        d = self.sample(*map(para,['第十章 验收','一、甲','2.1 注释','2.2 小节','二、乙','☐ 原选项']))
        self.assertEqual([s.start for s in sections(d)],[0,1,4])

    def test_full_table_resources_and_layout(self):
        table = '<w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>'+para('表格原文')+'</w:tc></w:tr></w:tbl>'
        br = '<w:p><w:pPr><w:sectPr><w:pgSz w:w="9999"/></w:sectPr></w:pPr></w:p>'
        d = self.sample(para('第一章 甲'),para('1.1 一'),table,
                        '<w:p><w:r><w:drawing/></w:r></w:p>',para('1.2 二'),br,para('第二章 乙'))
        self.assertIn('表格原文',''.join(pages(d,sections(d))))
        with ZipFile(BytesIO(export(d,sections(d),[1,3]))) as z:
            self.assertEqual(z.read('word/media/image1.png'),b'fixture-image')
            xml = z.read('word/document.xml')
            self.assertIn(table.encode(),xml)
            self.assertNotIn('1.2 二'.encode(),xml)
            body = parse(xml).find(W+'body')
            self.assertEqual([n.get(W+'w') for n in body.iter(W+'pgSz')],['9999','12000'])
            self.assertEqual(len(list(body.iter(W+'drawing'))),1)

    def test_skipped_section_does_not_break_inheritance(self):
        br = '<w:p><w:pPr><w:sectPr>{}</w:sectPr></w:pPr></w:p>'
        header = '<w:headerReference w:type="default" w:val="headA"/>'
        footer = '<w:footerReference w:type="default" w:val="footA"/>'
        d = self.sample(para('封面'),br.format(''),para('目录'),br.format(header+footer),
                        para('第一章 标题'),para('正文'),br.format(footer),para('第二章 结束'))
        with ZipFile(BytesIO(export(d,sections(d),[0,2,3]))) as z:
            sects = list(parse(z.read('word/document.xml')).iter(W+'sectPr'))
            self.assertEqual(len(sects),3)
            self.assertIsNone(sects[0].find(W+'headerReference'))
            self.assertEqual(sects[1].find(W+'headerReference').get(W+'val'),'headA')
            self.assertEqual(len(sects[1].findall(W+'footerReference')),1)
            self.assertIsNone(sects[2].find(W+'headerReference'))

    def test_transport_does_not_clip(self):
        text = '段落正文'*9000
        d = self.sample(para(text),para('最后一行'))
        chunks = list(pages(d,sections(d)))
        self.assertGreater(len(chunks),2)
        self.assertTrue(all(len(x)<=13000 for x in chunks))
        self.assertEqual(sum(x.count('正') for x in chunks),9000)
        self.assertIn('最后一行',chunks[-1])

    def test_export_requires_receipts_and_exhaustive_disjoint_choices(self):
        d = self.sample(para('封面'),para('第一章 甲'),para('正文'*7000))
        tokens = [receipt(d,i,c) for i,c in enumerate(pages(d,sections(d)),1)]
        self.assertIn(tokens[-1],self.cli('--read',str(len(tokens))))
        for bad in [tokens[:1],tokens[::-1],['00000000']]:
            with self.assertRaises(ValueError):
                self.cli('--review',','.join(bad),'--keep','0','--skip','1')
        for skip in ['none','0-1','2']:
            with self.assertRaises(ValueError):
                self.cli('--review',','.join(tokens),'--keep','0','--skip',skip)
        self.assertFalse(self.output.exists())
        proposal = self.cli('--review',','.join(tokens),'--keep','gate=1','tech=1','--skip','0')
        self.assertIn('拟排除 ID=0',proposal)
        self.assertFalse(self.output.exists())
        ticket = proposal.split('复核票号 ')[1].split()[0]
        with self.assertRaises(ValueError):
            self.cli('--export',ticket+'0','--add','none')
        self.cli('--export',ticket,'--add','0')
        self.assertEqual(Word(next(self.output.glob('*.docx'))).text,d.text)
        self.assertEqual(len(list(self.output.glob('*.docx'))),1)
        self.sample(para('另一个原件'))
        with self.assertRaises(ValueError):
            self.cli('--export',ticket,'--add','none')
        with self.assertRaises(ValueError):
            self.cli('--review',','.join(tokens),'--keep','0','--skip','none')

    def test_choices_and_full_review(self):
        d = self.sample(para('封面'),*(para('第'+str(i)+'章 示例') for i in range(1,8)))
        codes = receipt(d,1,next(pages(d,sections(d))))
        with self.assertRaisesRegex(ValueError,'九成'):
            self.cli('--review',codes,'--keep','0-7','--skip','none')
        result = self.cli('--review',codes,'--keep','0-2','--skip','3-7')
        ticket = result.split('复核票号 ')[1].split()[0]
        self.cli('--export',ticket,'--add','4,6-7')
        doc = Word(next(self.output.glob('*.docx')))
        self.assertEqual(doc.text,[d.text[i] for i in [0,1,2,4,6,7]])

    def test_scan_and_alt_text(self):
        d = self.sample(para('第一章 不同版式'),'<w:p><w:r><w:drawing><w:txbxContent>'+
                        para('文本框')+'</w:txbxContent></w:drawing></w:r></w:p>',
                        '<w:p><w:del><w:r><w:t>删除</w:t></w:r></w:del></w:p>')
        page = next(pages(d,sections(d)))
        self.assertIn('含图形',page)
        self.assertIn('文本框',page)
        self.assertNotIn('删除',page)
        self.assertTrue(d.notes)

    def test_literal_columns(self):
        from extract import table_inventory
        def table(values):
            return '<w:tbl>'+''.join('<w:tr><w:tc>'+para(x)+'</w:tc></w:tr>' for x in values)+'</w:tbl>'
        doc = self.sample(para('第一部分 文档'),table(['标志','☆','']),table(['标志','◇','☆']))
        lines = list(table_inventory(doc,sections(doc)))
        self.assertIn('[2, 2]',lines[0])
        self.assertIn("'空白': 1",lines[1])
        self.assertIn("'☆': 2",lines[1])
        self.assertIn("'◇': 1",lines[1])

    def test_index_and_status(self):
        self.sample(para('原件一'))
        (self.input/'second.docx').write_bytes((self.input/'sample.docx').read_bytes())
        self.assertIn('second.docx',self.cli('--read','1'))
        self.assertIn('原节结束',self.cli('--index','2','--original','0'))
        with self.assertRaises(ValueError):
            self.cli('--index','0','--outline')
        for spec in ['-1','1-0','0-999999999','1,,2','1;echo']:
            with self.assertRaises(ValueError):
                selection(spec,3)

    def test_no_entities_or_macros(self):
        with self.assertRaises(ValueError):
            parse(b'<!DOCTYPE foo><foo/>')
        d = self.sample(para('正文'))
        with ZipFile(self.input/'sample.docx','a') as z:
            z.writestr('word/vbaProject.bin',b'unused')
        with self.assertRaises(ValueError):
            Word(self.input/'sample.docx')

