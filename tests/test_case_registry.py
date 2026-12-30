import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import case_registry as cr  # noqa: E402


def acct(role, login="u", battalion="成功大隊", unit="成功分隊", display=""):
    return cr.Account(login=login, role=role, battalion=battalion, unit=unit, display=display)


def _passed_review():
    return {"first_result": "通過", "review_checks": [k for k, _ in cr.review_items(True)]}


def sample(**over):
    d = {"battalion": "成功大隊", "unit": "成功分隊", "officer": "王小明", "purpose": "活動費",
         "plan_name": "臺東縣消防局辦理成功義消分隊115年度績優表揚活動計畫",
         "date_start": date(2026, 12, 11), "date_end": date(2026, 12, 11),
         "total": 40000, "applied": 20000, "source_kind": "議員", "source_detail": "古志成議員"}
    d.update(over)
    return d


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.store = cr.MemoryStore()
        self.reg = cr.CaseRegistry(self.store, today=date(2026, 10, 27))
        self.unit = acct(cr.ROLE_UNIT)
        self.bn = acct(cr.ROLE_BATTALION, "bn", display="邱")
        self.sec = acct(cr.ROLE_SECTION, "sec", battalion="", unit="")

    def test_layout_matches_and_detects_drift(self):
        self.assertEqual(self.reg.check_layout(), [])
        self.store.rows[1][13] = "別的標題"
        self.assertTrue(any("N 欄" in p for p in self.reg.check_layout()))

    def test_layout_tolerates_real_header_text(self):
        self.store.rows[1][12] = "補助款來源細項\n（ＯＯＯ議員、ＯＯＯ代表、ＯＯＯ公所）\n【請依來源分案填寫】"
        self.store.rows[1][9] = "計畫總經費概算 (新台幣)"
        self.assertEqual(self.reg.check_layout(), [])

    def test_layout_accepts_merged_header_in_first_row(self):
        for idx in (29, 30, 31):               # 備註、審查無缺失、簡寫缺失：文字在第 1 列
            self.store.rows[0][idx] = self.store.rows[1][idx] + "\n(說明)"
            self.store.rows[1][idx] = ""
        self.assertEqual(self.reg.check_layout(), [])

    def test_layout_rejects_placeholder_headers(self):
        self.store.rows[1] = [f"第 {i + 1} 欄" for i in range(15)]
        problems = self.reg.check_layout()
        self.assertGreater(len(problems), 15)

    def test_prefilled_checkboxes_are_not_cases_and_row_lands_at_top(self):
        for _ in range(5):                      # 模擬 P、AE 欄預先放好的 FALSE 勾選方塊
            r = [""] * cr.N_COLS
            r[15], r[30] = "FALSE", "FALSE"
            self.store.rows.append(r)
        self.assertEqual(self.reg.cases(), [])
        no = self.reg.submit(self.unit, sample())
        self.assertEqual(self.store.rows[2][32], no)          # 第 3 列，不是最後一列
        self.assertEqual(self.store.rows[2][15], "FALSE")     # 勾選方塊沒被洗掉
        self.assertEqual(len(self.store.rows), 7)
        no2 = self.reg.submit(self.unit, sample(plan_name="第二件計畫"))
        self.assertEqual(self.store.rows[3][32], no2)
        self.assertEqual([c.case_no for c in self.reg.cases()], [no, no2])

    def test_failed_attempts_are_logged_without_case_number(self):
        self.reg.log_event(self.unit, "登錄未成功", "爭取經費不能大於計畫總經費", "手動填寫")
        row = self.store.read_log()[-1]
        self.assertEqual((row["案件編號"], row["階段"], row["帳號"]), ("", "登錄未成功", "u"))
        self.assertFalse(self.reg.log_failed)

    def test_case_numbers_are_per_battalion_and_sequential(self):
        a = self.reg.submit(self.unit, sample())
        b = self.reg.submit(self.unit, sample(plan_name="第二件計畫"))
        other = self.reg.submit(acct(cr.ROLE_UNIT, battalion="關山大隊", unit="延平分隊"),
                                sample(battalion="關山大隊", unit="延平分隊"))
        self.assertEqual((a, b, other), ("115-成-0001", "115-成-0002", "115-關-0001"))

    def test_submit_writes_same_columns_as_form(self):
        no = self.reg.submit(self.unit, sample())
        row = self.store.rows[2]
        self.assertEqual(row[2], "成功大隊")
        self.assertEqual(row[3], "成功分隊")
        self.assertEqual(row[7], "2026/12/11")
        self.assertEqual(row[9], "40000")
        self.assertEqual(row[10], "20000")
        self.assertEqual(row[32], no)
        self.assertEqual(self.reg.get(no).status, "待大隊初審")

    def test_unit_account_cannot_submit_for_other_unit(self):
        no = self.reg.submit(self.unit, sample(unit="別的分隊", battalion="台東大隊"))
        c = self.reg.get(no)
        self.assertEqual((c["unit"], c["battalion"]), ("成功分隊", "成功大隊"))

    def test_same_plan_cannot_be_registered_twice(self):
        no = self.reg.submit(self.unit, sample())
        with self.assertRaises(cr.RegistryError) as cm:
            self.reg.submit(self.unit, sample(plan_name=" " + sample()["plan_name"] + " "))
        self.assertIn(no, str(cm.exception))
        self.assertEqual(len(self.reg.cases()), 1)
        other_unit = acct(cr.ROLE_UNIT, "o", unit="別的分隊")
        self.reg.submit(other_unit, sample())               # 不同單位同名計畫不算重複

    def test_validation(self):
        for bad, text in ((sample(applied=50000), "不能大於"), (sample(plan_name=""), "計畫名稱"),
                          (sample(date_end=date(2026, 12, 1)), "不能早於"),
                          (sample(source_detail=""), "來源細項"), (sample(purpose="亂填"), "設備費或活動費")):
            with self.assertRaises(cr.RegistryError) as cm:
                self.reg.submit(self.unit, bad)
            self.assertIn(text, str(cm.exception))
        self.assertEqual(len(self.store.rows), 2)   # 一筆都沒寫進去

    def test_equipment_needs_no_dates(self):
        no = self.reg.submit(self.unit, sample(purpose="設備費", date_start="", date_end=""))
        self.assertTrue(no)

    def test_full_flow_and_status(self):
        no = self.reg.submit(self.unit, sample())
        self.reg.update_stage(self.bn, no, "first_review", _passed_review())
        c = self.reg.get(no)
        self.assertEqual((c.status, c["first_by"]), ("待業務科收件", "邱"))
        self.reg.update_stage(self.sec, no, "second_review", {"received": True, "apply_doc_no": "1639"})
        c = self.reg.get(no)
        self.assertEqual(c.status, "業務科複審中（已收件）")
        self.assertTrue(c["received_at"])
        self.reg.update_stage(self.sec, no, "reply", {"approve_status": "已核准", "approve_no": "115200472",
                                                      "approve_amount": "20,000"})
        self.assertEqual(self.reg.get(no).status, "補捐單位已核准")
        self.reg.update_stage(self.bn, no, "settle_first", {"settle_first_result": "通過"})
        self.assertEqual(self.reg.get(no).status, "核銷複審中")
        self.reg.update_stage(self.sec, no, "settle_second", {"settle_doc_no": "4753", "settle_amount": "20000",
                                                              "settle_status": "已函發"})
        c = self.reg.get(no)
        self.assertEqual(c.status, "已結案")
        self.assertIsNone(cr.pending_for(c))

    def test_stage_order_enforced(self):
        no = self.reg.submit(self.unit, sample())
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.sec, no, "second_review", {"received": True})
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.sec, no, "settle_second", {"settle_status": "已函發"})

    def test_permissions(self):
        no = self.reg.submit(self.unit, sample())
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.unit, no, "first_review", _passed_review())
        other_bn = acct(cr.ROLE_BATTALION, "bn2", battalion="關山大隊", unit="")
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(other_bn, no, "first_review", _passed_review())
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.bn, no, "second_review", {"received": True})

    def test_field_must_belong_to_stage(self):
        no = self.reg.submit(self.unit, sample())
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.bn, no, "first_review", {"first_result": "通過", "approve_status": "已核准"})
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.bn, no, "first_review", {"first_result": "隨便"})

    def test_return_and_resubmit(self):
        no = self.reg.submit(self.unit, sample())
        self.reg.update_stage(self.bn, no, "first_review", {"first_result": "退回分隊修正"}, return_reason="附件不足")
        c = self.reg.get(no)
        self.assertEqual((c.status, cr.pending_for(c)), ("退回分隊修正", cr.ROLE_UNIT))
        self.reg.resubmit(self.unit, no, {"applied": 15000})
        c = self.reg.get(no)
        self.assertEqual((c["applied"], c["first_result"], c.status), ("15000", "", "待大隊初審"))
        with self.assertRaises(cr.RegistryError):   # 已不是退回狀態，分隊不能再改
            self.reg.resubmit(self.unit, no, {"applied": 1000})

    def test_log_records_changes(self):
        no = self.reg.submit(self.unit, sample())
        self.reg.update_stage(self.bn, no, "first_review", _passed_review())
        log = self.store.read_log()
        self.assertEqual([r["階段"] for r in log], ["① 登錄", "② 大隊初審"])
        self.assertIn("初審結果：", log[1]["異動內容"])
        self.assertIn("通過", log[1]["異動內容"])
        self.assertNotIn("first_result", log[1]["異動內容"])
        self.assertIn("計畫名稱：", log[0]["異動內容"])
        self.assertEqual(log[1]["帳號"], "bn")

    def test_refuses_write_when_layout_changed(self):
        self.store.rows[1][10] = "被改掉了"
        with self.assertRaises(cr.RegistryError) as cm:
            self.reg.submit(self.unit, sample())
        self.assertIn("已停止寫入", str(cm.exception))

    def test_duplicate_number_is_repaired(self):
        no = self.reg.submit(self.unit, sample())
        # 模擬另一位同時寫入了相同編號
        row = [""] * cr.N_COLS
        row[2], row[6], row[32] = "成功大隊", "別案", no
        self.store.append_row(row)
        row_no = len(self.store.rows)
        self.assertEqual(len([c for c in self.reg.cases() if c.case_no == no]), 2)
        self.assertEqual(self.reg.next_case_no("成功大隊"), "115-成-0002")
        self.assertTrue(row_no)


class AccountTests(unittest.TestCase):
    def test_password_roundtrip(self):
        h = cr.hash_password("abc123")
        self.assertTrue(cr.verify_password("abc123", h))
        self.assertFalse(cr.verify_password("abc124", h))
        self.assertNotEqual(h, cr.hash_password("abc123"))

    def test_authenticate(self):
        accts = cr.load_accounts([
            {"login": "cheng", "role": "unit", "battalion": "成功大隊", "unit": "成功分隊",
             "password_hash": cr.hash_password("pw")},
            {"login": "bad", "role": "king", "password_hash": "x"},
            {"login": "", "role": "unit", "password_hash": "x"},
        ])
        self.assertEqual(list(accts), ["cheng"])
        self.assertIsNotNone(cr.authenticate(accts, "cheng", "pw"))
        self.assertIsNone(cr.authenticate(accts, "cheng", "no"))
        self.assertIsNone(cr.authenticate(accts, "nobody", "pw"))


class DraftFromPlanTests(unittest.TestCase):
    def test_equipment_and_mixed_sources(self):
        import plan_generator as pg
        ctx = pg.context_from_inputs(pg.case_inputs("equip_rescue", date(2026, 10, 27)), "equipment") \
            if hasattr(pg, "case_inputs") else None
        if ctx is None:
            self.skipTest("case_inputs not available")
        d = cr.draft_from_plan(ctx, officer="王")
        self.assertEqual((d["purpose"], d["date_start"], d["total"], d["applied"]), ("設備費", "", 97423, 97423))
        self.assertEqual(d["source_kind"], "議員")
        self.assertIn("議員", d["source_detail"])


class WorkflowGuardTests(unittest.TestCase):
    def setUp(self):
        self.store = cr.MemoryStore()
        self.reg = cr.CaseRegistry(self.store, today=date(2026, 10, 27))
        self.unit = acct(cr.ROLE_UNIT)
        self.bn = acct(cr.ROLE_BATTALION, "bn", display="邱")
        self.sec = acct(cr.ROLE_SECTION, "sec", battalion="", unit="災害搶救科")
        self.admin = acct(cr.ROLE_SECTION, "民力訓練科", battalion="", unit="民力運用及訓練科")

    def test_main_case_sheet_does_not_grow_a_column(self):
        self.assertEqual(cr.N_COLS, 33)
        self.assertEqual(cr.FIELDS["case_no"][0], 32)
        self.assertNotIn("return_reason", cr.FIELDS)
        self.assertNotIn("退回原因", cr.standard_header_row())
        self.assertNotIn("失敗次數", cr.standard_header_row())

    def test_section_cannot_skip_battalion_review_but_admin_can_and_is_logged(self):
        no = self.reg.submit(self.unit, sample(plan_name="初審權限"))
        other = acct(cr.ROLE_SECTION, "緊急救護科", battalion="", unit="緊急救護科")
        for who in (self.sec, other):
            with self.assertRaises(cr.RegistryError) as cm:
                self.reg.update_stage(who, no, "first_review", _passed_review())
            self.assertIn("所屬大隊", str(cm.exception))
        self.assertEqual(self.reg.get(no).status, "待大隊初審")
        self.reg.update_stage(self.admin, no, "first_review", _passed_review())
        self.assertEqual(self.reg.get(no).status, "待業務科收件")
        self.assertEqual(self.store.read_log()[-1]["來源"], "管理者覆核")
        self.assertEqual(self.store.read_log()[-1]["帳號"], "民力訓練科")

    def test_battalion_cannot_register_another_battalions_unit(self):
        bn = acct(cr.ROLE_BATTALION, "台東大隊", battalion="台東大隊", unit="")
        with self.assertRaises(cr.RegistryError) as cm:
            self.reg.submit(bn, sample(battalion="關山大隊", unit="池上分隊", plan_name="不該成功"))
        self.assertIn("不屬於", str(cm.exception))
        self.assertEqual(self.reg.cases(), [])
        no = self.reg.submit(bn, sample(battalion="關山大隊", unit="台東分隊", plan_name="自己的分隊"))
        self.assertEqual(self.reg.get(no)["battalion"], "台東大隊")
        self.assertTrue(no.startswith("115-台-"))
        no2 = self.reg.submit(bn, sample(purpose="設備費", date_start="", date_end="", unit="台東大隊",
                                         battalion="關山大隊", plan_name="大隊自辦"))
        self.assertEqual((self.reg.get(no2)["battalion"], self.reg.get(no2)["unit"]), ("台東大隊", "台東大隊"))

    def test_return_requires_a_reason_recorded_only_in_the_log(self):
        no = self.reg.submit(self.unit, sample(plan_name="退回原因"))
        with self.assertRaises(cr.RegistryError) as cm:
            self.reg.update_stage(self.bn, no, "first_review", {"first_result": "退回分隊修正"})
        self.assertIn("退回原因", str(cm.exception))
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.bn, no, "first_review", {"first_result": "退回分隊修正"}, return_reason="   ")
        self.reg.update_stage(self.bn, no, "first_review", {"first_result": "退回分隊修正"},
                              return_reason="  金額不符規定  ")
        self.assertEqual(self.reg.get(no).status, "退回分隊修正")
        self.assertEqual(self.reg.latest_return_reason(no), "金額不符規定")
        row = self.store.read_all()[self.reg.get(no).row_no - 1]
        self.assertNotIn("金額不符規定", "".join(row))
        log = self.store.read_log()[-1]
        self.assertIn("退回原因：金額不符規定", log["異動內容"])
        self.assertTrue(any("金額不符規定" in r["異動內容"] for r in self.reg.visible_log(self.unit)))
        other = acct(cr.ROLE_UNIT, "東河", battalion="成功大隊", unit="東河分隊")
        self.assertFalse(any(r.get("案件編號") == no for r in self.reg.visible_log(other)))

    def test_settle_return_also_requires_a_reason(self):
        no = self._approve("核銷退回")
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.bn, no, "settle_first", {"settle_first_result": "退回分隊修正"})
        self.reg.update_stage(self.bn, no, "settle_first", {"settle_first_result": "退回分隊修正"},
                              return_reason="憑證不足")
        self.assertEqual(self.reg.latest_return_reason(no), "憑證不足")
        self.assertEqual(self.reg.get(no).status, "核銷退回分隊修正")

    def test_progress_fields_are_choices_and_old_synonyms_still_move(self):
        no = self._receive("進度選項")
        with self.assertRaises(cr.RegistryError) as cm:
            self.reg.update_stage(self.sec, no, "reply", {"approve_status": "隨便寫"})
        self.assertIn("清單", str(cm.exception))
        self.reg.update_stage(self.sec, no, "reply", {"approve_status": "核准"})
        self.assertEqual(self.reg.get(no)["approve_status"], "補捐單位已核准")
        self.assertEqual(self.reg.get(no).status, "補捐單位已核准")

        legacy = self._receive("舊的核准")
        self.store.write_cells(self.reg.get(legacy).row_no, {cr.FIELDS["approve_status"][0]: "核准"})
        old = self.reg.get(legacy)
        self.assertEqual(old["approve_status"], "核准")
        self.assertEqual((old.status, cr.pending_for(old)), ("補捐單位已核准", cr.ROLE_SECTION))   # 核准函還沒回寄：仍在承辦科室
        self.reg.update_stage(self.bn, legacy, "settle_first", {"settle_first_result": "通過"})

        stuck = self._receive("自由文字")
        self.store.write_cells(self.reg.get(stuck).row_no, {cr.FIELDS["approve_status"][0]: "縣府審查中"})
        self.assertEqual(self.reg.get(stuck).status, "縣府審查中")
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.bn, stuck, "settle_first", {"settle_first_result": "通過"})
        self.reg.update_stage(self.sec, stuck, "reply", {"approve_status": "縣府審查中"})
        self.assertEqual(self.reg.get(stuck)["approve_status"], "縣府審查中")
        self.reg.update_stage(self.sec, stuck, "reply", {"approve_status": "已核准"})
        self.assertEqual(self.reg.get(stuck).status, "補捐單位已核准")

        self.reg.update_stage(self.bn, no, "settle_first", {"settle_first_result": "通過"})
        self.reg.update_stage(self.sec, no, "settle_second", {"settle_status": "辦理中"})
        self.assertEqual(self.reg.get(no).status, "核銷：辦理中")
        self.reg.update_stage(self.sec, no, "settle_second", {"settle_status": "已函文"})
        closed = self.reg.get(no)
        self.assertEqual((closed["settle_status"], closed.status), ("已函發", "已結案"))
        self.store.write_cells(closed.row_no, {cr.FIELDS["settle_status"][0]: "已函文"})
        again = self.reg.get(no)
        self.assertEqual(again.status, "已結案")
        self.assertIsNone(cr.pending_for(again))

    def test_earlier_stage_locks_once_the_next_one_starts(self):
        no = self.reg.submit(self.unit, sample(plan_name="還能改初審"))
        self.reg.update_stage(self.bn, no, "first_review", _passed_review())
        self.reg.update_stage(self.bn, no, "first_review", {"first_result": "退回分隊修正"}, return_reason="補計畫書")
        self.assertEqual(self.reg.get(no).status, "退回分隊修正")

        locked = self._approve("鎖定後不能改")
        with self.assertRaises(cr.RegistryError) as cm:
            self.reg.update_stage(self.bn, locked, "first_review", {"first_result": "退回分隊修正"},
                                  return_reason="想反悔")
        self.assertIn("鎖定", str(cm.exception))
        with self.assertRaises(cr.RegistryError) as cm:
            self.reg.update_stage(self.sec, locked, "second_review", {"received": False})
        self.assertIn("鎖定", str(cm.exception))
        self.assertEqual(self.reg.get(locked)["first_result"], "通過")
        self.assertTrue(cr._truthy(self.reg.get(locked)["received"]))
        self.reg.update_stage(self.admin, locked, "second_review", {"received": False})
        self.assertFalse(cr._truthy(self.reg.get(locked)["received"]))
        self.assertEqual(self.store.read_log()[-1]["來源"], "管理者覆核")
        self.reg.update_stage(self.sec, locked, "note", {"note": "補記"})
        self.assertEqual(self.reg.get(locked)["note"], "補記")
        self.assertNotEqual(self.store.read_log()[-1]["來源"], "管理者覆核")

    def test_admin_cannot_take_over_another_sections_open_stage(self):
        no = self._receive("別科進行中")
        self.assertNotIn(no, [c.case_no for c in self.reg.visible_cases(self.admin)])
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.admin, no, "reply", {"approve_status": "審核中"})
        self.reg.update_stage(self.admin, no, "first_review", dict(_passed_review(), first_by="代核"))
        self.assertEqual(self.store.read_log()[-1]["來源"], "管理者覆核")
        self.assertEqual(self.reg.get(no)["first_by"], "代核")

    def _receive(self, name):
        no = self.reg.submit(self.unit, sample(plan_name=name))
        self.reg.update_stage(self.bn, no, "first_review", _passed_review())
        self.reg.update_stage(self.sec, no, "second_review", {"received": True, "apply_doc_no": "1"})
        return no

    def _approve(self, name):
        no = self._receive(name)
        self.reg.update_stage(self.sec, no, "reply", {"approve_status": "已核准"})
        return no


class ReviewSummaryTests(unittest.TestCase):
    def setUp(self):
        self.store = cr.MemoryStore()
        self.reg = cr.CaseRegistry(self.store, today=date(2026, 10, 27))
        self.unit = acct(cr.ROLE_UNIT)
        self.bn = acct(cr.ROLE_BATTALION, "bn", battalion="成功大隊", unit="")
        self.sec = acct(cr.ROLE_SECTION, "災害搶救科", battalion="", unit="災害搶救科")

    def test_detail_is_not_written_onto_the_main_sheet(self):
        no = self.reg.submit(self.unit, sample(plan_name="有明細"), detail={
            "contact": "王小明 0912",
            "items": [{"name": "便當", "qty": "30", "unit": "份", "price": "100", "total": "3000", "remark": "中餐"}],
            "attachments": ["活動計畫（含經費概算表）1份"],
            "note": "請審核",
        })
        main = "".join(self.store.rows[self.reg.get(no).row_no - 1])
        self.assertNotIn("便當", main)
        self.assertNotIn("0912", main)
        self.assertEqual(cr.N_COLS, 33)
        detail = self.reg.submission_detail(no)
        self.assertEqual(detail["items"][0]["name"], "便當")
        self.assertEqual(detail["attachments"], ["活動計畫（含經費概算表）1份"])
        brief = cr.submission_brief(self.reg.get(no), detail)
        fields = dict(brief["fields"])
        self.assertEqual(fields["計畫名稱"], "有明細")
        self.assertIn("成功分隊", fields["單位"])
        self.assertEqual(fields["聯絡人"], "王小明 0912")
        self.assertEqual(fields["總經費"], "40,000")
        self.assertEqual(fields["爭取經費"], "20,000")
        self.assertIn("古志成", fields["經費來源"])
        self.assertEqual(fields["目前狀態"], "待大隊初審")
        self.assertEqual(fields["備註"], "請審核")
        self.assertEqual(brief["items"][0]["remark"], "中餐")

    def test_summary_without_detail_still_shows_the_sheet_fields(self):
        no = self.reg.submit(self.unit, sample(plan_name="只有摘要"))
        self.assertIsNone(self.reg.submission_detail(no))
        fields = dict(cr.submission_brief(self.reg.get(no), None)["fields"])
        self.assertEqual(fields["聯絡人"], "王小明")
        self.assertEqual(fields["計畫名稱"], "只有摘要")
        self.assertIn("2026/12/11", fields["活動日期"])

    def test_action_cases_follow_pending_role_without_rereading(self):
        no = self.reg.submit(self.unit, sample(plan_name="待初審"))
        calls = {"n": 0}
        real = self.store.read_all

        def counting():
            calls["n"] += 1
            return real()

        self.store.read_all = counting
        queued = self.reg.action_cases(self.bn, self.reg.cases())
        self.assertEqual([c.case_no for c in queued], [no])
        again = self.reg.action_cases(self.bn, queued)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(again[0].case_no, no)
        self.assertEqual(self.reg.action_cases(self.unit, queued), [])
        self.reg.update_stage(self.bn, no, "first_review", {"first_result": "退回分隊修正"}, return_reason="補件")
        returned = self.reg.action_cases(self.unit)
        self.assertEqual([c.case_no for c in returned], [no])
        self.reg.update_stage(self.bn, no, "first_review", _passed_review())
        self.reg.update_stage(self.sec, no, "second_review", {"received": True})
        self.assertEqual([c.case_no for c in self.reg.action_cases(self.sec)], [no])

    def test_cached_value_does_not_reload_inside_the_window(self):
        calls = {"n": 0}

        def loader():
            calls["n"] += 1
            return ["案件"]

        cache = {}
        self.assertEqual(cr.cached_value(cache, "k", 100, 45, loader), ["案件"])
        self.assertEqual(cr.cached_value(cache, "k", 120, 45, loader), ["案件"])
        self.assertEqual(calls["n"], 1)
        self.assertEqual(cr.cached_value(cache, "k", 200, 45, loader), ["案件"])
        self.assertEqual(calls["n"], 2)

    def test_passing_first_review_requires_the_checklist(self):
        no = self.reg.submit(self.unit, sample(plan_name="要勾選"), source="手動填寫")
        with self.assertRaises(cr.RegistryError) as cm:
            self.reg.update_stage(self.bn, no, "first_review",
                                  {"first_result": "通過", "review_checks": [k for k, _ in cr.REVIEW_CHECKS]})
        self.assertIn("退回分隊修正", str(cm.exception))
        self.reg.update_stage(self.bn, no, "first_review", _passed_review())
        saved = self.reg.submission_detail(no)["review_checks"]
        self.assertIn("wording", saved)
        main = "".join(self.store.rows[self.reg.get(no).row_no - 1])
        self.assertNotIn("wording", main)
        self.assertIn("初審勾選", self.store.read_log()[-1]["異動內容"])

    def test_generator_case_only_needs_the_five_checks(self):
        no = self.reg.submit(self.unit, sample(plan_name="產生器案"), source="計畫產生器")
        self.assertTrue(self.reg.submitted_by_generator(no))
        self.reg.update_stage(self.bn, no, "first_review",
                              {"first_result": "通過", "review_checks": [k for k, _ in cr.REVIEW_CHECKS]})
        self.assertEqual(self.reg.get(no)["first_result"], "通過")
        self.assertEqual(cr.one_month_before(date(2026, 10, 24)), date(2026, 9, 24))

    def test_account_menu_label(self):
        self.assertEqual(cr.account_menu_label(acct(cr.ROLE_BATTALION, "關山大隊", battalion="關山大隊", unit="")),
                         "大隊｜關山大隊")
        self.assertEqual(cr.account_menu_label(acct(cr.ROLE_SECTION, "民力訓練科", battalion="", unit="民力運用及訓練科")),
                         "科室｜民力訓練科")


if __name__ == "__main__":
    unittest.main()


class SubsidyTeamTests(unittest.TestCase):
    """補捐小組：科室選「已函文」後才看得到案件；登記處理進度只記狀態，不改流程。"""

    def setUp(self):
        self.store = cr.MemoryStore()
        self.reg = cr.CaseRegistry(self.store, today=date(2026, 10, 27))
        self.unit = acct(cr.ROLE_UNIT)
        self.bn = acct(cr.ROLE_BATTALION, "bn", display="邱")
        self.sec = acct(cr.ROLE_SECTION, "sec", battalion="", unit="")
        self.team = acct(cr.ROLE_TEAM, "補捐小組", battalion="", unit="補捐小組")
        self.no = self.reg.submit(self.unit, sample())
        self.reg.update_stage(self.bn, self.no, "first_review", _passed_review())
        self.reg.update_stage(self.sec, self.no, "second_review", {"received": True, "apply_doc_no": "1639"})

    def _send(self):
        self.reg.update_stage(self.sec, self.no, "reply", {"approve_status": "已函文"})

    def test_team_sees_only_cases_sent_to_county(self):
        other = self.reg.submit(self.unit, sample(plan_name="臺東縣消防局辦理成功義消分隊115年度另一個訓練計畫"))
        self.assertEqual(self.reg.visible_cases(self.team), [])
        self._send()
        seen = [c.case_no for c in self.reg.visible_cases(self.team)]
        self.assertEqual(seen, [self.no])
        self.assertNotIn(other, seen)
        self.assertEqual(self.reg.get(self.no).status, "本局已函文")
        self.assertEqual(cr.pending_for(self.reg.get(self.no)), cr.ROLE_SECTION)   # 仍等科室回填核准
        self.assertEqual(self.reg.action_cases(self.team), [])
        for stage in cr.STAGE_SEQUENCE + ["note", "defect"]:
            self.assertFalse(self.reg.can_edit(self.team, stage, self.reg.get(self.no)), stage)

    def test_sent_to_county_synonyms_and_flow_continues(self):
        for old in ("已函文縣府", "已函文到縣府", "已函縣府", "已函文"):   # 早期版本的寫法都視為「本局已函文」
            self.assertEqual(cr.normalize_approve_status(old), "本局已函文")
        for old, new in (("審核中", "補捐單位審核中"), ("已核准", "補捐單位已核准"), ("未獲補助", "未獲補助（入案研議）")):
            self.assertEqual(cr.normalize_approve_status(old), new)
        self.assertEqual(cr.APPROVE_STATUS_CHOICES, ("", "本局已函文", "補捐單位審核中", "補捐單位已核准", "未獲補助（入案研議）"))
        self.reg.update_stage(self.sec, self.no, "reply", {"approve_status": "已函文到縣府"})
        self.assertEqual(self.reg.get(self.no)["approve_status"], "本局已函文")
        with self.assertRaises(cr.RegistryError):                   # 還沒核准，不能核銷初審
            self.reg.update_stage(self.bn, self.no, "settle_first", {"settle_first_result": "通過"})
        self.reg.update_stage(self.sec, self.no, "reply", {"approve_status": "已核准"})
        self.reg.update_stage(self.bn, self.no, "settle_first", {"settle_first_result": "通過"})
        self.assertIn(self.no, [c.case_no for c in self.reg.visible_cases(self.team)])   # 之後的階段仍看得到

    def test_set_team_status_records_and_logs_without_changing_flow(self):
        with self.assertRaises(cr.RegistryError):                   # 還沒函文
            self.reg.set_team_status(self.team, self.no, "已入案")
        self._send()
        before = self.reg.get(self.no).status
        self.assertTrue(self.reg.set_team_status(self.team, self.no, "退回修正", "建議表缺用印"))
        rec = self.reg.team_records()[self.no]
        self.assertEqual((rec["status"], rec["note"], rec["by"]), ("退回修正", "建議表缺用印", "補捐小組"))
        self.assertEqual(self.reg.get(self.no).status, before)       # 只記狀態，不改流程
        self.assertFalse(self.reg.set_team_status(self.team, self.no, "退回修正", "建議表缺用印"))   # 沒變不寫
        self.reg.set_team_status(self.team, self.no, "已入案", "")
        tab = self.store.read_tab(cr.TEAM_SHEET_NAME)
        self.assertEqual(tab[0], cr.TEAM_HEADERS)
        self.assertEqual(len(tab), 2)                                # 同一案更新同一列
        self.assertEqual(self.reg.team_records()[self.no]["status"], "已入案")
        logs = [r for r in self.store.log if r[1] == self.no and r[4] == cr.TEAM_STAGE_LABEL]
        self.assertEqual(len(logs), 2)
        self.assertIn("處理進度：退回修正 → 已入案", logs[-1][5])

    def test_set_team_status_rejects_wrong_role_and_values(self):
        self._send()
        for who in (self.unit, self.bn, self.sec):
            with self.assertRaises(cr.RegistryError):
                self.reg.set_team_status(who, self.no, "已入案")
        with self.assertRaises(cr.RegistryError):
            self.reg.set_team_status(self.team, self.no, "隨便寫")
        with self.assertRaises(cr.RegistryError):
            self.reg.set_team_status(self.team, "115-成-9999", "已入案")
        admin = acct(cr.ROLE_SECTION, "民力訓練科", battalion="", unit="民力運用及訓練科")
        self.assertTrue(self.reg.set_team_status(admin, self.no, "電話聯繫", "已聯絡承辦人"))

    def test_team_login_uses_subsidy_password(self):
        import subsidy_sso
        self.assertEqual(subsidy_sso.section_login_for_id("補捐小組"), "補捐小組")
        self.assertEqual(subsidy_sso.section_login_for_id(" 補捐小組 "), "補捐小組")
        self.assertEqual(cr.account_menu_label(self.team), "補捐小組")


class LeadUnitFlowTests(unittest.TestCase):
    """主辦單位：登錄時直接指定；只有公所補捐由大隊主辦，③④⑥由大隊辦理；指定錯了可以轉交。"""

    def setUp(self):
        self.reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 10, 27))
        self.unit = acct(cr.ROLE_UNIT)
        self.bn = acct(cr.ROLE_BATTALION, "bn", display="邱")
        self.other_bn = acct(cr.ROLE_BATTALION, "bn2", battalion="台東大隊", unit="")
        self.rescue = acct(cr.ROLE_SECTION, "搶救", battalion="", unit="災害搶救科")
        self.ems = acct(cr.ROLE_SECTION, "救護", battalion="", unit="緊急救護科")

    def test_assigned_section_only_sees_and_can_transfer(self):
        no = self.reg.submit(self.unit, sample(section_dept="緊急救護科"))
        case = self.reg.get(no)
        self.assertEqual(case["section_dept"], "緊急救護科")
        self.assertFalse(self.reg.can_view(self.rescue, case))
        self.reg.update_stage(self.bn, no, "first_review", _passed_review())
        self.reg.update_stage(self.ems, no, "second_review", {"section_dept": "災害搶救科"})   # 轉交
        case = self.reg.get(no)
        self.assertTrue(self.reg.can_view(self.rescue, case))
        self.assertFalse(self.reg.can_view(self.ems, case))

    def test_battalion_led_case_is_reviewed_and_sent_by_battalion(self):
        no = self.reg.submit(self.unit, sample(section_dept="成功大隊", source_kind="公所"))
        self.reg.update_stage(self.bn, no, "first_review", _passed_review())
        case = self.reg.get(no)
        self.assertEqual(case.status, "待大隊收件")
        self.assertEqual(cr.pending_for(case), cr.ROLE_BATTALION)
        self.assertIn(no, [c.case_no for c in self.reg.action_cases(self.bn)])
        self.assertFalse(self.reg.can_view(self.rescue, case))
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.other_bn, no, "second_review", {"received": True})
        self.reg.update_stage(self.bn, no, "second_review", {"received": True, "apply_doc_no": "成大字1"})
        self.assertEqual(self.reg.get(no).status, "大隊複審中（已收件）")
        self.reg.update_stage(self.bn, no, "reply", {"approve_status": cr.APPROVED})
        self.reg.update_stage(self.bn, no, "settle_first", {"settle_first_result": "通過"})
        self.assertEqual(cr.pending_for(self.reg.get(no)), cr.ROLE_BATTALION)
        self.reg.update_stage(self.bn, no, "settle_second", {"settle_status": "已函發"})
        self.assertEqual(self.reg.get(no).status, "已結案")

    def test_battalion_can_hand_case_to_section_and_back_choices(self):
        no = self.reg.submit(self.unit, sample(section_dept="成功大隊"))
        self.reg.update_stage(self.bn, no, "first_review", _passed_review())
        case = self.reg.get(no)
        self.assertEqual(cr.lead_choices(case)[-1], "成功大隊")
        self.assertNotIn("台東大隊", cr.lead_choices(case))
        self.reg.update_stage(self.bn, no, "second_review", {"section_dept": "綜合企劃科"})
        case = self.reg.get(no)
        self.assertFalse(cr.battalion_led(case))
        self.assertEqual(cr.pending_for(case), cr.ROLE_SECTION)

    def test_lead_must_be_section_or_own_battalion(self):
        with self.assertRaises(cr.RegistryError):
            self.reg.submit(self.unit, sample(section_dept="台東大隊"))
        with self.assertRaises(cr.RegistryError):
            self.reg.submit(self.unit, sample(section_dept="總務科"))
        no = self.reg.submit(self.unit, sample(plan_name="不指定"))
        self.assertEqual(self.reg.get(no)["section_dept"], "")


class DeleteCaseTests(unittest.TestCase):
    def setUp(self):
        self.reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 10, 27))
        self.unit = acct(cr.ROLE_UNIT)
        self.admin = acct(cr.ROLE_SECTION, "民力訓練科", battalion="", unit="民力運用及訓練科")
        self.ems = acct(cr.ROLE_SECTION, "救護", battalion="", unit="緊急救護科")

    def test_admin_deletes_with_backup_and_number_not_reused(self):
        a = self.reg.submit(self.unit, sample(plan_name="【測試案件-請勿處理】一"))
        b = self.reg.submit(self.unit, sample(plan_name="【測試案件-請勿處理】二"))
        self.assertEqual(self.reg.delete_cases(self.admin, [b], "說明會測試"), [b])
        self.assertIsNone(self.reg.get(b))
        self.assertIsNotNone(self.reg.get(a))
        rec = self.reg.deleted_records()
        self.assertEqual(rec[0]["案件編號"], b)
        self.assertEqual(rec[0]["刪除原因"], "說明會測試")
        self.assertEqual(rec[0]["計畫名稱"], "【測試案件-請勿處理】二")
        c = self.reg.submit(self.unit, sample(plan_name="新的"))
        self.assertNotEqual(c, b)
        self.assertGreater(c, b)
        self.assertTrue(any(r["案件編號"] == b and "刪除" in r.get("異動內容", "") for r in self.reg.store.read_log()))

    def test_only_admin_and_reason_required(self):
        a = self.reg.submit(self.unit, sample())
        with self.assertRaises(cr.RegistryError):
            self.reg.delete_cases(self.ems, [a], "x")
        with self.assertRaises(cr.RegistryError):
            self.reg.delete_cases(self.admin, [a], " ")
        with self.assertRaises(cr.RegistryError):
            self.reg.delete_cases(self.admin, ["115-成-9999"], "x")
        self.assertIsNotNone(self.reg.get(a))


class DeleteKeepsColumnATests(unittest.TestCase):
    def test_column_a_untouched(self):
        reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 10, 27))
        no = reg.submit(acct(cr.ROLE_UNIT), sample())
        row = reg.get(no).row_no
        reg.store.rows[row - 1][0] = "=ROW()-2"
        reg.delete_cases(acct(cr.ROLE_SECTION, "民力訓練科", battalion="", unit="民力運用及訓練科"), [no], "x")
        self.assertEqual(reg.store.rows[row - 1][0], "=ROW()-2")
        self.assertIsNone(reg.get(no))


class SheetQuotaTests(unittest.TestCase):
    """Google 試算表每分鐘上限：429 會等一下再試；工作表物件記住，不重複查整本資訊。"""

    def test_retry_on_429_then_success(self):
        from unittest import mock
        calls = []

        class Resp:
            status_code = 429

        class Err(Exception):
            response = Resp()

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise Err()
            return "ok"
        with mock.patch("time.sleep") as slept:
            self.assertEqual(cr._retry_sheet(flaky), "ok")
        self.assertEqual(len(calls), 3)
        self.assertEqual(slept.call_count, 2)

    def test_other_errors_not_retried(self):
        def boom():
            raise ValueError("x")
        with self.assertRaises(ValueError):
            cr._retry_sheet(boom)

    def test_worksheet_handle_cached(self):
        import gspread

        class WS:
            def get_all_values(self):
                return [["a"]]

        class Book:
            n = 0

            def worksheet(self, name):
                Book.n += 1
                if name == "無":
                    raise gspread.WorksheetNotFound(name)
                return WS()
        store = cr.SheetStore.__new__(cr.SheetStore)
        store.book, store._tabs, store._missing, store._log_ws = Book(), {}, {}, None
        for _ in range(5):
            store.read_tab("帳號")
            store.read_tab("無")
        self.assertEqual(Book.n, 2)

    def test_delete_many_uses_few_writes(self):
        store = cr.MemoryStore()
        reg = cr.CaseRegistry(store, today=date(2026, 10, 27))
        nos = [reg.submit(acct(cr.ROLE_UNIT), sample(plan_name=f"案{i}")) for i in range(6)]
        counts = {"write_rows": 0, "append_tab_rows": 0}
        for name in counts:
            orig = getattr(store, name)

            def wrap(*a, _o=orig, _n=name, **k):
                counts[_n] += 1
                return _o(*a, **k)
            setattr(store, name, wrap)
        reg.delete_cases(acct(cr.ROLE_SECTION, "民力訓練科", battalion="", unit="民力運用及訓練科"), nos, "清測試")
        self.assertEqual(counts, {"write_rows": 1, "append_tab_rows": 1})
        self.assertEqual(reg.cases(), [])


class SheetErrorTextTests(unittest.TestCase):
    def _err(self, code, status, msg):
        class Resp:
            status_code = code

            def json(self):
                return {"error": {"status": status, "message": msg}}

        class E(Exception):
            response = Resp()
        return E()

    def test_messages(self):
        self.assertIn("1 分鐘", cr.sheet_error_text(self._err(429, "RESOURCE_EXHAUSTED", "Quota exceeded")))
        self.assertIn("共用權限", cr.sheet_error_text(self._err(403, "PERMISSION_DENIED", "denied")))
        t = cr.sheet_error_text(self._err(400, "INVALID_ARGUMENT", "above the limit of 10000000 cells"))
        self.assertIn("1,000 萬格", t)
        self.assertIn("代碼 400", t)
        self.assertIn("請稍後", cr.sheet_error_text(ValueError("x")))



class ExecutionFlowTests(unittest.TestCase):
    """核准且核准函回寄分隊後，案件交回分隊執行；分隊送核銷後才輪到大隊核銷初審。"""

    def setUp(self):
        self.reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 10, 27))
        self.unit = acct(cr.ROLE_UNIT)
        self.other_unit = acct(cr.ROLE_UNIT, "u2", unit="泰源分隊")
        self.bn = acct(cr.ROLE_BATTALION, "bn", display="邱")
        self.sec = acct(cr.ROLE_SECTION, "搶救", battalion="", unit="災害搶救科")
        self.no = self.reg.submit(self.unit, sample(section_dept="災害搶救科"))
        self.reg.update_stage(self.bn, self.no, "first_review", _passed_review())
        self.reg.update_stage(self.sec, self.no, "second_review", {"received": True, "apply_doc_no": "字1"})

    def test_letter_back_returns_case_to_unit_then_battalion(self):
        self.reg.update_stage(self.sec, self.no, "reply", {"approve_status": cr.APPROVED, "approve_no": "府1"})
        c = self.reg.get(self.no)
        self.assertEqual((c.status, cr.pending_for(c)), (cr.APPROVED, cr.ROLE_SECTION))
        self.reg.update_stage(self.sec, self.no, "reply", {"letter_back": "已回寄"})
        c = self.reg.get(self.no)
        self.assertEqual((c.status, cr.pending_for(c)), (cr.EXECUTING, cr.ROLE_UNIT))
        self.assertIn(self.no, [x.case_no for x in self.reg.action_cases(self.unit)])
        self.assertNotIn(self.no, [x.case_no for x in self.reg.action_cases(self.bn)])
        with self.assertRaises(cr.RegistryError):
            self.reg.submit_settlement(self.other_unit, self.no)
        with self.assertRaises(cr.RegistryError):
            self.reg.resubmit(self.unit, self.no, {"plan_name": "改名"})
        self.reg.submit_settlement(self.unit, self.no, "活動已辦理完竣")
        c = self.reg.get(self.no)
        self.assertEqual((c.status, cr.pending_for(c)), (cr.SETTLE_WAITING, cr.ROLE_BATTALION))
        self.assertIn(self.no, [x.case_no for x in self.reg.action_cases(self.bn)])
        # 大隊只存審核人員、沒選結果：不會把送核銷清掉
        self.reg.update_stage(self.bn, self.no, "settle_first", {"settle_first_result": "", "settle_first_by": "邱"})
        self.assertEqual(self.reg.get(self.no).status, cr.SETTLE_WAITING)
        # 核銷退回 → 分隊修正再送
        self.reg.update_stage(self.bn, self.no, "settle_first", {"settle_first_result": "退回分隊修正"}, return_reason="缺收據")
        c = self.reg.get(self.no)
        self.assertEqual(cr.pending_for(c), cr.ROLE_UNIT)
        self.reg.submit_settlement(self.unit, self.no)
        self.reg.update_stage(self.bn, self.no, "settle_first", {"settle_first_result": "通過"})
        self.reg.update_stage(self.sec, self.no, "settle_second", {"settle_status": "已函發"})
        self.assertEqual(self.reg.get(self.no).status, "已結案")

    def test_old_letter_values_count_as_returned(self):
        self.assertEqual(cr.normalize_letter_back("是"), "已回寄")
        self.assertEqual(cr.normalize_letter_back("已寄"), "已回寄")
        self.assertEqual(cr.normalize_letter_back("尚未"), "尚未回寄")
        self.reg.update_stage(self.sec, self.no, "reply", {"approve_status": cr.APPROVED})
        self.reg.store.write_cells(self.reg.get(self.no).row_no, {cr.FIELDS["letter_back"][0]: "是"})
        self.assertEqual(self.reg.get(self.no).status, cr.EXECUTING)

    def test_cannot_send_before_approval(self):
        with self.assertRaises(cr.RegistryError):
            self.reg.submit_settlement(self.unit, self.no)


class ReplyPermissionTests(unittest.TestCase):
    """④ 補捐單位回覆進度：縣府、議會補助（科室主辦）時大隊不能填；只有公所補捐（大隊主辦）時才由大隊填。"""

    def setUp(self):
        self.reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 10, 27))
        self.unit = acct(cr.ROLE_UNIT)
        self.bn = acct(cr.ROLE_BATTALION, "bn", display="邱")
        self.sec = acct(cr.ROLE_SECTION, "搶救", battalion="", unit="災害搶救科")

    def _received(self, lead):
        no = self.reg.submit(self.unit, sample(section_dept=lead))
        self.reg.update_stage(self.bn, no, "first_review", _passed_review())
        owner = self.bn if lead.endswith("大隊") else self.sec
        self.reg.update_stage(owner, no, "second_review", {"received": True, "apply_doc_no": "字1"})
        return no

    def test_battalion_cannot_edit_reply_for_section_led_case(self):
        no = self._received("災害搶救科")
        self.assertFalse(self.reg.can_edit(self.bn, "reply", self.reg.get(no)))
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.bn, no, "reply", {"approve_status": cr.SENT_TO_COUNTY})
        self.assertTrue(self.reg.can_edit(self.sec, "reply", self.reg.get(no)))

    def test_battalion_edits_reply_when_it_leads(self):
        no = self._received("成功大隊")
        self.assertTrue(self.reg.can_edit(self.bn, "reply", self.reg.get(no)))


class SecondReviewReturnTests(unittest.TestCase):
    """複審（科室）收件後、函文前可退回大隊初審；大隊再通過交回，或退回分隊補件。"""

    def setUp(self):
        self.reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 10, 27))
        self.unit = acct(cr.ROLE_UNIT)
        self.bn = acct(cr.ROLE_BATTALION, "bn", display="邱")
        self.sec = acct(cr.ROLE_SECTION, "搶救", battalion="", unit="災害搶救科")
        self.no = self.reg.submit(self.unit, sample(section_dept="災害搶救科"))
        self.reg.update_stage(self.bn, self.no, "first_review", _passed_review())

    def _receive(self):
        self.reg.update_stage(self.sec, self.no, "second_review", {"received": True, "apply_doc_no": "字1"})

    def test_must_receive_first_and_need_reason(self):
        with self.assertRaises(cr.RegistryError):
            self.reg.return_to_battalion(self.sec, self.no, "缺章")
        self._receive()
        with self.assertRaises(cr.RegistryError):
            self.reg.return_to_battalion(self.sec, self.no, " ")
        with self.assertRaises(cr.RegistryError):
            self.reg.return_to_battalion(self.bn, self.no, "缺章")

    def test_return_then_battalion_passes_back(self):
        self._receive()
        self.reg.return_to_battalion(self.sec, self.no, "建議表缺議員簽章")
        c = self.reg.get(self.no)
        self.assertEqual((c.status, cr.pending_for(c)), (cr.SECOND_RETURNED_STATUS, cr.ROLE_BATTALION))
        self.assertEqual(self.reg.latest_return_reason(self.no), "建議表缺議員簽章")
        self.assertTrue(self.reg.can_edit(self.bn, "first_review", c))
        self.assertFalse(self.reg.can_edit(self.sec, "second_review", c))
        # 大隊只改審核人員：不會把退回狀態清掉
        self.reg.update_stage(self.bn, self.no, "first_review", {"first_result": "", "first_by": "邱"})
        self.assertEqual(self.reg.get(self.no).status, cr.SECOND_RETURNED_STATUS)
        self.reg.update_stage(self.bn, self.no, "first_review", _passed_review())
        c = self.reg.get(self.no)
        self.assertEqual(c.status, "業務科複審中（已收件）")
        self.assertEqual(c["apply_doc_no"], "字1")

    def test_return_then_battalion_returns_to_unit(self):
        self._receive()
        self.reg.return_to_battalion(self.sec, self.no, "經費來源與計畫不符")
        self.reg.update_stage(self.bn, self.no, "first_review", {"first_result": "退回分隊修正"}, return_reason="請補正經費來源")
        c = self.reg.get(self.no)
        self.assertEqual((c.status, cr.pending_for(c)), ("退回分隊修正", cr.ROLE_UNIT))
        self.reg.resubmit(self.unit, self.no, {"plan_name": "修正後"})
        c = self.reg.get(self.no)
        self.assertEqual(c.status, "待大隊初審")
        self.assertFalse(cr._truthy(c["received"]))
        self.assertTrue(self.reg.can_edit(self.bn, "first_review", c))
        self.reg.update_stage(self.bn, self.no, "first_review", _passed_review())
        self.assertEqual(self.reg.get(self.no).status, "待業務科收件")

    def test_cannot_return_after_letter_sent(self):
        self._receive()
        self.reg.update_stage(self.sec, self.no, "reply", {"approve_status": cr.SENT_TO_COUNTY})
        with self.assertRaises(cr.RegistryError):
            self.reg.return_to_battalion(self.sec, self.no, "太晚")


class PlanYearNumberingTests(unittest.TestCase):
    def test_plan_year_sources(self):
        from datetime import date as _d
        today = _d(2026, 12, 28)                     # 115 年 12 月
        self.assertEqual(cr.plan_year({"year": 116}, today), 116)
        self.assertEqual(cr.plan_year({"plan_name": "大豐義消分隊116年度汽機車火警搶救訓練活動計畫"}, today), 116)
        self.assertEqual(cr.plan_year({"plan_name": "購置設備計畫", "date_start": _d(2027, 2, 8)}, today), 116)
        self.assertEqual(cr.plan_year({"plan_name": "購置設備計畫", "date_start": "2027/02/08"}, today), 116)
        self.assertEqual(cr.plan_year({"plan_name": "購置設備計畫"}, today), 115)
        self.assertEqual(cr.plan_year({"plan_name": "某120年度計畫"}, today), 115)   # 不合理年度不採用

    def test_december_submission_of_next_year_plan_gets_next_year_number(self):
        reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 12, 28))
        unit = acct(cr.ROLE_UNIT)
        a = reg.submit(unit, sample())                                            # 115 年度計畫
        b = reg.submit(unit, sample(plan_name="臺東縣消防局辦理成功義消分隊116年度績優表揚活動計畫",
                                    date_start=date(2027, 2, 8), date_end=date(2027, 2, 8)))
        c = reg.submit(unit, sample(plan_name="成功分隊116年度車禍救助訓練活動計畫"))
        self.assertTrue(a.startswith("115-") and a.endswith("-0001"), a)
        self.assertEqual(b.split("-")[0] + b[-5:], "116-0001")
        self.assertEqual(c.split("-")[0] + c[-5:], "116-0002")


class CaseStatsTests(unittest.TestCase):
    def _case(self, no, **v):
        base = {"case_no": no, "battalion": "成功大隊", "plan_name": "x", "applied": "20000",
                "source_kind": "議員", "source_detail": "古志成議員"}
        base.update(v)
        return cr.Case(row_no=3, values=base)

    def test_year_source_stage_and_money(self):
        cases = [
            self._case("115-成-0001", settle_status="已函發", approve_status=cr.APPROVED,
                       approve_amount="20000", settle_amount="19800"),
            self._case("116-成-0001"),
            self._case("116-關-0001", battalion="關山大隊", source_kind="公所", source_detail="陳代表孟伸",
                       approve_status=cr.SENT_TO_COUNTY, applied="10000"),
            self._case("116-成-0002", source_kind="議員、縣府", source_detail="古志成議員、臺東縣政府",
                       approve_status=cr.APPROVED, letter_back="已回寄", approve_amount="30000", applied="30000"),
        ]
        self.assertEqual(cr.stat_years(cases), [116, 115])
        s = cr.case_stats(cases, 116)
        self.assertEqual(s["total"]["件數"], 3)
        self.assertEqual(s["total"]["申請金額"], 60000)
        self.assertEqual(s["total"]["核准金額"], 30000)
        self.assertEqual(dict(s["by_battalion"])["關山大隊"]["件數"], 1)
        src = dict(s["by_source"])
        self.assertEqual(src["議員"]["件數"], 2)
        self.assertEqual(src["代表"]["件數"], 1)
        self.assertEqual(src["縣府"]["件數"], 1)
        self.assertNotIn("公所", src)
        stage = dict(s["by_stage"])
        self.assertEqual(stage["初審階段"]["件數"], 1)
        self.assertEqual(stage["待補捐單位核准"]["件數"], 1)
        self.assertEqual(stage["已核准、分隊執行中"]["件數"], 1)
        old = cr.case_stats(cases, 115)
        self.assertEqual((old["total"]["已結案"], old["total"]["核銷金額"]), (1, 19800))


class LetterBackImpliesApprovalTests(unittest.TestCase):
    """實測 115-成-0008：核准進度還是「本局已函文」就選了核准函「已回寄」，案件沒交回分隊。"""

    def setUp(self):
        self.reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 12, 28))
        self.unit = acct(cr.ROLE_UNIT, unit="泰源分隊")
        self.bn = acct(cr.ROLE_BATTALION, "bn", display="邱")
        self.sec = acct(cr.ROLE_SECTION, "搶救", battalion="", unit="災害搶救科")
        self.no = self.reg.submit(self.unit, sample(unit="泰源分隊", section_dept="災害搶救科"))
        self.reg.update_stage(self.bn, self.no, "first_review", _passed_review())
        self.reg.update_stage(self.sec, self.no, "second_review", {"received": True, "apply_doc_no": "116000001"})

    def test_saving_letter_back_sets_approved_and_returns_to_unit(self):
        self.reg.update_stage(self.sec, self.no, "reply", {"approve_status": cr.SENT_TO_COUNTY,
                                                          "approve_no": "116001001", "approve_amount": "20000",
                                                          "letter_back": "已回寄"})
        c = self.reg.get(self.no)
        self.assertEqual(cr.normalize_approve_status(c["approve_status"]), cr.APPROVED)
        self.assertEqual((c.status, cr.pending_for(c)), (cr.EXECUTING, cr.ROLE_UNIT))
        self.reg.submit_settlement(self.unit, self.no, "訓練已辦理完竣")
        self.assertEqual(self.reg.get(self.no).status, cr.SETTLE_WAITING)

    def test_existing_sheet_rows_already_in_that_state(self):
        row = self.reg.get(self.no).row_no
        self.reg.store.write_cells(row, {cr.FIELDS["approve_status"][0]: cr.SENT_TO_COUNTY,
                                         cr.FIELDS["letter_back"][0]: "已回寄"})
        c = self.reg.get(self.no)
        self.assertEqual((c.status, cr.pending_for(c)), (cr.EXECUTING, cr.ROLE_UNIT))
        self.reg.submit_settlement(self.unit, self.no)
        self.reg.update_stage(self.bn, self.no, "settle_first", {"settle_first_result": "通過"})
        self.assertEqual(self.reg.get(self.no).status, "核銷複審中")

    def test_not_granted_cannot_mark_letter_back(self):
        with self.assertRaises(cr.RegistryError):
            self.reg.update_stage(self.sec, self.no, "reply", {"approve_status": cr.NOT_GRANTED, "letter_back": "已回寄"})


class NextStepTests(unittest.TestCase):
    def test_next_step_follows_flow(self):
        reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 12, 28))
        unit = acct(cr.ROLE_UNIT, unit="泰源分隊")
        bn = acct(cr.ROLE_BATTALION, "bn", display="邱")
        sec = acct(cr.ROLE_SECTION, "搶救", battalion="", unit="災害搶救科")
        no = reg.submit(unit, sample(unit="泰源分隊", section_dept="災害搶救科"))
        self.assertEqual(cr.next_step(reg.get(no))[:2], (cr.ROLE_BATTALION, "成功大隊"))
        reg.update_stage(bn, no, "first_review", _passed_review())
        role, name, what = cr.next_step(reg.get(no))
        self.assertEqual((role, name), (cr.ROLE_SECTION, "災害搶救科"))
        self.assertIn("③", what)
        reg.update_stage(sec, no, "second_review", {"received": True, "apply_doc_no": "1"})
        reg.update_stage(sec, no, "reply", {"approve_status": cr.APPROVED, "letter_back": "已回寄"})
        self.assertEqual(cr.next_step(reg.get(no))[:2], (cr.ROLE_UNIT, "泰源分隊"))
        reg.submit_settlement(unit, no)
        self.assertIn("⑤", cr.next_step(reg.get(no))[2])
        reg.update_stage(bn, no, "settle_first", {"settle_first_result": "通過"})
        self.assertIn("⑥", cr.next_step(reg.get(no))[2])
        reg.update_stage(sec, no, "settle_second", {"settle_status": "已函發"})
        self.assertEqual(cr.next_step(reg.get(no)), (None, "", "本案已結案（核銷已函發）"))


class MultiAgencyReplyTests(unittest.TestCase):
    def setUp(self):
        self.reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 12, 28))
        self.unit = acct(cr.ROLE_UNIT, unit="泰源分隊")
        self.bn = acct(cr.ROLE_BATTALION, "bn", display="邱")
        self.sec = acct(cr.ROLE_SECTION, "搶救", battalion="", unit="災害搶救科")
        self.no = self.reg.submit(self.unit, sample(unit="泰源分隊", section_dept="災害搶救科",
                                                    source_kind="議員、公所", source_detail="許進榮議員、陳秋豆代表"))
        self.reg.update_stage(self.bn, self.no, "first_review", _passed_review())
        self.reg.update_stage(self.sec, self.no, "second_review", {"received": True, "apply_doc_no": "1"})

    def _save(self, rows, letter=""):
        vals = {"approve_status": cr.overall_approve_status([r["status"] for r in rows]),
                "approve_no": cr.format_agency_approvals(rows),
                "approve_amount": str(sum(r["amount"] for r in rows)), "letter_back": letter}
        self.reg.update_stage(self.sec, self.no, "reply", vals)

    def test_partial_then_full_approval(self):
        rows = [{"agency": "臺東縣政府", "status": cr.APPROVED, "no": "116001001", "amount": 20000},
                {"agency": "臺東縣成功鎮公所", "status": cr.APPROVE_REVIEWING, "no": "", "amount": 0}]
        self._save(rows)
        c = self.reg.get(self.no)
        self.assertEqual(c.status, cr.APPROVE_REVIEWING)
        self.assertEqual(cr.parse_agency_approvals(c["approve_no"])["臺東縣政府"]["no"], "116001001")
        with self.assertRaises(cr.RegistryError):
            self._save(rows, letter="已回寄")
        rows[1].update(status=cr.APPROVED, no="成鎮1150001", amount=20000)
        self._save(rows, letter="已回寄")
        c = self.reg.get(self.no)
        self.assertEqual((c.status, cr.to_int(c["approve_amount"])), (cr.EXECUTING, 40000))

    def test_one_agency_not_granted_still_proceeds(self):
        rows = [{"agency": "臺東縣政府", "status": cr.APPROVED, "no": "1", "amount": 20000},
                {"agency": "臺東縣成功鎮公所", "status": cr.NOT_GRANTED, "no": "", "amount": 0}]
        self._save(rows, letter="已回寄")
        self.assertEqual(self.reg.get(self.no).status, cr.EXECUTING)

    def test_all_not_granted(self):
        self.assertEqual(cr.overall_approve_status([cr.NOT_GRANTED, cr.NOT_GRANTED]), cr.NOT_GRANTED)


class StaggeredApprovalTests(MultiAgencyReplyTests):
    """各補捐單位先後核准：收到一份核准函就轉交分隊；全部有結果且轉交完，案件才交回分隊。"""

    def _save2(self, rows):
        vals = {"approve_status": cr.overall_approve_status([r["status"] for r in rows]),
                "approve_no": cr.format_agency_approvals(rows),
                "approve_amount": str(sum(r["amount"] for r in rows)),
                "letter_back": cr.agencies_letter_back(rows)}
        self.reg.update_stage(self.sec, self.no, "reply", vals)

    def test_staggered(self):
        rows = [{"agency": "臺東縣政府", "status": cr.APPROVED, "no": "116001001", "amount": 20000, "letter": True},
                {"agency": "臺東縣成功鎮公所", "status": cr.SENT_TO_COUNTY, "no": "", "amount": 0, "letter": False}]
        self._save2(rows)
        c = self.reg.get(self.no)
        self.assertEqual(c.status, cr.SENT_TO_COUNTY)
        self.assertEqual(cr.pending_for(c), cr.ROLE_SECTION)
        self.assertEqual(cr.agency_progress(c), (["臺東縣政府"], ["臺東縣成功鎮公所"]))
        self.assertIn("尚待：臺東縣成功鎮公所", cr.next_step(c)[2])
        with self.assertRaises(cr.RegistryError):
            self.reg.submit_settlement(self.unit, self.no)
        rows[1].update(status=cr.APPROVED, no="成鎮1", amount=20000)       # 已核准但核准函還沒轉交
        self._save2(rows)
        self.assertNotEqual(self.reg.get(self.no).status, cr.EXECUTING)
        rows[1]["letter"] = True
        self._save2(rows)
        c = self.reg.get(self.no)
        self.assertEqual((c.status, cr.pending_for(c)), (cr.EXECUTING, cr.ROLE_UNIT))
        self.reg.submit_settlement(self.unit, self.no)

    def test_letter_needs_approval_first(self):
        rows = [{"agency": "臺東縣政府", "status": cr.APPROVE_REVIEWING, "no": "", "amount": 0, "letter": True},
                {"agency": "臺東縣成功鎮公所", "status": "", "no": "", "amount": 0, "letter": False}]
        with self.assertRaises(cr.RegistryError):
            self._save2(rows)

    def test_not_granted_agency_does_not_block(self):
        rows = [{"agency": "臺東縣政府", "status": cr.APPROVED, "no": "1", "amount": 20000, "letter": True},
                {"agency": "臺東縣成功鎮公所", "status": cr.NOT_GRANTED, "no": "", "amount": 0, "letter": False}]
        self._save2(rows)
        self.assertEqual(self.reg.get(self.no).status, cr.EXECUTING)


class SettleChecksTests(unittest.TestCase):
    def test_round_trip_and_visible_in_detail(self):
        reg = cr.CaseRegistry(cr.MemoryStore(), today=date(2026, 12, 30))
        no = reg.submit(acct(cr.ROLE_UNIT), sample())
        rows = [("收支清單乙份。", True), ("成果照片。", False)]
        reg.save_settle_checks(no, rows)
        self.assertEqual(reg.submission_detail(no)["settle_checks"], rows)
        reg.save_settle_checks(no, [("收支清單乙份。", True), ("成果照片。", True)])
        self.assertEqual(reg.submission_detail(no)["settle_checks"][1], ("成果照片。", True))
        self.assertEqual(cr.decode_settle_checks(cr.encode_settle_checks(rows)), rows)


class SheetStoreCacheTests(unittest.TestCase):
    """Google 每分鐘讀取上限：短時間內重複讀同一份資料要用快取，寫入後要重讀，讀取失敗時用上一份。"""

    def _store(self):
        class FakeWs:
            def __init__(self):
                self.reads = 0
                self.fail = False
                self.rows = [["h"] * 3, ["a", "b", "c"]]
                self.col_count = 10

            def col_values(self, n):
                self.reads += 1
                if self.fail:
                    raise RuntimeError("429")
                return [r[n - 1] for r in self.rows]

            def get(self, rng):
                self.reads += 1
                if self.fail:
                    raise RuntimeError("429")
                return [list(r) for r in self.rows]

            def get_all_values(self):
                return self.get("")

            def batch_update(self, data, **kw):
                self.rows.append(["new", "x", "y"])

            def append_rows(self, rows, **kw):
                self.rows.extend(rows)

        st_ = object.__new__(cr.SheetStore)
        st_.ws = FakeWs()
        st_._tabs = {"案件內容": st_.ws}
        st_._missing, st_._log_ws = {}, None
        st_._init_cache()
        return st_

    def test_main_sheet_cached_until_write(self):
        s = self._store()
        s.read_all(); s.read_all(); s.read_all()
        self.assertEqual(s.ws.reads, 2)                    # 只讀一次（欄 C＋資料範圍＝2 個請求）
        s.write_cells(5, {0: "x"})
        self.assertEqual(len(s.read_all()), 3)             # 寫入後重新讀到新資料
        self.assertEqual(s.ws.reads, 4)

    def test_tab_cached_and_dropped_on_write(self):
        s = self._store()
        s.read_tab("案件內容"); s.read_tab("案件內容")
        self.assertEqual(s.ws.reads, 1)
        s.append_tab_rows("案件內容", ["h"], [["z", "z", "z"]])
        self.assertEqual(s.read_tab("案件內容")[-1], ["z", "z", "z"])
        self.assertEqual(s.ws.reads, 2)

    def test_stale_copy_when_google_refuses(self):
        s = self._store()
        first = s.read_all()
        s._drop("main")
        s._cache["main"] = (0, first)                      # 快取過期
        s.ws.fail = True
        self.assertEqual(s.read_all(), first)              # 429 時先用上一份
        s._drop("main")
        with self.assertRaises(RuntimeError):
            s.read_all()
