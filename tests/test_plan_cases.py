# -*- coding: utf-8 -*-
"""活動類計畫類型、歷史案例範例與「油資、過路費、停車費不予補助」檢查的測試。"""

import io
import json
import re
import unittest
from datetime import date

import case_registry as cr
import plan_cases
import plan_generator as pg


TODAY = date(2026, 10, 27)
CASE_KEYS = list(plan_cases.CASE_KEYS)


def _titles(findings, level=None):
    return [f.title for f in findings if level is None or f.level == level]


def _activity(**overrides):
    start = pg.earliest_activity_date(TODAY)
    subsidy = overrides.pop("subsidy", 20000)
    raw_items = overrides.pop("items", [
        {"name": "場地佈置", "kind": "一般", "qty": 1, "unit": "式", "price": 20000, "use": "供典禮使用"},
        {"name": "雜支", "kind": "雜支", "qty": 1, "unit": "式", "price": 1000, "use": "文具"},
        {"name": "便餐", "kind": "餐費", "qty": 2, "unit": "桌", "price": 5000, "use": "供用餐"},
    ])
    base = dict(
        plan_type="activity", unit="成功義消大隊", year=115, name="績優義消人員表揚",
        start=start, end=start, place="成功消防大隊車庫", audience="義消人員", headcount=100,
        method="", instructors="", co_organizer="", supervisor="", councilors="王議員",
        subsidy=subsidy, items=pg.normalize_items(raw_items, subsidy=subsidy), courses=[], roster=[],
    )
    base.update(overrides)
    return pg.PlanContext(**base)


class ActivityTypeTests(unittest.TestCase):
    def test_both_plan_types_registered_with_labels(self):
        self.assertIn("activity", pg.PLAN_TYPES)
        self.assertEqual(pg.PLAN_TYPES["training"]["audience_label"], "參訓對象")
        self.assertEqual(pg.PLAN_TYPES["activity"]["audience_label"], "參加對象")
        self.assertEqual(pg.MODULE_REVISION, 23)

    def test_activity_sections_use_activity_wording_and_skip_award(self):
        ctx = _activity(purpose="表彰績優人員", method="（一）績優表揚。\n（二）頒獎。")
        heads = [h for h, _ in pg.sections(ctx)]
        self.assertEqual(heads, ["目的", "辦理單位", "活動日期及地點", "參加對象", "活動內容", "活動經費", "其他"])
        self.assertNotIn("訓練課程", heads)
        self.assertNotIn("緣由", heads)
        text = pg.markdown_preview(ctx)
        self.assertNotIn("嘉獎", text)
        self.assertIn("### 臺東縣消防局辦理\n### 「成功義消大隊115年度", text)
        self.assertIn("115年度績優義消人員表揚活動計畫", text)

    def test_fund_text_points_to_first_attachment_when_no_schedule(self):
        ctx = _activity()
        self.assertIn("本案活動經費共計新臺幣", pg.fund_text(ctx))
        self.assertIn("（如附件一）", pg.fund_text(ctx))
        self.assertEqual(pg.attachment_labels(ctx), (None, "附件一", "附件二"))

    def test_training_attachments_unchanged(self):
        start = pg.earliest_activity_date(TODAY)
        ctx = pg.PlanContext(
            plan_type="training", unit="達仁義消分隊", year=115, name="繩索救助訓練", start=start, end=start,
            place="x", audience="y", headcount=1, method="", instructors="", co_organizer="", supervisor="",
            councilors="", subsidy=0, items=[], courses=[], roster=[])
        self.assertEqual(pg.attachment_labels(ctx), ("附件一", "附件二", "附件三"))
        self.assertIn("（如附件二）", pg.fund_text(ctx))

    def test_schedule_not_required_for_honor_but_required_for_study(self):
        honor = _activity()
        self.assertEqual(_titles(pg.check_plan(honor, today=TODAY), pg.ERROR), [])
        study = _activity(name="縣外研習")
        errors = _titles(pg.check_plan(study, today=TODAY), pg.ERROR)
        self.assertIn("沒有活動流程／行程表", errors)
        env = _activity(name="員工環境教育暨文康")
        self.assertIn("沒有活動流程／行程表", _titles(pg.check_plan(env, today=TODAY), pg.ERROR))

    def test_required_field_label_follows_plan_type(self):
        ctx = _activity(audience="")
        hit = [f for f in pg.check_plan(ctx, today=TODAY) if f.title == "尚有必填欄位未填"]
        self.assertIn("參加對象", hit[0].detail)
        self.assertNotIn("參訓對象", hit[0].detail)

    def test_docx_and_xlsx_without_schedule_have_no_course_sheet(self):
        from docx import Document
        from openpyxl import load_workbook
        ctx = _activity(method="（一）績優表揚。")
        doc = Document(io.BytesIO(pg.build_docx(ctx)))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("附件一", text)
        self.assertNotIn("附件二", text)
        self.assertNotIn("課程表", text)
        wb = load_workbook(io.BytesIO(pg.build_xlsx(ctx)))
        self.assertEqual(wb.sheetnames, ["經費概算表"])

    def test_docx_and_xlsx_with_schedule_use_activity_names(self):
        from docx import Document
        from openpyxl import load_workbook
        start = pg.earliest_activity_date(TODAY)
        ctx = _activity(name="縣外研習", courses=[{"date": start, "time": "09:00", "content": "研習交流", "teacher": ""}],
                        roster=[{"unit": "成功義消大隊", "title": "隊員", "name": "甲"}])
        doc = Document(io.BytesIO(pg.build_docx(ctx)))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("縣外研習活動流程表", text)
        self.assertIn("附件三", text)
        self.assertIn("參加人員名冊", text)
        self.assertNotIn("訓練課程表", text)
        wb = load_workbook(io.BytesIO(pg.build_xlsx(ctx)))
        self.assertEqual(wb.sheetnames, ["經費概算表", "活動流程表"])


class NoSubsidyWordsTests(unittest.TestCase):
    def test_fuel_toll_parking_items_get_no_subsidy_and_warn(self):
        items = pg.normalize_items([
            {"name": "遊覽車租金", "kind": "一般", "qty": 2, "unit": "日", "price": 15000, "use": "往返交通"},
            {"name": "油資", "kind": "一般", "qty": 1, "unit": "式", "price": 5000, "use": "遊覽車用油"},
            {"name": "過路費", "kind": "一般", "qty": 1, "unit": "式", "price": 1000, "use": "國道通行"},
            {"name": "停車費", "kind": "一般", "qty": 1, "unit": "式", "price": 500, "use": "景點停車"},
        ], subsidy=20000)
        by = {i["name"]: i for i in items}
        self.assertEqual(by["遊覽車租金"]["subsidy"], 20000)
        for name in ("油資", "過路費", "停車費"):
            self.assertEqual(by[name]["subsidy"], 0)
            self.assertEqual(by[name]["self"], by[name]["total"])
            self.assertNotIn("議員建議補助款", by[name]["remark"])
        ctx = _activity(items=[{"name": i["name"], "kind": i["kind"], "qty": i["qty"], "unit": i["unit"],
                                "price": i["price"], "use": i["use"]} for i in items], subsidy=20000)
        warn = [f for f in pg.check_plan(ctx, today=TODAY) if "油資、過路費或停車費" in f.title]
        self.assertEqual(len(warn), 1)
        self.assertEqual(warn[0].level, pg.WARN)
        self.assertIn("油資", warn[0].detail)
        self.assertIn("過路費", warn[0].detail)
        self.assertIn("停車費", warn[0].detail)

    def test_bundled_name_is_flagged_with_split_advice(self):
        ctx = _activity(items=[
            {"name": "遊覽車租金（2日，含油資、過路費、駕駛食宿）", "kind": "一般", "qty": 2, "unit": "日",
             "price": 15000, "use": "往返交通"},
            {"name": "住宿", "kind": "一般", "qty": 20, "unit": "間", "price": 3000, "use": "住宿"},
        ], subsidy=60000)
        warn = [f for f in pg.check_plan(ctx, today=TODAY) if "不可併在其他費用" in f.title]
        self.assertEqual(len(warn), 1)
        self.assertEqual(warn[0].level, pg.ERROR)
        self.assertIn("拆成", warn[0].detail)
        self.assertEqual(ctx.items[0]["subsidy"], 0)
        self.assertEqual(ctx.items[1]["subsidy"], 60000)

    def test_no_warning_without_those_words(self):
        ctx = _activity()
        self.assertEqual([f for f in pg.check_plan(ctx, today=TODAY) if "油資" in f.title], [])


class HistoricalCaseTests(unittest.TestCase):
    def test_cases_listed_by_plan_type(self):
        activity = [k for k, _l, _s in pg.case_list("activity")]
        training = [k for k, _l, _s in pg.case_list("training")]
        self.assertEqual(activity, ["honor", "study_tour", "culture_edu", "award_dinner", "env_study"])
        self.assertEqual(training, [
            "vehicle_fire", "rehab_bls", "mountain_rescue", "car_rescue",
            "rope_two_days", "water_rescue", "mountain_three_days",
        ])
        equipment = [k for k, _l, _s in pg.case_list("equipment")]
        self.assertEqual(equipment, [
            "equip_rescue", "equip_office_battalion", "equip_office_squad", "equip_printer",
            "equip_computer", "equip_cabinet", "equip_ems_office", "equip_station_kitchen",
        ])
        self.assertEqual(activity + training + equipment, CASE_KEYS)

    def test_original_totals_are_preserved(self):
        expected = {
            "honor": (346000, 240000), "study_tour": (144000, 100000), "culture_edu": (78200, 40000),
            "vehicle_fire": (24500, 20000), "rehab_bls": (78600, 50000), "mountain_rescue": (20160, 20000),
            "car_rescue": (21300, 20000), "rope_two_days": (23900, 20000), "water_rescue": (30500, 20000),
            "mountain_three_days": (86750, 60000),
            "award_dinner": (48000, 20000), "env_study": (20000, 20000),
            "equip_rescue": (97423, 97423),
            "equip_office_battalion": (149984, 149984), "equip_office_squad": (50000, 50000),
            "equip_printer": (30000, 30000), "equip_computer": (145160, 145000),
            "equip_cabinet": (100000, 100000), "equip_ems_office": (150000, 150000),
            "equip_station_kitchen": (60000, 60000),
        }
        for key, (total, subsidy) in expected.items():
            ctx = pg.case_context(key, TODAY)
            self.assertEqual(ctx.total, total, key)
            self.assertEqual(ctx.subsidy, subsidy, key)
            self.assertEqual(sum(i["subsidy"] for i in ctx.items), subsidy, key)

    def test_each_case_passes_without_errors_and_exports(self):
        # 這兩案的原始資料桌數超過「每桌 10 人、多 10%」且沒寫人數來源，保留原貌當作提醒範例，
        # 只允許出現桌餐這一項紅字（辦理單位應詳實列出參加人數）。
        table_meal_examples = {"rehab_bls", "award_dinner"}
        for key in CASE_KEYS:
            ctx = pg.case_context(key, TODAY)
            errors = _titles(pg.check_plan(ctx, today=TODAY), pg.ERROR)
            expected = ["「便餐」數量與人數不相符"] if key in table_meal_examples else []
            self.assertEqual(errors, expected, key)
            self.assertGreater(len(pg.build_docx(ctx)), 1000)
            self.assertGreater(len(pg.build_xlsx(ctx)), 1000)
            self.assertEqual(ctx.plan_type, pg.case_inputs(key, TODAY)["plan_type"])

    def test_training_cases_have_schedule_and_no_award(self):
        for key in ("vehicle_fire", "rehab_bls", "mountain_rescue", "car_rescue",
                    "rope_two_days", "water_rescue", "mountain_three_days"):
            ctx = pg.case_context(key, TODAY)
            self.assertEqual(ctx.plan_type, "training", key)
            self.assertGreaterEqual(len(ctx.courses), 4, key)
            self.assertNotIn("沒有課程表", _titles(pg.check_plan(ctx, today=TODAY)), key)


    def test_honor_case_over_150k_needs_procurement_basis(self):
        ctx = pg.case_context("honor", TODAY)
        self.assertTrue(ctx.procurement_basis)
        self.assertNotIn("尚未填寫採購法依據", _titles(pg.check_plan(ctx, today=TODAY), pg.ERROR))
        self.assertIn("政風室", pg.meet_text(ctx))
        self.assertIn(ctx.procurement_basis, "\n".join(pg.submission_body(ctx)))
        empty = pg.case_context("honor", TODAY)
        empty.procurement_basis = ""
        self.assertIn("總經費超過 15 萬元，尚未填寫採購法依據", _titles(pg.check_plan(empty, today=TODAY), pg.ERROR))
        self.assertEqual(ctx.courses, [])

    def test_study_and_culture_cases_have_schedules(self):
        self.assertGreaterEqual(len(pg.case_context("study_tour", TODAY).courses), 6)
        self.assertGreaterEqual(len(pg.case_context("culture_edu", TODAY).courses), 6)

    def test_study_case_has_no_bundled_fuel_toll(self):
        ctx = pg.case_context("study_tour", TODAY)
        self.assertEqual([i for i in ctx.items if pg._no_subsidy_words(i)], [])
        self.assertEqual([f for f in pg.check_plan(ctx, today=TODAY) if "油資" in f.title], [])

    def test_dates_are_relative_to_today(self):
        data = pg.case_inputs("study_tour", TODAY)
        self.assertGreaterEqual(data["start"], pg.earliest_activity_date(TODAY))
        self.assertEqual((data["end"] - data["start"]).days, 1)
        self.assertEqual(data["year"], TODAY.year - 1911)

    def test_cases_contain_no_personal_data(self):
        blob = ""
        for key in CASE_KEYS:
            data = pg.case_inputs(key, TODAY)
            data = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in data.items()
                    if k not in ("items", "courses", "subsidy")}
            blob += json.dumps(data, ensure_ascii=False)
            blob += json.dumps([[i["name"], i["use"]] for i in pg.case_inputs(key, TODAY)["items"]], ensure_ascii=False)
            blob += json.dumps([[c["content"], c["teacher"]] for c in pg.case_inputs(key, TODAY)["courses"]],
                               ensure_ascii=False)
            self.assertEqual(pg.case_context(key, TODAY).roster, [])
        self.assertIsNone(re.search(r"[A-Z][12]\d{8}", blob), "不得含身分證字號")
        self.assertIsNone(re.search(r"0\d{1,2}-?\d{6,8}", blob), "不得含電話")
        self.assertIsNone(re.search(r"\d{6,}", blob.replace("000", "")), "不得含案號、發文字號")
        for word in ("廖昱翔", "林威宇", "林顯峯", "盧東發", "管建興", "吳秀華", "高美珠", "楊招信"):
            self.assertNotIn(word, blob)
        self.assertNotIn("嘉獎", blob)

    def test_fresh_dict_each_call(self):
        a = pg.case_inputs("honor", TODAY)
        a["items"].append({"name": "x"})
        self.assertEqual(len(pg.case_inputs("honor", TODAY)["items"]), 8)

    def test_submission_form_same_wording_for_activity_and_training(self):
        """申請陳報單比照 115 年大豐分隊：主旨「…陳請核示。」，陳報內容一～四點，預設不敘獎。"""
        for key in CASE_KEYS:
            ctx = pg.case_context(key, TODAY)
            subject = pg.submission_subject(ctx)
            body = pg.submission_body(ctx)
            joined = "".join(body)
            self.assertTrue(subject.startswith("有關本局辦理"), key)
            self.assertTrue(subject.endswith("，陳請核示。"), key)
            self.assertIn(f"「{ctx.title2}」", subject, key)   # 「」內＝補捐單申請補助案件名稱
            self.assertEqual([line[:2] for line in body], ["一、", "二、", "三、", "四、"], key)
            if ctx.plan_type == "equipment":
                self.assertTrue(body[0].endswith("爰提報本需求案。"), key)
                self.assertIn(f"經費合計約新台幣{int(ctx.total):,}元整", body[1], key)
            else:
                self.assertTrue(body[0].endswith(f"辦理{ctx.activity}。"), key)
                if ctx.start and ctx.end:
                    self.assertIn(ctx.date_text, body[0], key)
                self.assertIn(f"辦理本案所需經費計約新台幣{int(ctx.total):,}元整", body[1], key)
            self.assertIn("擬由", body[1], key)
            self.assertTrue(body[2].startswith("三、檢陳臺東縣消防局辦理「"), key)
            self.assertTrue(body[2].endswith("等資料各1份。"), key)
            self.assertTrue(body[3].startswith("四、陳核後移請業務單位"), key)
            self.assertNotIn("嘉獎", joined, key)
            self.assertNotIn("人事室", pg.meet_text(ctx), key)
            self.assertGreater(len(pg.build_submission_docx(ctx)), 2000, key)

    def test_submission_form_without_self_fund_omits_rest_clause(self):
        ctx = pg.case_context("env_study", TODAY)
        self.assertLess(ctx.self_fund, 0.5)
        self.assertNotIn("餘不足經費自籌", "".join(pg.submission_body(ctx)))
        self.assertNotIn("不足部分", pg.fund_text(ctx))
        ctx = pg.case_context("honor", TODAY)
        self.assertIn("，餘不足經費自籌（詳經費概算表）。", pg.submission_body(ctx)[1])

    def test_training_submission_lists_safety_checklist_and_default_meet(self):
        ctx = pg.case_context("rehab_bls", TODAY)
        body = pg.submission_body(ctx)
        self.assertIn("課程表、人員名冊、臺東縣議員建議補助活動類案件建議表及臺東縣消防局訓練安全計畫與檢核表等資料各1份。",
                      body[2])
        self.assertIn("於" + ctx.date_text, body[0])
        self.assertEqual(pg.meet_text(ctx), "緊急救護科、民力運用及訓練科、綜合企劃暨安全衛生科、會計室")   # 救護科主辦，訓練類加會民力科（職安）


class MultiSourceAndEquipmentTests(unittest.TestCase):
    def _mixed(self):
        data = pg.case_inputs("rehab_bls", TODAY)
        data["sources"] = [
            {"kind": "councilor", "names": "林", "amount": 30000},
            {"kind": "rep", "names": "陳", "township": "卑南鄉公所", "amount": 20000},
        ]
        data["awards"] = [{"role": "大隊督辦人員", "count": 2, "kind": "嘉獎", "times": 1},
                          {"role": "分隊承辦人員", "count": 1, "kind": "嘉獎", "times": 2}]
        return pg.context_from_inputs(data, "training")

    def test_sources_sum_to_subsidy_and_each_item_remark_names_every_source(self):
        ctx = self._mixed()
        self.assertEqual(ctx.subsidy, 50000)
        self.assertEqual(sum(i["subsidy"] for i in ctx.items), 50000)
        for item in ctx.items:
            self.assertAlmostEqual(sum(a for _l, a in item["by_source"]), item["subsidy"], places=6)
            self.assertNotIn("支應", item["remark"])             # 備註不顯示各來源金額
            self.assertNotIn("元由", item["remark"])
        by_label = {}
        for item in ctx.items:
            for label, amount in item["by_source"]:
                by_label[label] = by_label.get(label, 0) + amount
        self.assertEqual(by_label, {"議員建議補助款": 30000, "卑南鄉公所代表建議補助款": 20000})

    def test_mixed_source_texts_and_attachments(self):
        ctx = self._mixed()
        fund = pg.fund_text(ctx)
        self.assertIn("臺東縣議會林議員建議縣府補助新臺幣參萬元整", fund)
        self.assertIn("臺東縣卑南鄉民代表會陳代表建議卑南鄉公所補助新臺幣貳萬元整", fund)
        body = pg.submission_body(ctx)
        self.assertIn("同時向多個機關申請補（捐）助，經費來源計2筆如下", body[1])
        self.assertIn("（一）臺東縣議會林議員建議縣府補助經費新台幣30,000元整。", body)
        self.assertIn("（二）臺東縣卑南鄉民代表會陳代表建議卑南鄉公所補助新台幣20,000元整。", body)
        self.assertIn(pg.MULTI_SOURCE_NOTE, pg.fund_paras(ctx))
        self.assertEqual(pg.fund_paras(ctx)[1], "（一）臺東縣議會林議員建議縣府補助新臺幣參萬元整。")
        self.assertIn(pg.MULTI_SOURCE_NOTE, pg.markdown_preview(ctx))
        self.assertIn("臺東縣議員建議補助活動類案件建議表、115年卑南鄉代表建議補助活動、工程或設備類案件建議表及"
                      "臺東縣消防局訓練安全計畫與檢核表等資料各1份。", next(x for x in body if x.startswith("三、")))
        self.assertTrue(pg.submission_subject(ctx).endswith("，陳請核示。"))

    def test_single_source_keeps_old_wording(self):
        ctx = pg.case_context("honor", TODAY)
        self.assertEqual(len(ctx.sources), 1)
        self.assertIn("王議員、李議員建議縣府補助新臺幣貳拾肆萬元整", pg.fund_text(ctx))
        for item in ctx.items:
            self.assertNotIn("代表", item["remark"])

    def test_rep_only_source_goes_through_battalion(self):
        data = pg.case_inputs("honor", TODAY)
        data["sources"] = [{"kind": "rep", "names": "", "township": "", "amount": 240000}]
        ctx = pg.context_from_inputs(data, "activity")
        self.assertIn("ＯＯ公所", pg.fund_text(ctx))
        self.assertIn("大隊", pg.issuing_note(ctx))
        self.assertIn("民力運用及訓練科主辦", pg.issuing_note(pg.case_context("honor", TODAY)))

    def test_awards_add_clause_and_personnel_office(self):
        ctx = self._mixed()
        body = pg.submission_body(ctx)
        self.assertTrue(any(line.startswith("四、本案辦理完竣相關出力人員依本局「消防專業人員獎懲標準表」規定辦理獎懲作業。") for line in body))
        self.assertIn("（一）大隊督辦人員2名：嘉獎1次。", body)
        self.assertIn("（二）分隊承辦人員1名：嘉獎2次。", body)
        self.assertTrue(body[-1].startswith("五、陳核後"))
        self.assertEqual(pg.meet_text(ctx).split("、")[-2:], ["人事室", "會計室"])
        self.assertNotIn("嘉獎", pg.markdown_preview(ctx))
        self.assertEqual(pg.normalize_awards([{"role": "", "count": 1, "times": 1}, {"role": "x", "count": 0, "times": 1}]), [])

    def test_equipment_type_sections_and_rules(self):
        ctx = pg.case_context("equip_rescue", TODAY)
        self.assertEqual(ctx.title2, "○○義消分隊115年度購置救災設備及後勤照護設備計畫")
        heads = [h for h, _ in pg.sections(ctx)]
        self.assertEqual(heads, ["緣由", "目的", "辦理單位", "設置地點", "使用單位", "購置項目", "預計完成日期",
                                 "購置經費", "驗收及管理", "其他"])
        findings = pg.check_plan(ctx, today=TODAY)
        titles = [f.title for f in findings]
        self.assertIn("設備類不適用「自籌款 30%」規定", titles)
        self.assertEqual(_titles(findings, pg.ERROR), [])
        self.assertNotIn("餐費、宣導品及紀念品未超過總經費 50%", titles)
        self.assertNotIn("沒有課程表", titles)
        body = pg.submission_body(ctx)
        self.assertIn("辦理本案所需行動冰箱1台、移動式發電機1台", body[1])
        self.assertTrue(body[1].endswith("（詳建議表）。"))
        self.assertIn("經費概算表、估價單、設備類案件申請審核表、公職人員利益衝突迴避法之身分關係揭露表、辦公處所（內、外、門牌）照片及臺東縣議員建議補助工程或設備類案件建議表等資料各1份。", body[2])
        self.assertEqual(pg.meet_text(ctx), "災害搶救科、綜合企劃暨安全衛生科、會計室")   # 救災器材金額較高

    def test_equipment_allows_equipment_kind_but_activity_still_rejects_it(self):
        ctx = pg.case_context("equip_rescue", TODAY)
        self.assertNotIn("活動類補助款不得用於資本門（購置設備）", _titles(pg.check_plan(ctx, today=TODAY), pg.ERROR))
        data = pg.case_inputs("honor", TODAY)
        data["items"].append({"name": "發電機", "kind": "設備購置", "qty": 1, "unit": "台", "price": 1000, "use": "x"})
        act = pg.context_from_inputs(data, "activity")
        self.assertIn("活動類補助款不得用於資本門（購置設備）", _titles(pg.check_plan(act, today=TODAY), pg.ERROR))

    def test_equipment_warns_on_personal_gear_and_meals(self):
        data = pg.case_inputs("equip_rescue", TODAY)
        data["items"] += [
            {"name": "個人制服", "kind": "設備購置", "qty": 1, "unit": "件", "price": 1000, "use": "x"},
            {"name": "便當", "kind": "餐費", "qty": 1, "unit": "份", "price": 100, "use": "x"},
        ]
        findings = pg.check_plan(pg.context_from_inputs(data, "equipment"), today=TODAY)
        self.assertIn("設備類不得採購個人服裝", _titles(findings, pg.ERROR))
        self.assertIn("設備類概算表出現餐費或紀念品", _titles(findings, pg.WARN))
        safe = pg.case_inputs("equip_rescue", TODAY)
        safe["items"].append({"name": "救生衣", "kind": "設備購置", "qty": 2, "unit": "件", "price": 800, "use": "水域訓練共同使用"})
        safe_hit = pg.check_plan(pg.context_from_inputs(safe, "equipment"), today=TODAY)
        self.assertNotIn("設備類不得採購個人服裝", _titles(safe_hit, pg.ERROR))

    def test_equipment_docx_and_xlsx_have_no_schedule(self):
        from docx import Document
        from openpyxl import load_workbook
        ctx = pg.case_context("equip_rescue", TODAY)
        text = "\n".join(p.text for p in Document(io.BytesIO(pg.build_docx(ctx))).paragraphs)
        self.assertIn("購置項目", text)
        self.assertNotIn("課程表", text)
        self.assertEqual(load_workbook(io.BytesIO(pg.build_xlsx(ctx))).sheetnames, ["經費概算表"])


class SubmissionFormatTests(unittest.TestCase):
    """申請陳報單格式（比照關山分隊陳報單）與獎懲標準。"""

    def _equip(self):
        ctx = pg.case_context("equip_rescue", TODAY)
        ctx.org_battalion, ctx.org_unit, ctx.unit = "台東大隊", "台東分隊", "臺東義消分隊"
        ctx.sources = pg.normalize_sources([{"kind": "councilor", "names": "陳志峰", "amount": ctx.subsidy}])
        ctx.award_basis = "amount"
        return ctx

    def test_matches_real_sample_sentences(self):
        """對照 115 年大豐分隊設備類陳報單的句型與版面。"""
        from docx import Document
        ctx = self._equip()
        self.assertEqual(pg.org_title(ctx), "臺東縣消防局臺東大隊臺東分隊")
        self.assertEqual(pg.submission_subject(ctx), "有關本局辦理「臺東義消分隊115年度購置救災設備及後勤照護設備計畫」案，陳請核示。")
        body = pg.submission_body(ctx)
        self.assertTrue(body[0].startswith("一、為"))
        self.assertTrue(body[0].endswith("擬購置救災設備及後勤照護設備，爰提報本需求案。"))
        self.assertIn("經費合計約新台幣97,423元整，擬由臺東縣議會議員陳志峰建議縣府補助經費新台幣97,423元整（詳建議表）。", body[1])
        self.assertTrue(body[2].startswith("三、檢陳臺東縣消防局辦理「臺東義消分隊115年度購置救災設備及後勤照護設備計畫」、經費概算表"))
        self.assertEqual(body[3], "四、本案辦理完竣相關出力人員依本局「消防專業人員獎懲標準表」規定辦理獎懲作業。")
        self.assertEqual(body[4:7], ["（一）單位主管1名：嘉獎1次。", "（二）承辦人員1名：嘉獎1次。", "（三）協辦人員2名：嘉獎1次。"])
        self.assertEqual(body[7], "五、陳核後移請業務單位依規定程序辦理後續建議表用印暨發文報府彙核等相關事宜。")
        self.assertEqual(pg.meet_text(ctx), "災害搶救科、綜合企劃暨安全衛生科、人事室、會計室")
        raw = pg.build_submission_docx(ctx)
        doc = Document(io.BytesIO(raw))
        sec = doc.sections[0]
        self.assertAlmostEqual(sec.page_width.cm, 21.0, places=1)       # A4
        self.assertAlmostEqual(sec.left_margin.cm, 2.2, places=1)
        self.assertEqual(len(doc.tables), 1)
        t = doc.tables[0]
        self.assertEqual((len(t.rows), len(t.columns)), (6, 7))
        cells = [c.text for row in t.rows for c in row.cells]
        text = "\n".join(cells)
        self.assertIn("臺東縣消防局臺東大隊臺東分隊陳報單", cells[0])
        self.assertRegex(text, r"中華民國\d{3}年\d{2}月\d{2}日")
        self.assertIn(pg.SUBMISSION_DOC_NO, text)
        self.assertEqual(t.rows[2].cells[0].text, "主旨")
        self.assertEqual(t.rows[3].cells[0].text, "陳\n報\n內\n容")
        self.assertIn("敬會　災害搶救科　綜合企劃暨安全衛生科　人事室　會計室", t.rows[3].cells[1].text)
        self.assertEqual(t.rows[4].cells[0].text, "敬陳\n　　局長")
        self.assertEqual([c.text for c in t.rows[5].cells], ["承辦人", "承辦人", "", "分隊長", "", "大隊長", ""])

    def test_battalion_account_header_and_wording(self):
        ctx = self._equip()
        ctx.org_unit = ""
        self.assertEqual(pg.org_title(ctx), "臺東縣消防局臺東大隊")
        self.assertEqual(pg.submission_subject(ctx), "有關本局辦理「臺東義消分隊115年度購置救災設備及後勤照護設備計畫」案，陳請核示。")
        self.assertEqual(pg.submission_signoff_labels(ctx), ["承辦人", "單位主管", "大隊長"])
        ctx.org_battalion = ""
        self.assertEqual(pg.org_title(ctx), "臺東縣消防局○○大隊○○分隊")

    def test_councilor_call(self):
        self.assertEqual(pg._councilor_call("陳志峰"), "陳議員志峰")
        self.assertEqual(pg._councilor_call("陳志峰議員、王明"), "陳議員志峰、王議員明")
        self.assertEqual(pg._councilor_call("歐陽志峰"), "歐陽議員志峰")
        self.assertEqual(pg._councilor_call(""), "ＯＯ議員")
        self.assertEqual(pg._councilor_call("Kacaw"), "Kacaw議員")

    def test_award_by_amount_tiers(self):
        cases = {19999: "", 20000: "達兩萬元以上，未達五萬元者承辦人嘉獎1次；協辦人員(至多2名)嘉獎1次", 49999: "達兩萬元以上，未達五萬元",
                 50000: "達五萬元至十萬元以下者", 99999: "達五萬元至十萬元以下者",
                 100000: "達十萬元至三十萬元以下者單位主管及承辦人嘉獎2次；協辦人員(至多2名)嘉獎2次",
                 299999: "達十萬元至三十萬元以下者", 300000: "達三十萬元以上者單位主管及承辦人記功1次；協辦人員(至多2名)嘉獎2次"}
        for amount, expect in cases.items():
            got = pg.award_by_amount(amount)
            if expect:
                self.assertIn(expect, got, amount)
                self.assertTrue(got.startswith("為激勵案內辛勞人員，籌劃本案各項相關行政事宜，俟全案完備結案後，依本局消防專業人員獎懲標準表，擬予以"))
            else:
                self.assertEqual(got, "")

    def test_award_by_days(self):
        d = date(2026, 12, 1)
        self.assertIn("達三日以上者承辦人嘉獎2次；單位主管嘉獎2次；協辦人員嘉獎1次", pg.award_by_days(d, date(2026, 12, 3)))
        self.assertIn("在二日內者承辦人嘉獎2次；單位主管嘉獎1次；協辦人員嘉獎1次", pg.award_by_days(d, date(2026, 12, 2)))
        self.assertIn("在一日內者承辦人嘉獎2次；單位主管嘉獎1次；協辦人員嘉獎1次", pg.award_by_days(d, d))
        self.assertEqual(pg.award_by_days(None, d), "")
        self.assertEqual(pg.award_by_days(d, date(2026, 11, 1)), "")

    def test_award_basis_switches_and_adds_personnel_office(self):
        ctx = pg.case_context("honor", TODAY)                      # 補助 24 萬，單日活動
        self.assertEqual(pg.award_text(ctx), "")                    # 預設不敘獎
        self.assertNotIn("人事室", pg.meet_text(ctx))
        ctx.award_basis = "amount"
        self.assertIn("達十萬元至三十萬元以下者", pg.award_text(ctx))
        self.assertIn("人事室", pg.meet_text(ctx))
        body = pg.submission_body(ctx)
        self.assertIn("（一）單位主管1名：嘉獎2次。", body)
        self.assertIn("（二）承辦人員1名：嘉獎2次。", body)
        self.assertIn("（三）協辦人員2名：嘉獎2次。", body)
        ctx.award_basis = "days"                                     # 參考資料：1 日，主管 1、承辦 2、協辦 1
        self.assertIn("在一日內者", pg.award_text(ctx))
        self.assertEqual(pg.award_breakdown(ctx), [("單位主管", 1, "嘉獎", 1), ("承辦人員", 1, "嘉獎", 2),
                                                   ("協辦人員", 2, "嘉獎", 1)])
        ctx.award_basis = "none"
        self.assertEqual(pg.award_text(ctx), "")
        self.assertEqual(len(pg.submission_body(ctx)), 4)

    def test_equipment_has_no_day_based_award(self):
        ctx = self._equip()
        ctx.award_basis = "days"
        self.assertEqual(pg.award_text(ctx), "")

    def test_self_fund_wording_uses_yuan_zheng(self):
        ctx = pg.case_context("honor", TODAY)
        text = pg.submission_body(ctx)[1]
        self.assertIn(f"新台幣{int(ctx.total):,}元整", text)
        self.assertIn("建議縣府補助經費新台幣240,000元整", text)
        self.assertNotIn("萬", text.split("。")[0])


class QuantityAndCaseNumberTests(unittest.TestCase):
    """名冊（參加）人數與便當、飲品、耗材數量要合理對應；案號會印在文件上。"""

    def _ctx(self, items, headcount=30, roster=None, plan_type="training", case="rehab_bls"):
        data = pg.case_inputs(case, TODAY)
        data["headcount"] = headcount
        data["items"] = items
        ctx = pg.context_from_inputs(data, plan_type)
        if roster is not None:
            ctx.roster = roster
        return ctx

    def _meal(self, qty, use, name="便當"):
        return [{"name": name, "kind": "餐費", "qty": qty, "unit": "份", "price": 100, "use": use},
                {"name": "紅布條", "kind": "一般", "qty": 1, "unit": "條", "price": 1000, "use": "背景布條"}]

    def _titles(self, ctx, level):
        return [f.title for f in pg.check_plan(ctx, today=TODAY) if f.level == level]

    def test_meal_far_above_headcount_is_an_error_without_explanation(self):
        ctx = self._ctx(self._meal(100, "供訓練人員用餐"), headcount=30)
        self.assertIn("「便當」數量與人數不相符", self._titles(ctx, pg.ERROR))

    def test_meal_with_quantity_source_in_note_passes(self):
        ctx = self._ctx(self._meal(100, "學員30人＋工作人員10人＋來賓60人，午餐及晚餐"), headcount=30)
        self.assertNotIn("「便當」數量與人數不相符", self._titles(ctx, pg.ERROR))
        self.assertIn("「便當」數量超過人數基準，已於用途說明註明來源", self._titles(ctx, pg.OK))

    def test_lunch_plus_dinner_is_two_meals_per_person(self):
        for name, use in (("午晚餐便當", "用餐"), ("便當", "供午餐及晚餐"), ("便當", "午、晚餐"), ("便當", "供訓練人員中餐及晚餐")):
            ctx = self._ctx(self._meal(100, use, name), headcount=50)
            self.assertNotIn("「%s」數量與人數不相符" % name, self._titles(ctx, pg.ERROR), (name, use))
        ctx = self._ctx(self._meal(100, "午餐"), headcount=50)               # 只有午餐，100 份就偏多
        self.assertIn("「便當」數量與人數不相符", self._titles(ctx, pg.ERROR))
        self.assertEqual(pg._meals_in("午晚餐"), (2, "午餐＋晚餐"))
        self.assertEqual(pg._meals_in("早餐、午餐及晚餐")[0], 3)
        self.assertEqual(pg._meals_in("便當")[0], 1)

    def test_uses_larger_of_roster_and_headcount(self):
        """名冊可能只填了一部分，人數取名冊與參加人數較大者。"""
        roster = [{"unit": "x", "title": "y", "name": f"人{n}"} for n in range(10)]
        ctx = self._ctx(self._meal(30, "用餐"), headcount=50, roster=roster)
        self.assertNotIn("「便當」數量與人數不相符", self._titles(ctx, pg.ERROR))
        roster = [{"unit": "x", "title": "y", "name": f"人{n}"} for n in range(20)]
        ctx = self._ctx(self._meal(40, "用餐"), headcount=10, roster=roster)
        self.assertIn("「便當」數量與人數不相符", self._titles(ctx, pg.ERROR))
        self.assertIn("名冊 20 人", [f.detail for f in pg.check_plan(ctx, today=TODAY)
                                   if f.title == "「便當」數量與人數不相符"][0])

    def test_table_meal_ten_per_table_with_ten_percent_margin(self):
        def table(qty):
            return [{"name": "便餐", "kind": "餐費", "qty": qty, "unit": "桌", "price": 3000, "use": "午餐"}]
        roster = [{"unit": "x", "title": "y", "name": "甲"}, {"unit": "x", "title": "y", "name": "乙"}]
        ctx = self._ctx(table(29), headcount=290, roster=roster)            # 名冊只填 2 人，參加 290 人
        self.assertEqual([f.title for f in pg.check_plan(ctx, today=TODAY) if "便餐" in f.title and f.level != pg.OK], [])
        ctx = self._ctx(table(32), headcount=290)                           # 基準 29 桌，29×1.1＝31.9 進位為 32
        self.assertIn("「便餐」桌數在 10% 餘裕內", [f.title for f in pg.check_plan(ctx, today=TODAY)])
        ctx = self._ctx(table(33), headcount=290)
        hit = [f for f in pg.check_plan(ctx, today=TODAY) if f.title == "「便餐」數量與人數不相符"]
        self.assertEqual(hit[0].level, pg.ERROR)
        self.assertIn("每桌以 10 人計，基準 29，上限約 32", hit[0].detail)
        ctx = self._ctx(table(4), headcount=30)                             # 小規模：基準 3 桌，進位後可到 4 桌
        self.assertIn("「便餐」桌數在 10% 餘裕內", [f.title for f in pg.check_plan(ctx, today=TODAY)])
        ctx = self._ctx(table(5), headcount=30)
        self.assertIn("「便餐」數量與人數不相符", [f.title for f in pg.check_plan(ctx, today=TODAY) if f.level == pg.ERROR])

    def test_multi_day_scales_the_allowance(self):
        data = pg.case_inputs("rehab_bls", TODAY)
        data["start"], data["end"] = date(2026, 12, 11), date(2026, 12, 12)
        data["headcount"] = 30
        data["items"] = self._meal(60, "午餐")
        ctx = pg.context_from_inputs(data, "training")
        self.assertEqual(ctx.days, 2)
        self.assertNotIn("「便當」數量與人數不相符", self._titles(ctx, pg.ERROR))

    def test_drinks_and_goods_are_warnings_not_errors(self):
        items = [{"name": "礦泉水", "kind": "一般", "qty": 300, "unit": "瓶", "price": 10, "use": "飲用"},
                 {"name": "毛巾", "kind": "一般", "qty": 100, "unit": "條", "price": 30, "use": "發給學員"}]
        ctx = self._ctx(items, headcount=30)
        warns = self._titles(ctx, pg.WARN)
        self.assertIn("「礦泉水」數量與人數不相符", warns)
        self.assertIn("「毛巾」數量與人數不相符", warns)
        self.assertNotIn("「礦泉水」數量與人數不相符", self._titles(ctx, pg.ERROR))

    def test_reasonable_quantities_get_an_ok_line(self):
        ctx = self._ctx(self._meal(30, "供訓練人員午餐"), headcount=30)
        self.assertIn("餐點與耗材數量與人數相符", self._titles(ctx, pg.OK))

    def test_any_meal_above_headcount_gets_a_reminder(self):
        use = "供學員午餐"
        for qty, expect in ((30, None), (31, "「便當」數量比人數基準多"), (33, "「便當」數量比人數基準多"),
                            (34, "「便當」數量與人數不相符"), (100, "「便當」數量與人數不相符")):
            ctx = self._ctx(self._meal(qty, use), headcount=30)
            found = [f for f in pg.check_plan(ctx, today=TODAY) if f.title.startswith("「便當」")]
            if expect is None:
                self.assertEqual(found, [], qty)
            else:
                self.assertEqual([f.title for f in found], [expect], qty)
        mild = self._ctx(self._meal(33, use), headcount=30)
        self.assertFalse([t for t in self._titles(mild, pg.ERROR) if t.startswith("「便當」")])   # 只多一點：提醒，不擋下
        self.assertIn("「便當」數量比人數基準多", self._titles(mild, pg.WARN))

    def test_note_with_people_count_clears_a_mild_overage_too(self):
        ctx = self._ctx(self._meal(33, "學員30人＋工作人員3人，午餐"), headcount=30)
        titles = [f.title for f in pg.check_plan(ctx, today=TODAY)]
        self.assertNotIn("「便當」數量比人數基準多", titles)
        self.assertIn("「便當」數量超過人數基準，已於用途說明註明來源", titles)

    def test_table_meals_are_checked_with_a_looser_rule(self):
        def table(qty, headcount):
            items = [{"name": "便餐", "kind": "餐費", "qty": qty, "unit": "桌", "price": 4000, "use": "晚餐"},
                     {"name": "紅布條", "kind": "一般", "qty": 1, "unit": "條", "price": 1000, "use": "布條"}]
            ctx = self._ctx(items, headcount=headcount)
            return [(f.level, f.title) for f in pg.check_plan(ctx, today=TODAY) if f.title.startswith("「便餐」")]
        self.assertEqual(table(3, 25), [])                                    # 25 人 3 桌（每桌 10 人），正常
        self.assertEqual(table(11, 100), [(pg.OK, "「便餐」桌數在 10% 餘裕內")])  # 100 人 11 桌：多 10% 內
        self.assertEqual(table(7, 30), [(pg.ERROR, "「便餐」數量與人數不相符")])  # 30 人 7 桌：上限 4 桌

    def test_meal_use_options_follow_the_plan_dates(self):
        d1, d2 = date(2026, 12, 12), date(2026, 12, 13)
        self.assertEqual(pg.meal_use_options(d1, d1),
                         ["115年12月12日中餐", "115年12月12日晚餐", "115年12月12日中餐及晚餐"])
        opts = pg.meal_use_options(d1, d2)
        self.assertEqual(len(opts), 6)
        self.assertIn("115年12月13日晚餐", opts)
        self.assertEqual(pg.meal_use_options(None, None), ["中餐", "晚餐", "中餐及晚餐"])
        self.assertEqual(pg.meal_use_options(d1, date(2027, 6, 1)), ["中餐", "晚餐", "中餐及晚餐"])   # 期間太長不展開

    def test_meal_rows_are_forced_into_the_dropdown_choices(self):
        d = date(2026, 12, 12)
        rows = [
            {"項目": "午餐", "類別": "餐費", "數量": 25, "單位": "份", "單價": 100, "用途說明": "25人午餐"},
            {"項目": "晚餐便餐", "類別": "餐費", "數量": 3, "單位": "桌", "單價": 3500, "用途說明": "供午餐及晚餐"},
            {"項目": "便當", "類別": "餐費", "數量": 30, "單位": "", "單價": 100, "用途說明": "115年12月12日晚餐"},
            {"項目": "紅布條", "類別": "一般", "數量": 1, "單位": "條", "單價": 1000, "用途說明": "背景"},
            {"項目": "", "類別": "餐費", "數量": 0, "單位": "", "單價": 0, "用途說明": ""},
        ]
        out = pg.normalize_meal_rows(rows, d, d)
        self.assertEqual((out[0]["項目"], out[0]["用途說明"], out[0]["數量說明"]), ("便當", "115年12月12日中餐", "25人午餐"))
        self.assertEqual((out[1]["項目"], out[1]["用途說明"]), ("便餐", "115年12月12日中餐及晚餐"))
        self.assertEqual((out[2]["用途說明"], out[2]["單位"]), ("115年12月12日晚餐", "份"))   # 已是選項：不動；空單位補預設
        self.assertEqual((out[3]["項目"], out[3]["用途說明"]), ("紅布條", "背景"))               # 非餐費原樣
        self.assertEqual(out[4]["用途說明"], "")                                                  # 空白列不亂填
        for r in out[:3]:
            self.assertIn(r["項目"], pg.MEAL_NAMES)
            self.assertIn(r["用途說明"], pg.meal_use_options(d, d))

    def test_shifted_meal_dates_still_match_the_dropdown_options(self):
        from datetime import timedelta
        d = date(2026, 12, 12)
        opts = pg.meal_use_options(d + timedelta(days=-5), d + timedelta(days=-5))          # 12/07：個位數日
        shifted = pg.shift_roc_dates("115年12月12日中餐及晚餐；25人", timedelta(days=-5))
        self.assertEqual(shifted, "115年12月07日中餐及晚餐；25人")
        self.assertIn("115年12月07日中餐及晚餐", opts)
        self.assertEqual(pg.shift_roc_dates("115年1月3日晚餐", timedelta(days=30)), "115年02月02日晚餐")
        self.assertEqual(pg.shift_roc_dates("沒有日期", timedelta(days=3)), "沒有日期")
        self.assertEqual(pg.shift_roc_dates("115年2月30日中餐", timedelta(days=1)), "115年2月30日中餐")   # 不合法日期不動

    def test_meal_use_and_note_are_merged_into_the_remark(self):
        self.assertEqual(pg.merge_meal_use("115年12月12日中餐", ""), "115年12月12日中餐")
        self.assertEqual(pg.merge_meal_use("115年12月12日中餐", "學員30人＋工作人員5人"),
                         "115年12月12日中餐；學員30人＋工作人員5人")
        self.assertEqual(pg.merge_meal_use("", "說明"), "說明")

    def test_dated_meal_row_counts_only_that_day(self):
        data = pg.case_inputs("rehab_bls", TODAY)
        data["start"], data["end"] = date(2026, 12, 11), date(2026, 12, 12)
        data["headcount"] = 30
        data["items"] = self._meal(40, "115年12月11日中餐")          # 2 天活動，但這列只算 12/11 一天：30 人 → 超過
        ctx = pg.context_from_inputs(data, "training")
        titles = [f.title for f in pg.check_plan(ctx, today=TODAY)]
        self.assertTrue(any(t.startswith("「便當」數量") for t in titles))
        data["items"] = self._meal(40, "午餐")                      # 沒指定日期：整個期間 2 天，40 份合理
        ctx = pg.context_from_inputs(data, "training")
        self.assertFalse([f for f in pg.check_plan(ctx, today=TODAY) if f.title.startswith("「便當」")])

    def test_equipment_is_not_checked(self):
        ctx = pg.case_context("equip_rescue", TODAY)
        ctx.headcount = 1
        self.assertEqual(pg._quantity_findings(ctx), [])

    def test_remark_has_no_source_or_amount_text(self):
        ctx = pg.case_context("honor", TODAY)
        for item in ctx.items:
            self.assertNotIn("元由", item["remark"])
            self.assertNotIn("支應", item["remark"])
            self.assertEqual(item["remark"], item["use"].strip())

    def test_case_number_printed_on_all_documents(self):
        from docx import Document
        from openpyxl import load_workbook
        ctx = pg.case_context("honor", TODAY)
        for build in (pg.build_docx, pg.build_submission_docx):
            self.assertEqual(Document(io.BytesIO(build(ctx))).sections[0].header.paragraphs[0].text, "")
        ctx.case_no = "115-成-0001"
        for build in (pg.build_docx, pg.build_submission_docx):
            doc = Document(io.BytesIO(build(ctx)))
            self.assertEqual(doc.sections[0].header.paragraphs[0].text, "案件編號：115-成-0001")
        wb = load_workbook(io.BytesIO(pg.build_xlsx(ctx)))
        self.assertEqual(wb.active.oddHeader.right.text, "案件編號：115-成-0001")
        self.assertIn("案件編號：115-成-0001", pg.submission_markdown(ctx))


def pg_case_keys():
    import plan_cases
    return plan_cases.CASE_KEYS


class DeidentificationAndGiftTests(unittest.TestCase):
    def test_plan_type_labels_use_the_same_style(self):
        self.assertEqual([pg.PLAN_TYPES[k]["label"] for k in ("training", "activity", "equipment")],
                         ["訓練類（專業訓練活動）", "活動類（表揚／研習／文康）", "設備類（購置設備）"])

    def test_cases_do_not_name_any_real_unit(self):
        """歷史案例的資料與說明文字不得出現任何分隊、大隊名稱。綠島是員工文康活動的目的地，不是單位。"""
        import json
        import case_accounts as ca
        names = set()
        for bn, units in ca.ORG.items():
            names.add(bn.replace("大隊", ""))
            names.update(u.replace("分隊", "") for u in units)
        names -= {"綠島"}
        names |= {"臺東", "台東"}
        for key in CASE_KEYS:
            blob = json.dumps(plan_cases.build_case(key, TODAY), ensure_ascii=False, default=str)
            for name in names:
                self.assertNotIn(name, blob, f"{key} 資料出現單位名稱 {name}")
        for ptype in ("training", "activity", "equipment"):
            for key, label, summary in pg.case_list(ptype):
                for name in names:
                    self.assertNotIn(name, label + summary, f"{key} 說明出現單位名稱 {name}")

    def test_gift_rows_are_forced_into_promo_or_souvenir(self):
        d = date(2026, 12, 12)
        rows = [
            {"項目": "伴手禮（致贈友隊紀念品）", "類別": "紀念品", "數量": 30, "單位": "", "單價": 500, "用途說明": "致贈"},
            {"項目": "宣導手冊", "類別": "紀念品", "數量": 100, "單位": "本", "單價": 20, "用途說明": "發放"},
            {"項目": "宣導品", "類別": "紀念品", "內容": "環保杯", "數量": 10, "單位": "個", "單價": 50, "用途說明": "發放"},
        ]
        out = pg.normalize_meal_rows(rows, d, d)
        self.assertEqual((out[0]["項目"], out[0]["內容"], out[0]["單位"]), ("紀念品", "伴手禮（致贈友隊紀念品）", "個"))
        self.assertEqual((out[1]["項目"], out[1]["內容"], out[1]["單位"]), ("宣導品", "宣導手冊", "本"))
        self.assertEqual((out[2]["項目"], out[2]["內容"]), ("宣導品", "環保杯"))      # 已符合：不動

    def test_meal_and_gift_cap_summary(self):
        ctx = pg.case_context("study_tour", TODAY)
        sm = pg.meal_gift_summary(ctx)
        self.assertAlmostEqual(sm["cap"], ctx.subsidy * 0.5)                    # 以議員建議補助款的 50% 為上限
        self.assertAlmostEqual(sm["meal_total"], sum(i["total"] for i in ctx.items if i["kind"] == "餐費"))
        self.assertGreater(sm["gift_total"], 0)
        self.assertAlmostEqual(sm["used"], sm["meal_total"] + sm["gift_total"])
        self.assertAlmostEqual(sm["remaining"], sm["cap"] - sm["used"])
        self.assertAlmostEqual(sm["excess"], max(sm["used"] - sm["cap"], 0))
        self.assertAlmostEqual(sm["headroom"], max(sm["cap"] - sm["used"], 0))
        # 不論編列多少，補助款支應這幾項的金額都不超過補助金額 50%，超過的列自籌
        self.assertLessEqual(sm["paid"], ctx.subsidy * 0.5 + 0.5)
        for key in pg_case_keys():
            c = pg.case_context(key, TODAY)
            s = pg.meal_gift_summary(c)
            self.assertLessEqual(s["paid"], c.subsidy * 0.5 + 0.5, key)
        empty = pg.case_context("honor", TODAY)
        empty.items = []
        self.assertEqual(pg.meal_gift_summary(empty)["used"], 0)               # 沒有項目時畫面只顯示說明
        self.assertEqual(pg.meal_gift_summary(empty)["excess"], 0)


if __name__ == "__main__":
    unittest.main()


class LeadUnitTests(unittest.TestCase):
    """主辦單位：依業務權責；只有公所補捐由大隊主辦；同案不同類別以金額高者主辦。"""

    def _equip(self, items, sources=None, unit="成功分隊", battalion="成功大隊"):
        data = pg.case_inputs("equip_rescue", TODAY)
        data["items"] = items
        if sources is not None:
            data["sources"] = sources
        ctx = pg.context_from_inputs(data, "equipment")
        ctx.org_battalion, ctx.org_unit, ctx.unit = battalion, unit, unit
        return ctx

    ITEMS = [{"name": "全身式吊帶", "qty": 1, "unit": "組", "price": 15000, "use": "救援", "kind": "設備購置"},
             {"name": "冷氣", "qty": 1, "unit": "台", "price": 5000, "use": "廳舍", "kind": "設備購置"}]

    def test_higher_amount_category_leads(self):
        ctx = self._equip(self.ITEMS)
        self.assertEqual(pg.lead_suggestion(ctx)[0], "災害搶救科")
        self.assertTrue(pg.meet_text(ctx).startswith("災害搶救科、"))
        ctx.lead_unit = "緊急救護科"   # 分隊改選
        self.assertTrue(pg.meet_text(ctx).startswith("緊急救護科、"))

    def test_township_only_goes_to_own_battalion_with_general_affairs(self):
        rep = [{"kind": "rep", "names": "王大明", "township": "成功鎮公所", "amount": 20000}]
        ctx = self._equip(self.ITEMS, rep)
        self.assertEqual(pg.lead_unit(ctx), "成功大隊")
        meet = pg.meet_text(ctx).split("、")
        self.assertEqual(meet[:2], ["成功大隊", "綜合企劃暨安全衛生科"])
        self.assertEqual(meet[-1], "會計室")
        self.assertIn("成功大隊主辦", pg.issuing_note(ctx))
        self.assertFalse(pg.lead_findings(ctx))
        ctx.lead_unit = "災害搶救科"
        self.assertIn("只有公所補捐，應由大隊主辦", [t for t, _ in pg.lead_findings(ctx)])
        self.assertTrue(any(f.title == "只有公所補捐，應由大隊主辦" for f in pg.check_plan(ctx, today=TODAY)))

    def test_county_source_cannot_be_led_by_battalion(self):
        ctx = self._equip(self.ITEMS)
        ctx.lead_unit = "成功大隊"
        self.assertIn("含縣府補助，應由局本部權責科室主辦", [t for t, _ in pg.lead_findings(ctx)])

    def test_battalion_order_with_award_and_procurement(self):
        rep = [{"kind": "rep", "names": "王大明", "township": "成功鎮公所", "amount": 200000}]
        items = [{"name": "冷氣", "qty": 10, "unit": "台", "price": 30000, "use": "廳舍", "kind": "設備購置"}]
        ctx = self._equip(items, rep)
        ctx.award_basis = "amount"
        self.assertEqual(pg.meet_text(ctx), "成功大隊、綜合企劃暨安全衛生科、人事室、政風室、會計室")

    def test_unit_name_finds_battalion_without_login(self):
        rep = [{"kind": "rep", "names": "", "township": "", "amount": 20000}]
        ctx = self._equip(self.ITEMS, rep, unit="泰源義消分隊", battalion="")
        ctx.org_unit = ""
        self.assertEqual(pg.lead_unit(ctx), "成功大隊")

    def test_draft_carries_lead_unit(self):
        ctx = self._equip(self.ITEMS)
        self.assertEqual(cr.draft_from_plan(ctx)["section_dept"], "災害搶救科")


class FixedCountersignTests(unittest.TestCase):
    def test_activity_led_by_section_still_countersigns_general_affairs_and_accounting(self):
        ctx = pg.case_context("honor", TODAY)
        units = pg.meet_text(ctx).split("、")
        self.assertEqual(units[0], "民力運用及訓練科")
        self.assertEqual(units[1], "綜合企劃暨安全衛生科")
        self.assertEqual(units[-1], "會計室")


class CaseNameTests(unittest.TestCase):
    """計畫名稱＝補捐單「申請補助案件名稱」：只有單位別、年度、類別；計畫書、概算表、陳報單「」內都一致。"""

    def test_wrong_name_from_real_form_is_cleaned(self):
        ctx = pg.case_context("equip_rescue", TODAY)
        ctx.unit = "大豐分隊"
        ctx.name = "臺東縣消防局臺東大隊大豐分隊辦理「115年度大豐義消分隊購置山域裝備」計畫"
        self.assertEqual(ctx.title2, "大豐義消分隊115年度購置山域裝備計畫")
        self.assertIn("活動名稱含有機關或單位名稱，已自動省略", _titles(pg.check_plan(ctx, today=TODAY), pg.WARN))

    def test_same_name_everywhere(self):
        for key in CASE_KEYS:
            ctx = pg.case_context(key, TODAY)
            name = f"「{ctx.title2}」"
            self.assertIn(name, pg.budget_title(ctx), key)
            self.assertIn(name, pg.submission_subject(ctx), key)
            self.assertIn(name, pg.submission_body(ctx)[2], key)
            self.assertIn(name, pg.markdown_preview(ctx), key)
            self.assertNotIn("消防局", ctx.title2, key)
            self.assertNotIn("辦理", ctx.title2, key)
            self.assertEqual(cr.draft_from_plan(ctx)["plan_name"], ctx.title2, key)

    def test_activity_form_name_matches_real_form(self):
        ctx = pg.case_context("rehab_bls", TODAY)
        ctx.unit, ctx.name = "關山分隊", "火災搶救訓練活動"
        self.assertEqual(ctx.title2, "關山義消分隊115年度火災搶救訓練活動計畫")
        ctx.unit = "大豐防宣分隊"
        self.assertTrue(ctx.title2.startswith("大豐防宣分隊115年度"))

    def test_suggestion_form_one_page_per_councilor(self):
        from docx import Document
        ctx = pg.case_context("rehab_bls", TODAY)
        ctx.sources = pg.normalize_sources([{"kind": "councilor", "names": "陳志峰", "amount": 10000},
                                            {"kind": "councilor", "names": "古志成", "amount": 10000},
                                            {"kind": "rep", "names": "林", "township": "關山鎮公所", "amount": 5000}])
        ctx.contact_name, ctx.contact_phone = "賴佑宗", "089-811004"
        self.assertEqual(pg.suggestion_form_title(ctx), "臺東縣議員建議補助活動類案件建議表")
        doc = Document(io.BytesIO(pg.build_suggestion_form_docx(ctx)))
        self.assertEqual(len(doc.tables), 2)
        cells = [c.text for c in doc.tables[0]._cells]
        self.assertIn("臺東縣消防局", cells)
        self.assertIn("93501824", cells)
        self.assertIn(ctx.title2, cells)
        self.assertIn("賴佑宗", cells)
        self.assertTrue(any(pg.SEAL_NOTE in c for c in cells))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("陳議員志峰", text)
        self.assertIn("古議員志成", text)

    def test_equipment_form_title_and_township_only_has_no_form(self):
        ctx = pg.case_context("equip_rescue", TODAY)
        self.assertEqual(pg.suggestion_form_title(ctx), "臺東縣議員建議補助工程或設備類(資本門)案件建議表")
        ctx.sources = pg.normalize_sources([{"kind": "rep", "names": "林", "township": "成功鎮公所", "amount": 5000}])
        self.assertIsNone(pg.build_suggestion_form_docx(ctx))
        self.assertIn("沒有議員建議表", pg.suggestion_form_markdown(ctx))


class EquipmentDocsTests(unittest.TestCase):
    def test_disclosure_and_photos_required_and_procurement_reminder(self):
        ctx = pg.case_context("equip_rescue", TODAY)
        ctx.equipment_disclosure = False
        self.assertIn("設備類定稿前要確認揭露表與辦公處所照片", _titles(pg.check_plan(ctx, today=TODAY), pg.ERROR))
        ctx.equipment_disclosure = ctx.equipment_photos = True
        self.assertNotIn("設備類定稿前要確認揭露表與辦公處所照片", _titles(pg.check_plan(ctx, today=TODAY), pg.ERROR))
        ctx.items[0]["qty"] = 10
        ctx = pg.context_from_inputs({**pg.case_inputs("equip_rescue", TODAY),
                                      "items": [{"name": "發電機", "kind": "設備購置", "qty": 4, "unit": "台", "price": 47800, "use": "救災"}]},
                                     "equipment")
        self.assertIn("設備採購 15 萬元以上，注意原住民族工作權保障法", _titles(pg.check_plan(ctx, today=TODAY), pg.WARN))

    def test_review_checklist_has_amount_item(self):
        self.assertIn("suggest_amount", [k for k, _ in cr.review_items(False)])


class DirectGrantTests(unittest.TestCase):
    """縣府、公所或議會直接補助：沒有補捐單；縣府、議會由科室主辦，只有公所由大隊主辦。"""

    def _ctx(self, sources):
        data = pg.case_inputs("rehab_bls", TODAY)
        data["sources"] = sources
        ctx = pg.context_from_inputs(data, "training")
        ctx.org_battalion, ctx.org_unit, ctx.unit = "成功大隊", "成功分隊", "成功分隊"
        return ctx

    def test_county_direct_grant_no_form_section_lead(self):
        ctx = self._ctx([{"kind": "直接補助", "township": "縣府", "amount": 20000}])
        self.assertEqual(ctx.subsidy, 20000)
        self.assertIsNone(pg.build_suggestion_form_docx(ctx))
        self.assertFalse(pg.only_township(ctx))
        self.assertFalse(pg.is_battalion_lead(pg.lead_unit(ctx)))
        body = "".join(pg.submission_body(ctx))
        self.assertIn("臺東縣政府補助經費", body)
        self.assertNotIn("議員建議補助活動類案件建議表", body)
        self.assertEqual(cr.draft_from_plan(ctx)["source_kind"], "縣府")
        self.assertIn("由臺東縣政府補助", pg.fund_paragraph(ctx) if hasattr(pg, "fund_paragraph") else pg._fund_sentence(ctx))

    def test_council_direct_grant_is_section_lead(self):
        ctx = self._ctx([{"kind": "直接補助", "township": "議會", "amount": 10000}])
        self.assertFalse(pg.only_township(ctx))
        self.assertEqual(cr.draft_from_plan(ctx)["source_kind"], "議會")
        ctx.lead_unit = "成功大隊"
        self.assertIn("含縣府補助，應由局本部權責科室主辦", [t for t, _ in pg.lead_findings(ctx)])

    def test_township_direct_grant_is_battalion_lead(self):
        ctx = self._ctx([{"kind": "直接補助", "township": "成功鎮公所", "amount": 10000},
                         {"kind": "代表", "names": "林", "township": "成功鎮公所", "amount": 5000}])
        self.assertTrue(pg.only_township(ctx))
        self.assertEqual(pg.lead_unit(ctx), "成功大隊")
        self.assertEqual(cr.draft_from_plan(ctx)["source_kind"], "公所")

    def test_mixed_councilor_and_direct(self):
        ctx = self._ctx([{"kind": "議員", "names": "陳志峰", "amount": 10000},
                         {"kind": "直接補助", "township": "成功鎮公所", "amount": 5000}])
        self.assertEqual(len(pg.suggestion_form_sources(ctx)), 1)
        self.assertEqual(cr.draft_from_plan(ctx)["source_kind"], "議員、公所")
        self.assertFalse(pg.only_township(ctx))
        warns = [f.title for f in pg.check_plan(ctx, today=TODAY) if f.level != pg.OK]
        self.assertFalse([w for w in warns if "姓名" in w or "代表" in w], warns)
