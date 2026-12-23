import io
import unittest
from datetime import date

import case_registry as cr
import plan_generator as pg
import settlement as sm

TODAY = date(2026, 12, 23)


def dafeng():
    """比照 115 年大豐分隊購置辦公室暨體能訓練相關設備核銷案。"""
    d = pg.case_inputs("equip_rescue", TODAY)
    d["name"] = "購置辦公室暨體能訓練相關設備"
    d["sources"] = [{"kind": "議員", "names": "簡維國", "amount": 100000},
                    {"kind": "代表", "names": "陳孟伸", "township": "臺東市公所", "amount": 29600}]
    d["items"] = [{"name": n, "kind": "設備購置", "qty": 1, "unit": "台", "price": p, "use": "x"} for n, p in
                  [("全自動咖啡機", 25000), ("電動跑步機", 53800), ("飛輪健身車", 25800),
                   ("三溫觸控式智能程控殺菌飲水機", 21285), ("額外項：施工配管打洞(含工資及稅)", 3715)]]
    c = pg.context_from_inputs(d, "equipment")
    c.org_battalion, c.org_unit, c.unit, c.lead_unit = "台東大隊", "大豐分隊", "大豐分隊", "民力運用及訓練科"
    return c


class SnapshotTests(unittest.TestCase):
    def test_round_trip_gives_same_plan_and_budget(self):
        for key in ("equip_rescue", "rehab_bls", "honor"):
            c = pg.case_context(key, TODAY)
            back = sm.ctx_from_snapshot(sm.snapshot_from_ctx(c))
            self.assertEqual(pg.markdown_preview(back), pg.markdown_preview(c), key)
            self.assertEqual(pg.budget_title(back), pg.budget_title(c), key)
            self.assertEqual(pg.build_xlsx(back)[:0], b"")

    def test_registry_keeps_snapshot(self):
        reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 6, 1))
        unit = cr.Account(login="u", role=cr.ROLE_UNIT, battalion="台東大隊", unit="大豐分隊")
        c = dafeng()
        draft = cr.draft_from_plan(c)
        draft.update(officer="王", battalion="台東大隊", unit="大豐分隊")
        no = reg.submit(unit, draft, source="計畫產生器", detail=cr.plan_detail(c, "王"))
        back = sm.ctx_from_snapshot(reg.submission_detail(no)["snapshot"])
        self.assertEqual(back.title2, c.title2)
        self.assertEqual([i["total"] for i in back.items], [i["total"] for i in c.items])

    def test_bad_snapshot_is_none(self):
        self.assertIsNone(sm.ctx_from_snapshot(""))
        self.assertIsNone(sm.ctx_from_snapshot("{not json"))


class SettlementTests(unittest.TestCase):
    def setUp(self):
        self.s = sm.settlement_from_ctx(dafeng(), today=date(2026, 8, 14))
        self.s.approvals[0].update(date="115年07月15日", doc_no="府民捐字第1150156691號", ref="115100673")
        self.s.approvals[1].update(date="115年07月06日", doc_no="東市民字第1150022484號", ref="1151180")

    def test_agencies_and_allocation(self):
        self.assertEqual(self.s.agencies, ["臺東縣政府", "臺東市公所"])
        self.assertEqual(self.s.income_actual("臺東縣政府"), 100000)
        self.assertEqual(self.s.income_actual("臺東市公所"), 29600)
        self.assertEqual(self.s.self_fund_actual, 0)
        self.assertEqual(sm.check(self.s), [])

    def test_submission_text(self):
        text = sm.markdown(self.s)
        self.assertIn("有關本局辦理「大豐義消分隊115年度購置辦公室暨體能訓練相關設備計畫」核銷及成果資料，請察核。", text)
        self.assertIn("依據臺東縣政府115年07月15日府民捐字第1150156691號函核定，補助經費新台幣100,000元整（案號：115100673）", text)
        self.assertIn("合計補助經費新台幣129,600元整", text)
        self.assertIn("採購業已辦理完畢，建請鈞長准予辦理補助款核銷事宜", text)
        self.assertIn("（三）收支清單乙份。", text)
        self.assertIn("（四）實際經費收支明細表乙份。", text)
        self.assertIn("設備增加單報表", text)
        self.assertEqual(sm.meet_units(self.s), ["民力運用及訓練科", "綜合企劃暨安全衛生科", "會計室"])

    def test_actual_over_budget_goes_to_self_fund(self):
        self.s.items[0]["actual"] = 27000
        sm.allocate(self.s.items, [(a["agency"], a["amount"]) for a in self.s.approvals])
        self.assertEqual(self.s.self_fund_actual, 2000)
        self.assertIn("餘新台幣2,000元自籌", sm.markdown(self.s))
        self.assertEqual(sm.check(self.s), [])

    def test_check_catches_mismatch_and_over_approved(self):
        self.s.items[0]["alloc"] = {"臺東縣政府": 1}
        self.assertTrue(any("兩者要相等" in p for p in sm.check(self.s)))
        sm.allocate(self.s.items, [(a["agency"], a["amount"]) for a in self.s.approvals])
        self.s.items[1]["alloc"] = {"臺東縣政府": 53800 + 50000}
        self.s.items[1]["actual"] = 103800
        self.assertTrue(any("超過核定金額" in p for p in sm.check(self.s)))

    def test_files(self):
        from docx import Document
        from openpyxl import load_workbook
        doc = Document(io.BytesIO(sm.build_submission_docx(self.s, "115-台-0001")))
        cells = "".join(c.text for c in doc.tables[0]._cells)
        self.assertIn("臺東縣消防局臺東大隊大豐分隊陳報單", cells)
        self.assertIn("中華民國115年08月14日", cells)
        st_ = Document(io.BytesIO(sm.build_township_statement_docx(self.s)))
        t = "".join(c.text for c in st_.tables[0]._cells)
        self.assertIn("臺東市公所", t)
        self.assertIn("129,600", t)
        wb = load_workbook(io.BytesIO(sm.build_county_ledger_xlsx(self.s)))
        ws = wb["收支清單"]
        vals = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
        self.assertIn("115100673", vals)
        self.assertIn("臺東縣政府", vals)
        self.assertIn("電動跑步機", vals)
        self.assertIn(53800, vals)

    def test_activity_wording_and_township_only(self):
        c = pg.case_context("rehab_bls", TODAY)
        c.sources = pg.normalize_sources([{"kind": "直接補助", "township": "成功鎮公所", "amount": 10000}])
        s = sm.settlement_from_ctx(c)
        self.assertTrue(sm.has_township(s))
        self.assertFalse(sm.has_county(s))
        text = sm.markdown(s)
        self.assertIn("活動業已辦理完竣", text)
        self.assertIn("活動成果暨效益考核表", text)
        self.assertNotIn("收支清單", text)

    def test_old_case_without_snapshot(self):
        reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 6, 1))
        unit = cr.Account(login="u", role=cr.ROLE_UNIT, battalion="成功大隊", unit="泰源分隊")
        no = reg.submit(unit, {"battalion": "成功大隊", "unit": "泰源分隊", "officer": "王", "purpose": "活動費",
                               "plan_name": "舊案", "date_start": "2026/12/11", "date_end": "2026/12/11",
                               "total": 42500, "applied": 20000, "source_kind": "議員", "source_detail": "王議員"})
        s = sm.settlement_from_case(reg.get(no), reg.submission_detail(no) or {})
        self.assertEqual(s.agencies, ["臺東縣政府"])
        self.assertEqual(s.plan_name, "舊案")
