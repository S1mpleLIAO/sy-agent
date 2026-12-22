"""Offline smoke checks. Run inside wk-attendance, no real employee data."""

import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import audit
import ding
import paper
from openpyxl import load_workbook


class Checks(unittest.TestCase):
    def test_select_by_heading(self):
        boundaries = list(range(0, 461, 10))
        labels = [('加班小时', 345, .99), ('出勤天', 355, .98),
                  ('通勤天', 365, .99), ('公出天', 375, .97), ('事假天', 385, .99)]
        self.assertEqual(paper.summary_columns(labels, boundaries, 34), [34, 35, 38])
        with self.assertRaises(ValueError):
            paper.summary_columns(labels[:-1], boundaries, 34)
        with self.assertRaises(ValueError):
            paper.summary_columns(labels + [('事假天', 395, .97)], boundaries, 34)

    def test_grid_without_employee_data(self):
        from PIL import Image, ImageDraw
        from sheet_mesh import straighten
        for days in (28, 29, 30, 31):
            widths = [35, 80, 45] + [31]*days + [40]*10 + [90]
            im = Image.new('RGB', (sum(widths)+100, 1060), 'white')
            draw = ImageDraw.Draw(im)
            for i in range(17):
                draw.line((50, 50+60*i, im.width-50, 50+60*i), fill='black', width=3)
            for j in range(len(widths)+1):
                x = 50 + sum(widths[:j])
                draw.line((x, 50, x, 1010), fill='black', width=3)
            _, xs, ys = straighten(im, days)
            self.assertEqual(len(xs), days+15)
            self.assertEqual(len(ys)-7, 10)
            with self.assertRaises(ValueError):
                straighten(im, days - 1)

    def test_qwen_only(self):
        from unittest.mock import patch
        from PIL import Image
        import json
        import io
        answer = {"choices":[{"message":{"content":'{"rows":[{"i":1}]}'}}]}
        def fake(req, **kwargs):
            self.assertEqual(req.full_url, 'https://api.modelverse.cn/v1/chat/completions')
            self.assertEqual(json.loads(req.data)['model'], 'qwen4-max')
            return io.BytesIO(json.dumps(answer).encode())
        with patch.object(paper, 'key', return_value='dummy'), patch.object(paper.request,'urlopen',fake):
            for first in (True, False):
                self.assertEqual(paper.read(Image.new('RGB',(40,40)),1,1,1,True,first),[{'i':1}])

    def test_punches(self):
        d = ding.day("上班迟到9分钟，下班缺卡，迟到10分钟", date(2026, 1, 1))
        self.assertEqual(
            [e[0] for e in d["events"]], ["缺卡", "迟到＜10分钟", "迟到≥10分钟"]
        )
        self.assertEqual(ding.day("", date(2026, 1, 1))["events"], [])

    def test_leave(self):
        d = ding.day("事假01-05 15:27到01-05 17:00 2小时", date(2026, 1, 5))
        self.assertIn("登记时数大于实际时段", d["issues"])
        self.assertEqual(d["events"][0][1], 2)
        for k in ["病假", "丧假", "加班"]:
            self.assertEqual(
                ding.day(k + "01-05 08:00到01-05 16:30 8.5小时", date(2026, 1, 5))[
                    "events"
                ][0][1],
                8.5,
            )

    def test_dual(self):
        self.assertTrue(paper.flagged(["+8", True], ["+8", False]))
        self.assertTrue(paper.flagged(["+8", False], ["+8.5", False]))
        self.assertFalse(paper.flagged(["A", False], ["A", False]))

    def test_name(self):
        ps = [dict(n=1, name="甲", dept="一部")]
        rs = [dict(line=i, name="甲", dept="一部") for i in (5, 6)]
        self.assertFalse(audit.pair(ps, rs, {})[0])
        self.assertEqual(audit.pair(ps, rs, {"mapping": {"1": 6}})[0]["1"]["line"], 6)

    def test_boundaries_and_tick(self):
        import decisions as dec
        dt=date(2026,1,5)
        d=ding.day("休息并打卡,加班01-05 07:52到01-05 17:20 8小时 (07:51,17:01)",dt)
        self.assertEqual(dec.coverage(d),["结束晚于打卡19分钟"])
        p=dict(n=1, a={"1":["_",False],"s2":["1",False]},
               b={"1":["A",False],"s2":["1",False]},zoom={"1":["A",False]})
        r=dict(days=[ding.day("正常 (07:35,17:05)",dt)],attendance=1)
        self.assertTrue(dec.supported_tick(p,r,1,{}))
        self.assertFalse(dec.supported_tick(p,r,1,{"activation":{"1":2}}))
        r["attendance"]=0
        self.assertFalse(dec.supported_tick(p,r,1,{}))
        r["attendance"]=1
        r["days"]=[d]
        self.assertFalse(dec.supported_tick(p,r,1,{}))
        self.assertEqual(dec.resolve(["L8",True],["L8",True],["-8",False],{"事假":8},None),"L8")
        self.assertIsNone(dec.resolve(["-8",True],["-8",True],["-8",False],{"事假":8},None))

    def test_policy(self):
        import decisions as dec
        a = ["+8", True]
        self.assertEqual(dec.resolve(a,a,["+8",False],{"加班":8},None), "+8")
        self.assertIsNone(dec.resolve(a,a,["+8",False],{"加班":7},None))
        self.assertIsNone(dec.resolve(a,["L8", False],["L8",False],{"事假":8},"L8"))
        self.assertIsNone(dec.resolve(a,a,["+8",False],{"加班":8,"缺卡":1},None))
        self.assertIsNone(dec.resolve(a,a,["?",True],{"加班":8},None))
        self.assertIsNone(dec.resolve(["-8",True],["L8",False],["?",True],{"事假":8},None))
        self.assertEqual(dec.resolve(["-8",True],["L8",False],["L8",False],{"事假":8},None),"L8")
        self.assertEqual(dec.unique_hours([["+8.5","+8"],["+8","+2"],["+8","L8"]],10.5),["+8.5","+2","L8"])
        self.assertIsNone(dec.unique_hours([["+8","+2"],["+8","+2"]],10))
        self.assertIsNone(dec.unique_hours([["+8","?"]],8))

    def test_batch_and_alerts(self):
        def case(person,dept):
            raw=["休息并打卡 (07:20,17:00)"]*2+["上班缺卡","旷工","上班迟到10分钟","事假01-06 15:27到01-06 17:00 2小时"]
            v={str(i):["A",False] for i in range(1,7)}
            v.update(s1=["_",False],s2=["6",False],s3=["_",False])
            if person==1:
                v["4"]=["L8",True]
            p=dict(name=str(person),n=person,dept=dept,a=v,b=v)
            r=dict(name=str(person),dept=dept,line=person,book=1,month="2026-01",ot=0,attendance=6,miss=1,late=1,
                   days=[ding.day(x,date(2026,1,i+1)) for i,x in enumerate(raw)])
            return p,r
        ps,rs=map(list,zip(case(1,"甲"),case(2,"甲"),case(3,"乙")))
        with TemporaryDirectory() as tmp:
            out=Path(tmp)/"x.xlsx"
            res=audit.report(out,ps,rs,{})
            self.assertEqual(res["合并排班任务"],2)
            wb=load_workbook(out)
            rows=list(wb["待复核"].values)[3:]
            self.assertEqual(len(rows),res["复核项数"])
            self.assertEqual(len([r for r in rows if r[0]=="1" and r[1]=="2026-01-04"]),1)
            for typ in ["缺卡","旷工","迟到","登记时数"]:
                self.assertTrue(any(typ in str(r[2]) for r in rows))
            wb.close()
            rules=audit.update({},{"normal_rows":"1/1,1/2,2/1,2/2"},ps,rs)
            self.assertEqual(audit.report(out,ps,rs,rules)["合并排班任务"],1)
            with self.assertRaises(ValueError):
                audit.update({},{"normal_days":"1,2"},ps,rs)
            with self.assertRaises(ValueError):
                audit.update({},{"normal_rows":"0/9"},ps,rs)

    def test_alignment_is_advisory(self):
        import decisions as dec
        def marks(codes):
            return {str(i):[x,False] for i,x in enumerate(codes,1)}
        a=marks(["A","A","+1","A","R","A","+8","A"])
        b=marks(["A","+1","A","R","A","+8","A","A"])
        p=dict(a=a,b=b,zoom=dict(b))
        self.assertEqual(dec.shifted_days(p)[2],"+1")
        self.assertFalse(dec.anchored("+1","正常",{"加班":2}))
        self.assertFalse(dec.anchored("A","旷工",{"旷工":1}))
        self.assertTrue(dec.anchored("A","正常 (07:53,17:10)",{}))
        p["zoom"]["2"]=["+1",True]
        self.assertNotIn(2,dec.shifted_days(p))
        self.assertFalse(dec.shifted_days(dict(a=b,b=b,zoom=b)))

    def test_first_report(self):
        v={"1":["A",False],"2":["A",False],"s1":["_",False],"s2":["2",False],"s3":["_",False]}
        ps=[dict(n=i,name=str(i),dept="甲",a=v,b=v) for i in (1,2)]
        rs=[dict(line=i+4,book=1,name=str(i),dept="乙",month="2026-01",ot=0,
                 attendance=1,miss=0,late=0,days=[ding.day("",date(2026,1,1)),ding.day("正常",date(2026,1,2))])
            for i in (1,2)]
        with TemporaryDirectory() as tmp:
            out=Path(tmp)/"first.xlsx"
            result=audit.report(out,ps,rs,{})
            self.assertEqual(result["待核原因"],{"核准部门对应":1,"核实打卡启用日":2})
            self.assertEqual(result["已采用规则"],{})
            self.assertEqual(result["逐日分级"]["待确认"],2)
            result=audit.report(out,ps,rs,{"dept_ok":True,"activation":{"1":2,"2":2}})
            self.assertEqual(result["复核项数"],0)

    def test_review_decisions(self):
        from copy import deepcopy
        from PIL import Image
        from io import BytesIO
        import base64
        buf=BytesIO()
        Image.new("RGB",(210,144),"white").save(buf,"PNG")
        v={"1":["+8",False],"2":["L8",True],"s1":["8",False],"s2":["1",False],"s3":["1",False]}
        ps=[dict(n=1,row=1,name="甲",dept="甲部",a=v,b=deepcopy(v),
                 proof={f"0/{i}":base64.b64encode(buf.getvalue()).decode() for i in (1,2)})]
        rs=[dict(line=5,book=1,name="甲",dept="甲部",month="2026-01",ot=8,attendance=1,
                 miss=0,late=0,days=[ding.day("加班01-01 07:52到01-01 17:20 8小时 (07:51,17:01)",date(2026,1,1)),
                                     ding.day("旷工",date(2026,1,2))])]
        with TemporaryDirectory() as tmp:
            out=Path(tmp)/"review.xlsx"
            result=audit.report(out,ps,rs,{})
            self.assertEqual(result["复核项数"],1)
            self.assertEqual(result["风险提示数"],1)
            wb=load_workbook(out)
            rev=wb["待复核"]
            self.assertEqual(rev["C3"].value,"到底要复核啥")
            self.assertIn("旷工",rev["C4"].value)
            self.assertIn("请假",rev["D4"].value)
            self.assertEqual(rev["H5"].value,"风险提示")
            self.assertIn("19分钟",rev["C5"].value)
            self.assertEqual(wb["个人统计"]["O4"].value,1)
            self.assertEqual([i.anchor._from.row for i in rev._images],[3,4])
            self.assertEqual(len(rev.data_validations.dataValidation),1)
            self.assertEqual(sum(w.sheet_state=="visible" for w in wb),4)
            wb.close()
            rs[0].update(ot=None,attendance=None,late=None,miss=None)
            result=audit.report(out,ps,rs,{})
            self.assertEqual(result["待核原因"]["月汇总缺失"],1)
            self.assertNotIn("月计核对",result["待核原因"])
            self.assertEqual(load_workbook(out)["个人统计"]["C4"].value,"未提供")

    def test_workbook(self):
        v = {
            "1": ["_", False],
            "2": ["A", False],
            "s1": ["_", False],
            "s2": ["1", False],
            "s3": ["_", False],
        }
        ps = [dict(n=1, name="甲", dept="一部", a=v, b=dict(v, **{"2": ["R", False]}))]
        rs = [
            dict(
                name="甲",
                dept="一部",
                line=5,
                book=1,
                month="2026-01",
                ot=0,
                attendance=1,
                miss=0,
                late=0,
                days=[
                    ding.day("", date(2026, 1, 1)),
                    ding.day("正常", date(2026, 1, 2)),
                ],
            )
        ]
        with self.assertRaises(ValueError):
            audit.update({}, {"activation": "1=34"}, ps, rs)
        with self.assertRaises(ValueError):
            audit.update({}, {"corrections": "1/2=+99"}, ps, rs)
        rules = audit.update({}, {"activation": "1=2", "corrections": "1/2=A"}, ps, rs)
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.xlsx"
            audit.report(out, ps, rs, rules)
            wb = load_workbook(out)
            self.assertEqual(len(wb.worksheets), 7)
            self.assertEqual(wb["逐日核对"]["H4"].value, "启用前看纸表")
            self.assertIn("更正", wb["逐日核对"]["F5"].value)
            self.assertEqual(wb["逐日核对"]["E5"].value, "休")
            self.assertEqual(wb["个人统计"]["H4"].value, 0)
            wb.close()


if __name__ == "__main__":
    unittest.main()
