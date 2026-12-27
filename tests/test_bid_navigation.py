"""Exercise the reader against native chunk-shaped pages and a synthetic verified outline."""
from test_bid_library import PermissionTest as _Base
import json
import unittest

class ChapterLookup(unittest.TestCase):
    setUp=_Base.setUp
    call=_Base.call

    def chunks(self,*lines):
        rows=[]
        offset=0
        for i,s in enumerate(lines):
            rows.append(dict(knowledge_id=self.uid,knowledge_base_id=self.kb,id=str(i),chunk_index=i,
                             start_at=offset,end_at=offset+len(s),content=s,chunk_type='text',is_enabled=True))
            offset+=len(s)
        return rows

    def arrange(self,rows):
        items={'4.3':('服务',''),'4.3.2':('集成','4.3'),'4.3.2.5':('安装调试','4.3.2'),
               '4.3.2.6':('现场调试','4.3.2'),'4.3.3':('测试','4.3')}
        path=self.r.ROOT/'index.json'
        db=json.loads(path.read_text())
        db['docs'][self.uid]['items']={n:{'info':{'number':n,'name':n+' '+s,'parent':p}}
                                      for n,(s,p) in items.items()}
        path.write_text(json.dumps(db))
        self.portal.authorize.return_value=True
        self.r.native.side_effect=lambda _,url: rows if url.startswith('chunks/') else self.doc

    def read_nav(self):
        def answer(body,status=200):
            self.assertEqual(status,200)
            return [r['numbers'] for r in body['chunks']]
        return self.r.handle(dict(PATH_INFO=self.r.PREFIX+self.kb+'/'+self.uid+'/navigation',REQUEST_METHOD='GET'),None,answer)

    def test_nested_child_and_continuation(self):
        self.arrange(self.chunks('### 4.3.2 集成\n\n#### 4.3.2.5 安装调试\n\n正文','续文\n\n#### 4.3.2.6 现场调试','下段','### 4.3.3 测试'))
        self.assertEqual(self.read_nav(),[['4.3.2','4.3.2.5'],['4.3.2.5','4.3.2.6'],['4.3.2.6'],['4.3.3']])

    def test_wrong_heading_label_and_inline_number_do_not_link(self):
        self.arrange(self.chunks('参见 4.3.2.5 安装调试','#### 4.3.2.5 名称不同','#### 4.3.2.5 安装调试'))
        self.assertEqual(self.read_nav(),[['4.3'],['4.3'],['4.3.2.5']])

    def test_unrelated_chunk_cannot_supply_paths(self):
        rows=self.chunks('### 4.3.2 集成')
        rows[0]['knowledge_id']=self.kb
        self.arrange(rows)
        self.assertEqual(self.call('navigation'),503)

    def test_only_registered_numbers_can_be_downloaded(self):
        self.arrange([])
        self.doc['file_hash']='old'
        self.assertEqual(self.call('4.3.2.5/word'),403)
        self.doc['file_hash']='x'
        self.assertEqual(self.call('4.3.2.7/word'),404)
        self.assertEqual(self.call('4.3.2.5/../../word'),404)


    def test_overlapping_parent_must_not_inherit_later_title(self):
        rows=self.chunks('#### 4.3.2.5 安装调试\n前段\n尾段\n','#### 4.3.2.6 现场调试','尾段\n')
        rows[2]['start_at']=rows[1]['start_at']-3
        rows[2]['end_at']=rows[1]['start_at']
        self.arrange(rows)
        self.assertEqual(self.read_nav()[2],['4.3.2.5'])

    def test_two_headings_at_an_overlap_keep_the_leading_subsection(self):
        tail='现场工作\n#### 4.3.2.6 现场调试\n'
        rows=self.chunks('#### 4.3.2.5 安装调试\n'+tail,tail+'正文')
        rows[1]['start_at']-=len(tail)
        rows[1]['end_at']-=len(tail)
        self.arrange(rows)
        self.assertEqual(self.read_nav()[1],['4.3.2.5','4.3.2.6'])
del _Base
