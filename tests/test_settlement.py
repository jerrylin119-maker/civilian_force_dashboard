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
        self.assertIn("一、依據本分隊", text)
        self.assertIn("陳報單奉核辦理。", text)
        self.assertIn("二、本案經臺東縣政府115年07月15日府民捐字第1150156691號函核定補助經費新台幣100,000元整（案號：115100673號）", text)
        self.assertIn("合計補助經費新台幣129,600元整", text)
        self.assertIn("三、本案總經費", text)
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


class TestReceiptsAndShare(unittest.TestCase):
    def setUp(self):
        import datetime
        self.s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 8, 18))
        self.s.approvals[0].update(ref="115100673")
        allocs = [{"臺東縣政府": 25000}, {"臺東縣政府": 53800}, {"臺東縣政府": 21200, sm.SELF_FUND: 4600},
                  {"臺東市公所": 21285}, {"臺東市公所": 8315}]
        for it, al in zip(self.s.items, allocs):
            it["alloc"] = dict(al)

    def test_one_receipt_per_agency(self):
        import io as _io, openpyxl
        wb = openpyxl.load_workbook(_io.BytesIO(sm.build_receipts_xlsx(self.s)))
        self.assertEqual(wb.sheetnames, ["臺東縣政府", "臺東市公所"])
        ws = wb["臺東縣政府"]
        self.assertEqual(ws["B6"].value, "臺東縣政府")
        self.assertEqual(ws["K6"].value, 100000)
        self.assertIn("案號：115100673", ws["F6"].value)
        self.assertIn(self.s.plan_name, ws["F6"].value)
        self.assertIn("023038195559", ws["D6"].value)        # 收入科目不改
        self.assertEqual((ws["F3"].value, ws["I3"].value, ws["K3"].value), (115, 8, 18))
        self.assertIn("建議補助", ws["S6"].value)
        self.assertEqual(wb["臺東市公所"]["K6"].value, 29600)
        self.assertEqual(wb["臺東市公所"]["B6"].value, "臺東縣\n臺東市公所")
        # 機關戳記是原始範本的圖形群組，見 TestReceiptMatchesOriginal

    def test_no_share_table_without_split(self):
        self.assertIsNone(sm.build_share_xlsx(self.s))
        self.assertFalse(any("分攤表" in x for x in sm.attachment_list(self.s)))

    def test_share_table_n_plus_one(self):
        import io as _io, openpyxl
        self.s.items[0]["alloc"] = {"臺東縣政府": 20400, "臺東市公所": 4600}
        self.s.items[4]["alloc"] = {"臺東市公所": 3715}
        wb = openpyxl.load_workbook(_io.BytesIO(sm.build_share_xlsx(self.s)))
        self.assertEqual(len(wb.sheetnames), 3)
        self.assertTrue(wb.sheetnames[-1].endswith("消防局存查"))
        ws = wb.worksheets[0]
        self.assertEqual([ws["A5"].value, ws["E5"].value, ws["A6"].value, ws["E6"].value],
                         ["臺東縣政府", 20400, "臺東縣臺東市公所", 4600])
        self.assertAlmostEqual(ws["C5"].value, 0.816)
        self.assertIn("貳萬伍仟元整", ws["A3"].value)
        self.assertTrue(any("分攤表" in x for x in sm.attachment_list(self.s)))


class TestReceiptRemarks(unittest.TestCase):
    def ctx(self, sources):
        d = pg.case_inputs("equip_rescue", TODAY)
        d["sources"] = sources
        return pg.context_from_inputs(d, "equipment")

    def test_all_councilors_listed_one_per_line(self):
        c = self.ctx([{"kind": "議員", "names": "簡維國、楊秋珍", "amount": 50000},
                      {"kind": "議員", "names": "黃治維", "amount": 30000}])
        self.assertEqual(sm.receipt_remarks(c)["臺東縣政府"], "簡議員維國、楊議員秋珍及黃議員治維建議補助")
        c = self.ctx([{"kind": "代表", "names": "陳孟伸、林志明", "township": "臺東市公所", "amount": 5000}])
        self.assertEqual(sm.receipt_remarks(c)["臺東市公所"], "陳代表孟伸及林代表志明建議補助")

    def test_direct_subsidy_names_the_agency(self):
        c = self.ctx([{"kind": "直接補助", "township": "臺東縣政府", "amount": 20000},
                      {"kind": "直接補助", "township": "臺東市公所", "amount": 10000},
                      {"kind": "直接補助", "township": "臺東縣議會", "amount": 10000}])
        r = sm.receipt_remarks(c)
        self.assertEqual(r.get("臺東縣政府"), "臺東縣政府補助")
        self.assertEqual(r.get("臺東市公所"), "臺東市公所補助")
        self.assertEqual(r.get("臺東縣議會"), "臺東縣議會補助")

    def test_councilor_plus_direct_county(self):
        c = self.ctx([{"kind": "議員", "names": "簡維國", "amount": 50000},
                      {"kind": "直接補助", "township": "臺東縣政府", "amount": 20000}])
        self.assertEqual(sm.receipt_remarks(c)["臺東縣政府"], "簡議員維國建議補助\n臺東縣政府補助")


class TestReceiptLayout(unittest.TestCase):
    def test_title_keeps_rich_text_and_medium_borders(self):
        import datetime, io as _io, openpyxl
        from openpyxl.cell.rich_text import CellRichText
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 8, 18))
        ws = openpyxl.load_workbook(_io.BytesIO(sm.build_receipts_xlsx(s)), rich_text=True).worksheets[0]
        self.assertIsInstance(ws["B2"].value, CellRichText)
        self.assertIn("（115）", str(ws["B2"].value))
        self.assertEqual(ws["B4"].border.left.style, "medium")
        self.assertEqual(ws["B4"].border.top.style, "medium")


class TestSettlementMeet(unittest.TestCase):
    def test_training_adds_safety_section(self):
        import datetime
        c = pg.case_context("rope_two_days", TODAY)
        c.lead_unit = "災害搶救科"
        s = sm.settlement_from_ctx(c, today=datetime.date(2026, 8, 18))
        self.assertEqual(sm.meet_units(s)[:3], ["災害搶救科", "民力運用及訓練科", "綜合企劃暨安全衛生科"])
        self.assertEqual(sm.meet_units(s)[-1], "會計室")

    def test_lead_is_safety_section_not_repeated(self):
        import datetime
        c = pg.case_context("rope_two_days", TODAY)
        c.lead_unit = "民力運用及訓練科"
        s = sm.settlement_from_ctx(c, today=datetime.date(2026, 8, 18))
        self.assertEqual(sm.meet_units(s).count("民力運用及訓練科"), 1)

    def test_equipment_unchanged(self):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 8, 18))
        self.assertNotIn("民力運用及訓練科", sm.meet_units(s)[1:])


class TestAgencyOrder(unittest.TestCase):
    def test_county_council_townships_then_others(self):
        names = ["臺東市公所", "其他基金會", "臺東縣議會", "池上鄉公所", "臺東縣政府"]
        self.assertEqual(sm.order_agencies(names), ["臺東縣政府", "臺東縣議會", "臺東市公所", "池上鄉公所", "其他基金會"])

    def test_settlement_columns_follow_order(self):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 8, 18))
        s.approvals = [{"agency": "臺東市公所", "amount": 1}, {"agency": "臺東縣議會", "amount": 1},
                       {"agency": "臺東縣政府", "amount": 1}]
        self.assertEqual(s.agencies, ["臺東縣政府", "臺東縣議會", "臺東市公所"])


class TestLedgerBorders(unittest.TestCase):
    """直接讀檔案裡每一格的框線（openpyxl 讀回時會重算合併格子的框線，不準）。"""

    def _borders(self, data):
        import re, zipfile
        z = zipfile.ZipFile(io.BytesIO(data))
        styles = z.read("xl/styles.xml").decode()
        borders = re.findall(r"<border>.*?</border>|<border/>",
                             re.search(r"<borders.*?</borders>", styles, re.S).group(0), re.S)
        xfs = re.findall(r"<xf [^>]*>", re.search(r"<cellXfs.*?</cellXfs>", styles, re.S).group(0))
        sheet = z.read("xl/worksheets/sheet1.xml").decode()
        out = {}
        for ref, sid in re.findall(r'<c r="([A-Z]+\d+)" s="(\d+)"', sheet):
            bid = int(re.search(r'borderId="(\d+)"', xfs[int(sid)]).group(1))
            out[ref] = {side: (re.search(rf'<{side} style="(\w+)"', borders[bid]) or [None, None])[1]
                        for side in ("left", "right", "top", "bottom")}
        return out

    def test_every_table_cell_has_border_and_outer_frame_is_medium(self):
        import datetime, openpyxl
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 8, 18))
        data = sm.build_county_ledger_xlsx(s)
        ws = openpyxl.load_workbook(io.BytesIO(data)).active
        end = max(r for r in range(1, ws.max_row + 1) if ws[f"A{r}"].value == "合計")
        b = self._borders(data)
        for r in range(9, end + 1):
            for col in "ABCDEFG":
                self.assertTrue(all(b[f"{col}{r}"].values()), f"{col}{r} {b.get(f'{col}{r}')}")
        self.assertEqual(b["A12"]["left"], "medium")
        self.assertEqual(b["G9"]["right"], "medium")
        self.assertEqual(b["C9"]["top"], "medium")
        self.assertEqual(b["F10"]["right"], "thin")          # 合併格子內也有線
        self.assertEqual(b[f"G{end}"]["bottom"], "medium")


class TestReceiptMatchesOriginal(unittest.TestCase):
    def _s(self):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 28))
        s.plan_name = s.plan_name.replace("115年度", "116年度")
        return s

    def test_original_stamp_group_and_shared_strings(self):
        import zipfile
        z = zipfile.ZipFile(io.BytesIO(sm.build_receipts_xlsx(self._s())))
        self.assertIn("Group 401", z.read("xl/drawings/drawing1.xml").decode())
        self.assertIn("<a:t>盧</a:t>", z.read("xl/drawings/drawing1.xml").decode())   # 戳記文字照原檔
        self.assertIn("xl/sharedStrings.xml", z.namelist())
        self.assertNotIn("inlineStr", z.read("xl/worksheets/sheet1.xml").decode())

    def test_year_follows_plan_year(self):
        import openpyxl
        from openpyxl.cell.rich_text import CellRichText
        s = self._s()
        self.assertEqual(s.fiscal_year, 116)
        ws = openpyxl.load_workbook(io.BytesIO(sm.build_receipts_xlsx(s)), rich_text=True).worksheets[0]
        self.assertIsInstance(ws["B2"].value, CellRichText)
        self.assertIn("（116）消收字", str(ws["B2"].value))
        self.assertEqual(ws["F3"].value, 116)
        ledger = openpyxl.load_workbook(io.BytesIO(sm.build_county_ledger_xlsx(s))).active
        self.assertEqual(ledger["B5"].value, 116)


class TestSettlementPrefillPerAgency(unittest.TestCase):
    def test_refs_and_amounts_come_from_reply(self):
        import datetime
        text = cr.format_agency_approvals([
            {"agency": "臺東縣政府", "status": cr.APPROVED, "no": "116001001", "amount": 90000},
            {"agency": "臺東市公所", "status": cr.APPROVED, "no": "東市1150001", "amount": 29600}])
        case = cr.Case(row_no=3, values={"approve_no": text, "approve_amount": "119600"})
        s = sm.settlement_from_ctx(dafeng(), case, today=datetime.date(2026, 12, 28))
        got = {a["agency"]: (a["ref"], a["amount"]) for a in s.approvals}
        self.assertEqual(got["臺東縣政府"], ("116001001", 90000))
        self.assertEqual(got["臺東市公所"], ("東市1150001", 29600))


class TestNoSubjectShareTable(unittest.TestCase):
    def test_only_agency_share_table_listed(self):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 28))
        s.items[0]["alloc"] = {"臺東縣政府": 20400, "臺東市公所": 4600}
        att = sm.attachment_list(s)
        self.assertIn("支出機關分攤表乙份。", att)
        self.assertFalse(any("支出科目" in x for x in att))


class TestApprovalTextCleanup(unittest.TestCase):
    def test_dates(self):
        for raw in ("115/12/28", "115.12.28", "115-12-28", "1151228", "2026/12/28", "20261228",
                    "115年12月28日", "民國115年12月28日", "115/12/28 "):
            self.assertEqual(sm.roc_date_text(raw), "115年12月28日", raw)
        self.assertEqual(sm.roc_date_text("115/7/5"), "115年07月05日")
        self.assertEqual(sm.roc_date_text("下週"), "下週")

    def test_doc_and_ref(self):
        self.assertEqual(sm.doc_no_text("府民捐字第115000001"), "府民捐字第115000001號")
        self.assertEqual(sm.doc_no_text("府民捐字115000001"), "府民捐字第115000001號")
        self.assertEqual(sm.doc_no_text("府民捐字第115000001號"), "府民捐字第115000001號")
        self.assertEqual(sm.case_ref_text("縣府1150000001"), "縣府1150000001號")
        self.assertEqual(sm.case_ref_text("115256260號"), "115256260號")

    def test_submission_first_point(self):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 28))
        s.apply_date = datetime.date(2026, 12, 28)
        s.apply_doc_no = "消成字1150000001"
        text = sm.sections(s)[0][1]
        self.assertEqual(text, "依據本分隊115年12月28日消成字第1150000001號陳報單奉核辦理。")
        self.assertNotIn("函核定", text)
        s.apply_date, s.apply_doc_no = "115/12/28", ""
        self.assertEqual(sm.sections(s)[0][1], "依據本分隊115年12月28日" + pg.SUBMISSION_DOC_NO + "陳報單奉核辦理。")


class TestSubmissionOrder(unittest.TestCase):
    def test_basis_first_then_approvals(self):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 28))
        s.apply_date, s.apply_doc_no = datetime.date(2026, 12, 28), "消民字第1150000001號"
        s.approvals = [{"agency": "臺東縣政府", "date": "115/12/28", "doc_no": "府民捐字第115000001", "amount": 20000, "ref": "縣府1150000001"},
                       {"agency": "臺東縣成功鎮公所", "date": "115.12.28", "doc_no": "成鎮民捐字第115000001號", "amount": 20000, "ref": ""}]
        secs = sm.sections(s)
        self.assertEqual([n for n, _, _ in secs], ["一、", "二、", "三、", "四、"])
        self.assertEqual(secs[0][1], "依據本分隊115年12月28日消民字第1150000001號陳報單奉核辦理。")
        self.assertEqual(secs[1][1], "本案經臺東縣政府115年12月28日府民捐字第115000001號函核定補助經費新台幣20,000元整"
                                     "（案號：縣府1150000001號）及臺東縣成功鎮公所115年12月28日成鎮民捐字第115000001號"
                                     "函核定補助經費新台幣20,000元整，合計補助經費新台幣40,000元整。")
        self.assertTrue(secs[3][1].startswith("檢陳本案成果資料"))
        self.assertTrue(secs[3][2])

    def test_no_approvals_skips_point(self):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 28))
        s.approvals = [{"agency": "臺東縣政府", "date": "", "doc_no": "", "amount": 0, "ref": ""}]
        self.assertEqual(len(sm.sections(s)), 3)


class TestTownshipNote(unittest.TestCase):
    def test_note_at_end(self):
        import datetime, docx as _docx
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 28))
        paras = [p.text for p in _docx.Document(io.BytesIO(sm.build_township_statement_docx(s))).paragraphs if p.text]
        self.assertEqual(paras[-1], "※依各公所格式為準，本表僅供參考。")


class TestSharePrintText(unittest.TestCase):
    def test_copies(self):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 28))
        for it in s.items:
            it["alloc"] = {"臺東縣政府": _num_or(it)}
        s.items[0]["alloc"] = {"臺東市公所": 4600, "臺東縣政府": 20400}
        self.assertEqual(sm.share_print_text(s), "共印 3 份：臺東縣政府、臺東市公所、本局各 1 份")
        s.items[1]["alloc"] = {"臺東縣政府": 30000, "臺東市公所": 23800}
        self.assertTrue(sm.share_print_text(s).startswith("共印 6 份（2 筆分攤支出"))


def _num_or(it):
    return sm._num(it["actual"])


class TestAttachmentListByType(unittest.TestCase):
    def test_activity_and_equipment_differ(self):
        import datetime
        eq = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 30))
        act = sm.settlement_from_ctx(pg.case_context("vehicle_fire", TODAY), today=datetime.date(2026, 12, 30))
        a_eq, a_act = sm.attachment_list(eq), sm.attachment_list(act)
        self.assertTrue(any("設備增加單" in x for x in a_eq))
        self.assertFalse(any("設備增加單" in x for x in a_act))
        self.assertNotEqual(a_eq, a_act)


class TestTrainingSafetyAttachment(unittest.TestCase):
    def test_training_only(self):
        import datetime
        tr = sm.attachment_list(sm.settlement_from_ctx(pg.case_context("vehicle_fire", TODAY), today=datetime.date(2026, 12, 30)))
        ac = sm.attachment_list(sm.settlement_from_ctx(pg.case_context("honor", TODAY), today=datetime.date(2026, 12, 30)))
        self.assertEqual(tr[-1], "訓練安全計畫與檢核表（訓後檢討）乙份。")
        self.assertFalse(any("訓練安全計畫" in x for x in ac))


class TestAdvanceForm(unittest.TestCase):
    def _s(self):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 30))
        s.unit_name = "○○救災義消分隊"
        s.advances = [{"agency": "臺東縣政府", "reason": "車資", "amount": 80000, "method": "現金", "payee": "○○○"},
                      {"agency": "臺東市公所", "reason": "住宿", "amount": 20000, "method": "信用卡", "payee": "○○○"},
                      {"agency": "其他", "reason": "", "amount": 0, "method": "現金", "payee": ""}]
        return s

    def test_one_page_per_agency_with_amount(self):
        import docx as _docx, zipfile
        s = self._s()
        data = sm.build_advance_docx(s)
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertEqual(len(names), len(set(names)))
        d = _docx.Document(io.BytesIO(data))
        self.assertEqual(len(d.tables), 4)                       # 兩張表單，各有兩個表格
        self.assertEqual(d.tables[0].cell(3, 1).text, "新台幣捌萬元整")
        self.assertEqual(d.tables[2].cell(4, 1).text, "□現金　　　　　　■信用卡")
        self.assertIn("由簡議員維國建議臺東縣政府補助", d.tables[0].cell(1, 1).text)
        self.assertIn("代墊款申請表兩份。", sm.attachment_list(s))

    def test_none_without_advances(self):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 30))
        self.assertIsNone(sm.build_advance_docx(s))
        self.assertFalse(any("代墊" in x for x in sm.attachment_list(s)))

    def test_template_has_no_sample_data(self):
        import zipfile
        z = zipfile.ZipFile(sm.ADVANCE_TEMPLATE)
        x = z.read("word/document.xml").decode("utf-8")
        for word in ("南王", "胡順國", "議員", "捌萬", "墊付車資"):
            self.assertNotIn(word, x)


class TestApprovedNameInRed(unittest.TestCase):
    def _s(self, mark=True):
        import datetime
        s = sm.settlement_from_ctx(dafeng(), today=datetime.date(2026, 12, 30))
        s.plan_name = "核准函上的名稱計畫"
        s.mark_name = mark
        s.unit_name = "○○分隊"
        s.advances = [{"agency": "臺東縣政府", "reason": "車資", "amount": 1000, "method": "現金", "payee": "○"}]
        return s

    def _red_runs(self, data):
        import docx as _docx
        d = _docx.Document(io.BytesIO(data))
        out = []
        for t in d.tables:
            for row in t.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        out += [r.text for r in p.runs if r.font.color is not None and r.font.color.rgb is not None
                                and str(r.font.color.rgb) == "FF0000"]
        return out

    def test_submission_and_advance_red(self):
        s = self._s()
        self.assertIn("核准函上的名稱計畫", self._red_runs(sm.build_submission_docx(s, "116-台-0001")))
        self.assertIn("核准函上的名稱", self._red_runs(sm.build_advance_docx(s)))
        self.assertIn(":red[**核准函上的名稱計畫**]", sm.markdown(s))

    def test_excel_red_and_plain_when_off(self):
        import openpyxl
        from openpyxl.cell.rich_text import CellRichText
        s = self._s()
        ws = openpyxl.load_workbook(io.BytesIO(sm.build_receipts_xlsx(s)), rich_text=True).worksheets[0]
        self.assertIsInstance(ws["F6"].value, CellRichText)
        red = [b for b in ws["F6"].value if hasattr(b, "font") and b.font.color is not None and b.font.color.rgb == "FFFF0000"]
        self.assertEqual([b.text for b in red], ["核准函上的名稱計畫"])
        led = openpyxl.load_workbook(io.BytesIO(sm.build_county_ledger_xlsx(s)), rich_text=True).active
        self.assertIn("核准函上的名稱計畫", str(led["B7"].value))
        plain = self._s(mark=False)
        self.assertNotIn(pg.RED_ON, sm.markdown(plain))
        self.assertEqual(sm.subject(plain), "有關本局辦理「核准函上的名稱計畫」核銷及成果資料，請察核。")
        self.assertEqual(self._red_runs(sm.build_submission_docx(plain, "116-台-0001")), [])
