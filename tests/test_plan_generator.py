# -*- coding: utf-8 -*-
"""計畫書／概算表產生器的規則與產出測試。"""

import io
import unittest
from datetime import date, timedelta

import plan_generator as pg


TODAY = date(2026, 10, 22)


def _items(rows, subsidy):
    return pg.normalize_items(rows, subsidy=subsidy)


def _ctx(today=TODAY, **overrides):
    start = overrides.pop("start", pg.earliest_activity_date(today))
    end = overrides.pop("end", start)
    subsidy = overrides.pop("subsidy", 20000)
    raw_items = overrides.pop("items", [
        {"name": "便當", "kind": "餐費", "qty": 60, "unit": "份", "price": 100, "use": "供訓練人員中餐及晚餐"},
        {"name": "棚架", "kind": "一般", "qty": 2, "unit": "式", "price": 3500, "use": "供訓練人員休息使用"},
        {"name": "礦泉水", "kind": "一般", "qty": 10, "unit": "箱", "price": 150, "use": "供訓練人員飲用"},
        {"name": "救助吊帶", "kind": "一般", "qty": 5, "unit": "條", "price": 2200, "use": "供繩索救援確保訓練人員安全"},
    ])
    courses = overrides.pop("courses", [
        {"date": start, "time": "09:10－12:00", "content": "繩索救助基礎操作", "teacher": "訓練教官"},
    ])
    base = dict(
        plan_type="training", unit="達仁義消分隊", year=115, name="繩索救助訓練",
        start=start, end=end, place="達仁分隊訓練廣場", audience="義消人員", headcount=30,
        method="", instructors="", co_organizer="", supervisor="", councilors="",
        subsidy=subsidy, items=_items(raw_items, subsidy), courses=courses, roster=[],
    )
    base.update(overrides)
    return pg.PlanContext(**base)


def _levels(findings, title_part):
    return [f for f in findings if title_part in f.title]


class AllocationTests(unittest.TestCase):
    def test_proportional_integer_and_last_item_absorbs_remainder(self):
        items = _items([
            {"name": "甲", "kind": "一般", "qty": 1, "price": 1, "use": "甲用途"},
            {"name": "乙", "kind": "一般", "qty": 1, "price": 1, "use": "乙用途"},
            {"name": "丙", "kind": "一般", "qty": 1, "price": 1, "use": "丙用途"},
        ], subsidy=10)
        self.assertEqual([i["subsidy"] for i in items], [3, 3, 4])
        self.assertEqual(sum(i["subsidy"] for i in items), 10)
        self.assertEqual([i["self"] for i in items], [-2, -2, -3])  # 補助大於單項，檢查會擋

    def test_remainder_matches_subsidy_when_within_total(self):
        items = _items([
            {"name": "便當", "kind": "餐費", "qty": 60, "price": 100, "use": "用餐"},
            {"name": "棚架", "kind": "一般", "qty": 2, "price": 3500, "use": "休息"},
            {"name": "礦泉水", "kind": "一般", "qty": 10, "price": 150, "use": "飲用"},
            {"name": "救助吊帶", "kind": "一般", "qty": 5, "price": 2200, "use": "確保"},
        ], subsidy=20000)
        self.assertEqual([i["subsidy"] for i in items], [4705, 5490, 1176, 8629])
        self.assertEqual(sum(i["subsidy"] for i in items), 20000)
        self.assertEqual(sum(i["self"] for i in items), 5500)
        self.assertEqual(items[0]["remark"], "用餐")           # 備註只留用途說明，不顯示「○元由…支應」
        for item in items:
            self.assertNotIn("支應", item["remark"])

    def test_nhi_gets_zero_subsidy_and_others_share_the_total(self):
        items = _items([
            {"name": "講義", "kind": "一般", "qty": 10, "price": 100, "use": "上課"},
            {"name": "補充保費", "kind": "二代健保補充保費", "qty": 1, "price": 500, "use": "補充保費"},
            {"name": "場地", "kind": "一般", "qty": 1, "price": 1000, "use": "場地"},
        ], subsidy=1000)
        by_name = {i["name"]: i for i in items}
        self.assertEqual(by_name["補充保費"]["subsidy"], 0)
        self.assertEqual(by_name["補充保費"]["self"], 500)
        self.assertEqual(by_name["補充保費"]["remark"], "補充保費")
        self.assertEqual(by_name["講義"]["subsidy"] + by_name["場地"]["subsidy"], 1000)
        ctx = _ctx(items=[
            {"name": "講義", "kind": "一般", "qty": 10, "price": 100, "use": "上課"},
            {"name": "補充保費", "kind": "二代健保補充保費", "qty": 1, "price": 500, "use": "補充保費"},
            {"name": "場地", "kind": "一般", "qty": 1, "price": 1000, "use": "場地"},
        ], subsidy=1000)
        titles = [f.title for f in pg.check_plan(ctx, today=TODAY)]
        self.assertIn("二代健保補充保費全數由自籌款支應", titles)
        self.assertNotIn("二代健保補充保費不得使用補助款支應", titles)

    def test_meal_cap_is_half_of_subsidy_and_excess_is_self_funded(self):
        # 補助 10,000：餐費＋紀念品最多用補助款核銷 5,000；編列 16,000，超過的列自籌，只提醒不擋。
        ctx = _ctx(items=[
            {"name": "便當", "kind": "餐費", "qty": 1, "price": 8000, "use": "用餐"},
            {"name": "紀念品", "kind": "紀念品", "qty": 1, "price": 8000, "use": "紀念"},
            {"name": "場地", "kind": "一般", "qty": 1, "price": 6000, "use": "場地"},
        ], subsidy=10000)
        meal_paid = sum(i["subsidy"] for i in ctx.items if i["kind"] in ("餐費", "紀念品"))
        self.assertEqual(meal_paid, 5000)                          # 補助金額的 50%
        self.assertEqual(sum(i["subsidy"] for i in ctx.items), 10000)
        self.assertEqual(ctx.items[2]["subsidy"], 5000)            # 剩下的補助款給其他項目
        self.assertTrue(pg.meal_over_cap(ctx))
        hit = _levels(pg.check_plan(ctx, today=TODAY), "超過部分列為自籌")
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0].level, pg.WARN)
        self.assertIn("超過的 11,000 元不能用補助款核銷", hit[0].detail)
        self.assertFalse([f for f in pg.check_plan(ctx, today=TODAY) if f.level == pg.ERROR and "餐費" in f.title])
        # 依比例本來就不超過一半時，分配方式不變
        ok = _ctx(items=[
            {"name": "便當", "kind": "餐費", "qty": 1, "price": 5000, "use": "用餐"},
            {"name": "場地", "kind": "一般", "qty": 1, "price": 10000, "use": "場地"},
        ], subsidy=12000)
        self.assertFalse(pg.meal_over_cap(ok))
        self.assertEqual(ok.items[0]["subsidy"], 4000)              # 12,000 × 5,000／15,000
        self.assertTrue(_levels(pg.check_plan(ok, today=TODAY), "餐費、宣導品及紀念品未超過補助金額 50%"))

    def test_meal_cap_error_when_other_items_cannot_absorb_subsidy(self):
        ctx = _ctx(items=[
            {"name": "便當", "kind": "餐費", "qty": 1, "price": 8000, "use": "用餐"},
            {"name": "場地", "kind": "一般", "qty": 1, "price": 1000, "use": "場地"},
        ], subsidy=8000)
        findings = pg.check_plan(ctx, today=TODAY)
        hit = _levels(findings, "補助款分不完")
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0].level, pg.ERROR)
        self.assertIn("至少 3,000 元", hit[0].suggestion)           # 8,000 − 4,000 − 1,000
        self.assertEqual(_levels(findings, "補助款無法依比例分配"), [])

    def test_red_note_in_budget_outputs_only_when_over_cap(self):
        import io
        from docx import Document
        from openpyxl import load_workbook
        over = _ctx(items=[
            {"name": "便當", "kind": "餐費", "qty": 1, "price": 8000, "use": "用餐"},
            {"name": "場地", "kind": "一般", "qty": 1, "price": 6000, "use": "場地"},
        ], subsidy=10000)
        doc = Document(io.BytesIO(pg.build_docx(over)))
        runs = [r for t in doc.tables for row in t.rows for c in row.cells for para in c.paragraphs for r in para.runs
                if r.text == pg.MEAL_CAP_NOTE]
        self.assertTrue(runs)
        self.assertEqual(str(runs[0].font.color.rgb), "C00000")
        wb = load_workbook(io.BytesIO(pg.build_xlsx(over)), rich_text=True)
        texts = [str(c.value) for row in wb.worksheets[0].iter_rows() for c in row if c.value is not None]
        self.assertTrue(any(pg.MEAL_CAP_NOTE in t for t in texts))
        under = _ctx(items=[
            {"name": "便當", "kind": "餐費", "qty": 1, "price": 3000, "use": "用餐"},
            {"name": "場地", "kind": "一般", "qty": 1, "price": 9000, "use": "場地"},
        ], subsidy=10000)
        doc2 = Document(io.BytesIO(pg.build_docx(under)))
        self.assertNotIn(pg.MEAL_CAP_NOTE, "".join(c.text for t in doc2.tables for row in t.rows for c in row.cells))


class CourseTests(unittest.TestCase):
    def test_empty_content_kept_and_count_matches(self):
        start = pg.earliest_activity_date(TODAY)
        courses = [
            {"date": start, "time": "08:10－09:00", "content": "學員簽到", "teacher": ""},
            {"date": start, "time": "09:10－10:00", "content": "", "teacher": ""},
            {"date": start, "time": "10:10－11:00", "content": "", "teacher": ""},
            {"date": start, "time": "12:00－13:30", "content": "午餐及休息", "teacher": ""},
        ]
        ctx = _ctx(courses=courses, start=start, end=start)
        self.assertEqual(len(ctx.courses), 4)
        listed = _levels(pg.check_plan(ctx, today=TODAY), "已列出課程表")
        self.assertIn("共 4 列", listed[0].detail)
        warned = _levels(pg.check_plan(ctx, today=TODAY), "未填課程內容")
        self.assertEqual(warned[0].level, pg.WARN)
        self.assertIn("第 2、3 列", warned[0].detail)

    def test_sorted_by_date_then_time_in_word_and_excel(self):
        day1 = pg.earliest_activity_date(TODAY)
        day2 = day1 + timedelta(days=1)
        courses = [
            {"date": day2, "time": "09:00－10:00", "content": "第二天", "teacher": "乙"},
            {"date": day1, "time": "15:00－16:00", "content": "下午", "teacher": "甲"},
            {"date": day1, "time": "08:10－09:00", "content": "", "teacher": ""},
        ]
        ctx = _ctx(courses=courses, start=day1, end=day2)
        self.assertEqual([c["content"] for c in ctx.courses], ["", "下午", "第二天"])
        self.assertEqual([c["time"] for c in ctx.courses], ["08:10－09:00", "15:00－16:00", "09:00－10:00"])

        from docx import Document
        doc = Document(io.BytesIO(pg.build_docx(ctx)))
        table = doc.tables[0]
        headers = [cell.text for cell in table.rows[0].cells]
        self.assertEqual(headers, ["日期", "時間", "課程內容", "教官／講師"])
        body = [[cell.text for cell in row.cells] for row in table.rows[1:]]
        self.assertEqual(body[0][0], pg.roc_date(day1))
        self.assertEqual(body[0][1], "08:10－09:00")
        self.assertEqual(body[0][2], "")
        self.assertEqual(body[2][0], pg.roc_date(day2))
        self.assertEqual(body[2][2], "第二天")

        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(pg.build_xlsx(ctx)))
        ws = wb["課程表"]
        self.assertEqual([ws.cell(1, c).value for c in range(1, 5)], ["日期", "時間", "課程內容", "教官／講師"])
        self.assertEqual(ws["A2"].value, pg.roc_date(day1))
        self.assertEqual(ws["B2"].value, "08:10－09:00")
        self.assertEqual(ws["C4"].value, "第二天")
        self.assertEqual(wb["經費概算表"]["G3"].value, "供訓練人員中餐及晚餐")

    def test_missing_date_defaults_to_start(self):
        start = pg.earliest_activity_date(TODAY)
        ctx = _ctx(courses=[{"time": "09:00－10:00", "content": "課程", "teacher": "教官"}], start=start, end=start)
        self.assertEqual(ctx.courses[0]["date"], start)

    def test_date_outside_range_is_error(self):
        start = pg.earliest_activity_date(TODAY)
        ctx = _ctx(
            courses=[{"date": start + timedelta(days=3), "time": "09:00－10:00", "content": "課程", "teacher": ""}],
            start=start, end=start,
        )
        hit = _levels(pg.check_plan(ctx, today=TODAY), "課程日期不在活動期間")
        self.assertEqual(hit[0].level, pg.ERROR)


class WordingTests(unittest.TestCase):
    def test_councilor_suffix_not_doubled(self):
        self.assertEqual(pg.format_councilors("王議員"), "王議員")
        self.assertEqual(pg.format_councilors("王議員、李議員"), "王議員、李議員")
        self.assertEqual(pg.format_councilors("王、李"), "王議員、李議員")
        self.assertEqual(pg.format_councilors(""), "ＯＯ議員")
        self.assertEqual(pg.format_councilors("議員"), "ＯＯ議員")
        ctx = _ctx(councilors="王議員")
        text = pg.fund_text(ctx)
        self.assertIn("王議員建議", text)
        self.assertNotIn("王議員議員", text)

    def test_year_in_activity_name_is_stripped(self):
        ctx = _ctx(name="一一五年度繩索救助訓練", year=115)
        self.assertTrue(ctx.title2.endswith("115年度繩索救助訓練活動計畫"))
        self.assertNotIn("一一五年度", ctx.title2)
        ctx2 = _ctx(name="115年度一一五年度繩索救助訓練", year=115)
        self.assertTrue(ctx2.title2.endswith("115年度繩索救助訓練活動計畫"))
        warned = _levels(pg.check_plan(ctx, today=TODAY), "活動名稱含有年度")
        self.assertEqual(warned[0].level, pg.WARN)
        only_year = _ctx(name="一一五年度", year=115)
        self.assertTrue(_levels(pg.check_plan(only_year, today=TODAY), "活動名稱只寫了年度"))

    def test_organizer_and_co_organizer_both_appear(self):
        ctx = _ctx(co_organizer="大武大隊達仁分隊")
        org = dict(pg.sections(ctx))["辦理單位"]
        self.assertTrue(any(line.startswith("三、承辦單位：達仁義消分隊") for line in org))
        self.assertTrue(any(line.startswith("四、協辦單位：大武大隊達仁分隊") for line in org))
        ctx2 = _ctx(co_organizer="")
        org2 = dict(pg.sections(ctx2))["辦理單位"]
        self.assertTrue(any("承辦單位：達仁義消分隊" in line for line in org2))
        self.assertFalse(any("協辦單位" in line for line in org2))

    def test_gift_item_warns(self):
        ctx = _ctx(items=[
            {"name": "贈品", "kind": "一般", "qty": 10, "price": 50, "use": "發給學員"},
            {"name": "場地", "kind": "一般", "qty": 1, "price": 30000, "use": "場地"},
        ], subsidy=10000)
        hit = _levels(pg.check_plan(ctx, today=TODAY), "贈品")
        self.assertEqual(hit[0].level, pg.ERROR)
        self.assertIn("宣導品", hit[0].detail)
        self.assertIn("獎品", hit[0].detail)

    def test_zero_and_negative_qty_or_price_error_and_kept(self):
        rows = [
            {"name": "空白數量", "kind": "一般", "qty": 0, "price": 100, "use": "測試"},
            {"name": "負單價", "kind": "一般", "qty": 2, "price": -50, "use": "測試"},
            {"name": "正常", "kind": "一般", "qty": 1, "price": 1000, "use": "測試"},
        ]
        items = _items(rows, subsidy=500)
        self.assertEqual([i["name"] for i in items], ["空白數量", "負單價", "正常"])
        ctx = _ctx(items=rows, subsidy=500)
        hit = _levels(pg.check_plan(ctx, today=TODAY), "數量或單價不是正數")
        self.assertEqual(hit[0].level, pg.ERROR)
        self.assertIn("空白數量", hit[0].detail)
        self.assertIn("負單價", hit[0].detail)
        self.assertEqual(items[2]["subsidy"], 500)
        self.assertEqual(items[0]["subsidy"], 0)
        self.assertEqual(items[1]["subsidy"], 0)


class DateRuleTests(unittest.TestCase):
    def test_threshold_is_one_calendar_month_plus_seven_days(self):
        self.assertEqual(pg.earliest_activity_date(date(2026, 10, 22)), date(2026, 11, 29))
        self.assertEqual(pg.earliest_activity_date(date(2026, 1, 31)), date(2026, 3, 7))
        self.assertEqual(pg.add_months(date(2024, 1, 31), 1), date(2024, 2, 29))

    def test_past_date_is_error_without_negative_day_count(self):
        start = TODAY - timedelta(days=21)
        ctx = _ctx(start=start, end=start)
        hit = _levels(pg.check_plan(ctx, today=TODAY), "活動開始日期已過")
        self.assertEqual(hit[0].level, pg.ERROR)
        self.assertNotIn("只剩 -", hit[0].title)
        self.assertNotIn("只剩 -", hit[0].detail)
        self.assertIn("21", hit[0].detail)

    def test_short_lead_warns_with_month_plus_week(self):
        earliest = pg.earliest_activity_date(TODAY)
        ctx = _ctx(start=earliest - timedelta(days=1), end=earliest - timedelta(days=1))
        hit = _levels(pg.check_plan(ctx, today=TODAY), "不足 1 個月又 1 週")
        self.assertEqual(hit[0].level, pg.WARN)
        self.assertIn("1 個月再加 7 天", hit[0].detail)
        self.assertNotIn("不足 1 個月」", hit[0].title)

    def test_deadline_is_activity_minus_one_month_minus_seven_days(self):
        self.assertEqual(pg.submission_deadline(date(2026, 11, 20)), date(2026, 10, 13))
        self.assertEqual(pg.submission_deadline(date(2026, 12, 31)), date(2026, 11, 23))
        late = _ctx(start=date(2026, 11, 20), end=date(2026, 11, 20))
        hit = _levels(pg.check_plan(late, today=TODAY), "已超過送件期限")
        self.assertEqual(hit[0].level, pg.WARN)
        self.assertIn("115年10月13日", hit[0].detail)
        ok = _ctx(start=date(2026, 12, 31), end=date(2026, 12, 31))
        passed = _levels(pg.check_plan(ok, today=TODAY), "已預留 1 個月又 1 週")
        self.assertEqual(passed[0].level, pg.OK)
        self.assertIn("115年11月23日", passed[0].detail)

    def test_lecturer_meal_and_nhi_allocation(self):
        items = _items([
            {"name": "講師鐘點費", "kind": "內聘鐘點費", "qty": 1, "price": 8000, "use": "授課"},
            {"name": "膳費", "kind": "餐費", "qty": 1, "price": 6000, "use": "用餐"},
            {"name": "二代健保補充保費", "kind": "二代健保補充保費", "qty": 1, "price": 1000, "use": "補充保費"},
        ], subsidy=10000)
        by_name = {item["name"]: item for item in items}
        self.assertEqual(by_name["講師鐘點費"]["subsidy"], 5714)
        self.assertEqual(by_name["膳費"]["subsidy"], 4286)
        self.assertEqual(by_name["二代健保補充保費"]["subsidy"], 0)
        self.assertEqual(by_name["二代健保補充保費"]["self"], 1000)
        self.assertEqual(sum(item["subsidy"] for item in items), 10000)

    def test_exact_earliest_date_passes(self):
        earliest = pg.earliest_activity_date(TODAY)
        ctx = _ctx(start=earliest, end=earliest)
        hit = _levels(pg.check_plan(ctx, today=TODAY), "已預留 1 個月又 1 週")
        self.assertEqual(hit[0].level, pg.OK)

    def test_end_before_start_is_error(self):
        start = pg.earliest_activity_date(TODAY)
        ctx = _ctx(start=start, end=start - timedelta(days=1))
        hit = _levels(pg.check_plan(ctx, today=TODAY), "結束日期早於開始日期")
        self.assertEqual(hit[0].level, pg.ERROR)

    def test_subsidy_over_total_does_not_show_negative_self_fund(self):
        ctx = _ctx(items=[
            {"name": "場地", "kind": "一般", "qty": 1, "price": 10000, "use": "場地"},
        ], subsidy=12000)
        self.assertLess(ctx.self_fund, 0)
        hit = _levels(pg.check_plan(ctx, today=TODAY), "補助金額大於總經費")
        self.assertEqual(hit[0].level, pg.ERROR)
        note = pg.budget_note(ctx)
        self.assertNotIn("-", note)
        self.assertIn("補助金額超過總經費", note)
        texts = " ".join(f"{f.title} {f.detail}" for f in pg.check_plan(ctx, today=TODAY))
        self.assertNotIn("-", texts.replace("1 個月又 1 週", "").replace("—", ""))


class ExampleTests(unittest.TestCase):
    def test_example_fills_required_fields_and_passes(self):
        data = pg.example_inputs(TODAY)
        for key in ("unit", "name", "place", "audience"):
            self.assertTrue(str(data[key]).strip(), key)
        self.assertGreaterEqual(data["start"], pg.earliest_activity_date(TODAY))
        ctx = pg.example_context(TODAY)
        findings = pg.check_plan(ctx, today=TODAY)
        errors = [f for f in findings if f.level == pg.ERROR]
        self.assertEqual(errors, [], [f"{f.title}：{f.detail}" for f in errors])
        self.assertIn("王議員建議", pg.fund_text(ctx))
        self.assertNotIn("王議員議員", pg.fund_text(ctx))
        docx_bytes = pg.build_docx(ctx)
        xlsx_bytes = pg.build_xlsx(ctx)
        self.assertTrue(docx_bytes.startswith(b"PK"))
        self.assertTrue(xlsx_bytes.startswith(b"PK"))


class ComplianceReportTests(unittest.TestCase):
    def test_failures_name_rule_location_comparison_and_suggestion(self):
        ctx = _ctx(
            start=date(2026, 11, 20),
            end=date(2026, 11, 20),
            items=[
                {"name": "膳費", "kind": "餐費", "qty": 1, "unit": "份", "price": 8000, "use": "用餐"},
                {"name": "雜支", "kind": "雜支", "qty": 1, "unit": "式", "price": 2000, "use": "雜項"},
            ],
            subsidy=8000,
            courses=[{
                "date": date(2026, 11, 20), "time": "09:00－12:00",
                "content": "訓練課程", "teacher": "教官",
            }],
        )
        findings = pg.check_plan(ctx, today=TODAY)
        problems = [f for f in findings if f.level != pg.OK]
        self.assertGreaterEqual(len(problems), 2)
        for finding in problems:
            self.assertTrue(finding.rule, finding.title)
            self.assertTrue(finding.where, finding.title)
            self.assertTrue(finding.comparison, finding.title)
            self.assertTrue(finding.suggestion, finding.title)
            text = pg.format_compliance_item(finding)
            self.assertIn("規則：", text)
            self.assertIn("位置：", text)
            self.assertIn("現況與規定：", text)
            self.assertIn("修正建議：", text)

        late = _levels(findings, "已超過送件期限")[0]
        self.assertEqual(late.level, pg.WARN)
        self.assertIn("活動日期", late.where)
        self.assertIn("錯誤樣態「活動類案件未於活動 1 個月前送達局本部」", late.rule)
        self.assertIn("注意要點「申請流程與發文單位」", late.rule)
        self.assertIn("屆時送局期限 2026-10-13，今日 2026-10-22 已逾 9 天", late.comparison)

        meal = _levels(findings, "補助款分不完")[0]
        self.assertEqual(meal.level, pg.ERROR)
        self.assertIn("議員建議補助款", meal.where)
        self.assertIn("注意要點「經費比例上限（自籌款、餐費紀念品、雜支）」", meal.rule)
        self.assertIn("錯誤樣態「餐費及紀念品超過申請補助金額 50%", meal.rule)
        self.assertIn("上限", meal.comparison)

        misc = _levels(findings, "雜支超過總經費 5%")[0]
        self.assertEqual(misc.level, pg.ERROR)
        self.assertIn("經費概算表「雜支」", misc.where)

        kind, banner = pg.compliance_banner(findings)
        self.assertEqual(kind, "error")
        self.assertNotEqual(banner, pg.ALL_CLEAR_MESSAGE)

    def test_all_checks_pass_uses_exact_success_wording(self):
        spring = date(2026, 3, 2)   # 活動不在年底，核銷期限不受年度限制
        findings = pg.check_plan(pg.example_context(spring), today=spring)
        self.assertTrue(findings)
        self.assertEqual(
            [f.title for f in findings if f.level != pg.OK],
            [],
        )
        kind, banner = pg.compliance_banner(findings)
        self.assertEqual(kind, "pass")
        self.assertEqual(banner, "計畫符合現行補捐助規定，可以開始匯出")
        self.assertEqual(banner, pg.ALL_CLEAR_MESSAGE)


class AppLoaderTests(unittest.TestCase):
    def test_app_loader_calls_normalize_items_with_subsidy(self):
        import inspect
        import app

        pg_from_app = app.load_plan_generator()
        self.assertIn("subsidy", inspect.signature(pg_from_app.normalize_items).parameters)
        items = pg_from_app.normalize_items(
            [
                {"name": "講師鐘點費", "kind": "內聘鐘點費", "qty": 1, "price": 8000, "use": "授課"},
                {"name": "膳費", "kind": "餐費", "qty": 1, "price": 6000, "use": "用餐"},
                {"name": "二代健保補充保費", "kind": "二代健保補充保費", "qty": 1, "price": 1000, "use": "補充保費"},
            ],
            subsidy=10000,
            source_label="議員建議補助款",
        )
        by_name = {item["name"]: item for item in items}
        self.assertEqual(by_name["講師鐘點費"]["subsidy"], 5714)
        self.assertEqual(by_name["膳費"]["subsidy"], 4286)
        self.assertEqual(by_name["二代健保補充保費"]["subsidy"], 0)

    def test_stale_module_without_subsidy_is_reloaded(self):
        import app
        import plan_generator as live

        def stale_normalize(rows, source_label="議員建議補助款"):
            return []

        live.normalize_items = stale_normalize
        live.MODULE_REVISION = 0
        try:
            loaded = app.load_plan_generator()
            items = loaded.normalize_items(
                [{"name": "場地", "kind": "一般", "qty": 1, "price": 1000, "use": "場地"}],
                subsidy=1000,
                source_label="議員建議補助款",
            )
            self.assertEqual(items[0]["subsidy"], 1000)
            self.assertEqual(loaded.MODULE_REVISION, 23)
        finally:
            import importlib
            importlib.reload(live)


class AutofillMealGiftTests(unittest.TestCase):
    def _row(self, cat, item, qty, unit="", note=""):
        return {"類別": cat, "項目": item, "數量": qty, "單位": unit, "數量說明": note, "單價": 100}

    def test_default_units_follow_item(self):
        self.assertEqual(pg.default_unit("便當"), "份")
        self.assertEqual(pg.default_unit("便餐"), "桌")
        self.assertEqual(pg.default_unit("宣導品"), "份")
        self.assertEqual(pg.default_unit("紀念品"), "個")

    def test_note_says_per_person_only_when_qty_equals_headcount(self):
        self.assertEqual(pg.auto_qty_note("便當", 30, "份", 30), "每人1份，共30份")
        self.assertEqual(pg.auto_qty_note("便當", 35, "份", 30), "共35份")
        self.assertEqual(pg.auto_qty_note("便餐", 5, "桌", 30), "每桌以十人計，共5桌")
        self.assertEqual(pg.auto_qty_note("紀念品", 0, "個", 30), "")

    def test_auto_note_never_counts_as_explaining_extra_headcount(self):
        for text in (pg.auto_qty_note("便當", 30, "份", 30), pg.auto_qty_note("便餐", 5, "桌", 30)):
            self.assertFalse(pg._has_qty_note(text), text)

    def test_choosing_item_fills_unit_and_note(self):
        rows, changed, snap = pg.autofill_rows([self._row("餐費", "便餐", 5)], None, 30)
        self.assertTrue(changed)
        self.assertEqual(rows[0]["單位"], "桌")
        self.assertEqual(rows[0]["數量說明"], "每桌以十人計，共5桌")
        rows, changed, _ = pg.autofill_rows(rows, snap, 30)
        self.assertFalse(changed)

    def test_changing_item_switches_unit_and_note(self):
        _, _, snap = pg.autofill_rows([self._row("餐費", "便當", 30, "份")], None, 30)
        rows, changed, _ = pg.autofill_rows([self._row("餐費", "便餐", 30, "份", "每人1份，共30份")], snap, 30)
        self.assertTrue(changed)
        self.assertEqual(rows[0]["單位"], "桌")
        self.assertEqual(rows[0]["數量說明"], "每桌以十人計，共30桌")

    def test_note_follows_quantity_but_manual_note_is_kept(self):
        rows, _, snap = pg.autofill_rows([self._row("紀念品", "宣導品", 30)], None, 30)
        self.assertEqual(rows[0]["數量說明"], "每人1份，共30份")
        rows[0]["數量"] = 40
        rows, changed, snap = pg.autofill_rows(rows, snap, 30)
        self.assertTrue(changed)
        self.assertEqual(rows[0]["數量說明"], "共40份")
        rows[0]["數量說明"] = "含來賓10位"
        rows, changed, _ = pg.autofill_rows(rows, snap, 30)
        self.assertFalse(changed)
        self.assertEqual(rows[0]["數量說明"], "含來賓10位")

    def test_cleared_note_stays_empty_until_item_or_quantity_changes(self):
        rows, _, snap = pg.autofill_rows([self._row("餐費", "便當", 30)], None, 30)
        rows[0]["數量說明"] = ""
        rows, changed, snap = pg.autofill_rows(rows, snap, 30)
        self.assertFalse(changed)
        self.assertEqual(rows[0]["數量說明"], "")
        rows[0]["數量"] = 32
        rows, changed, _ = pg.autofill_rows(rows, snap, 30)
        self.assertEqual(rows[0]["數量說明"], "共32份")

    def test_other_rows_untouched(self):
        other = {"類別": "一般", "項目": "講師鐘點費", "數量": 6, "單位": "", "數量說明": ""}
        rows, changed, _ = pg.autofill_rows([other], None, 30)
        self.assertFalse(changed)
        self.assertEqual(rows[0], other)


if __name__ == "__main__":
    unittest.main()


class KaiFontTests(unittest.TestCase):
    def test_word_outputs_use_kai_everywhere(self):
        """計畫書、陳報單：文字、樣式預設都是標楷體，沒有佈景主題字型。"""
        import io, re, zipfile
        import plan_cases
        ctx = pg.case_context(plan_cases.CASE_KEYS[0], TODAY)
        for raw in (pg.build_docx(ctx), pg.build_submission_docx(ctx)):
            z = zipfile.ZipFile(io.BytesIO(raw))
            for part in ("word/document.xml", "word/styles.xml"):
                xml = z.read(part).decode("utf-8")
                fonts = re.findall(r"<w:rFonts[^>]*/>", xml)
                self.assertTrue(fonts, part)
                for f in fonts:
                    self.assertNotIn("Theme", f, part)
                    self.assertNotIn("theme", f, part)
                    for attr in re.findall(r'w:(?:ascii|hAnsi|eastAsia|cs)="([^"]*)"', f):
                        self.assertEqual(attr, "標楷體", (part, f))


class SettleDeadlineTests(unittest.TestCase):
    def test_two_months_or_year_end(self):
        self.assertEqual(pg.settle_deadline(date(2026, 3, 15)), (date(2026, 5, 15), False))
        self.assertEqual(pg.settle_deadline(date(2026, 11, 20)), (date(2026, 12, 31), True))

    def test_year_end_activity_warns(self):
        ctx = pg.example_context(date(2026, 10, 1))
        ctx.end = ctx.start = date(2026, 12, 5)
        titles = [f.title for f in pg.check_plan(ctx, today=date(2026, 10, 1)) if f.level == pg.WARN]
        self.assertIn("核銷期限受年度限制，比 2 個月短", titles)


class SafetyChecklistStepTests(unittest.TestCase):
    def test_only_training_plans(self):
        self.assertTrue(pg.needs_safety_checklist(pg.case_context("vehicle_fire", date(2026, 12, 23))))
        self.assertFalse(pg.needs_safety_checklist(pg.case_context("honor", date(2026, 12, 23))))
        self.assertFalse(pg.needs_safety_checklist(pg.case_context("equip_rescue", date(2026, 12, 23))))

    def test_training_meet_adds_safety_section_after_lead(self):
        c = pg.case_context("rope_two_days", date(2026, 12, 23))
        c.lead_unit = "災害搶救科"
        units = pg.meet_text(c).split("、")
        self.assertEqual(units[:3], ["災害搶救科", "民力運用及訓練科", "綜合企劃暨安全衛生科"])
        c.lead_unit = "民力運用及訓練科"
        self.assertEqual(pg.meet_text(c).split("、").count("民力運用及訓練科"), 1)
        c.lead_unit = "關山大隊"
        self.assertEqual(pg.meet_text(c).split("、")[:2], ["關山大隊", "民力運用及訓練科"])

    def test_activity_meet_unchanged(self):
        c = pg.case_context("honor", date(2026, 12, 23))
        c.lead_unit = "災害搶救科"
        self.assertNotIn("民力運用及訓練科", pg.meet_text(c))

    def test_platform_url_matches_portal(self):
        import new_systems
        urls = [x.get("entry_url") for x in new_systems.NEW_SYSTEMS if x.get("key") == "training_safety"]
        self.assertEqual(urls, [pg.SAFETY_PLATFORM_URL])


class GuideUnitsTests(unittest.TestCase):
    def _ctx(self, sources):
        d = pg.case_inputs("vehicle_fire", date(2026, 12, 23))
        d["sources"] = sources
        return pg.context_from_inputs(d, "training")

    def test_councilor_only_keeps_county_and_council(self):
        c = self._ctx([{"kind": "議員", "names": "王小明", "amount": 20000}])
        self.assertEqual(pg.guide_units_text(c), "臺東縣政府、臺東縣議會")

    def test_multiple_sources_listed_in_order(self):
        c = self._ctx([{"kind": "代表", "names": "陳孟伸", "township": "臺東市公所", "amount": 5000},
                       {"kind": "直接補助", "township": "池上鄉公所", "amount": 5000},
                       {"kind": "議員", "names": "王小明", "amount": 20000}])
        self.assertEqual(pg.guide_units(c), ["臺東縣政府", "臺東縣議會", "臺東市公所", "池上鄉公所"])

    def test_township_only(self):
        c = self._ctx([{"kind": "代表", "names": "陳孟伸", "township": "臺東市公所", "amount": 5000}])
        self.assertEqual(pg.guide_units(c), ["臺東市公所"])

    def test_docx_uses_guide_units(self):
        import docx as _docx, io as _io
        c = self._ctx([{"kind": "議員", "names": "王小明", "amount": 20000},
                       {"kind": "代表", "names": "陳孟伸", "township": "臺東市公所", "amount": 5000}])
        text = "\\n".join(p.text for p in _docx.Document(_io.BytesIO(pg.build_docx(c))).paragraphs)
        self.assertIn("指導單位：臺東縣政府、臺東縣議會、臺東市公所。", text)


class FullTitleTests(unittest.TestCase):
    def test_full_titles_in_plan_and_submission(self):
        c = {"kind": "councilor", "names": "許進榮", "township": "", "amount": 20000}
        r = {"kind": "rep", "names": "陳秋豆", "township": "臺東縣成功鎮公所", "amount": 20000}
        self.assertEqual(pg.source_phrase(c), "臺東縣議會議員許進榮建議縣府補助新臺幣貳萬元整")
        self.assertEqual(pg.source_phrase(r), "臺東縣成功鎮民代表會代表陳秋豆建議臺東縣成功鎮公所補助新臺幣貳萬元整")
        self.assertTrue(pg._source_clause(r).startswith("臺東縣成功鎮民代表會代表陳秋豆建議"))
        self.assertEqual(pg.councilor_full("王小明、李議員大華"), "臺東縣議會議員王小明、議員李大華")
        self.assertEqual(pg.rep_council_name("臺東市公所"), "臺東縣臺東市民代表會")
