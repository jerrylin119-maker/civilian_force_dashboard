"""統一登入框：業務科室與四個分隊的 ttfd 帳號用補捐助密碼登入。"""
import unittest
from unittest import mock

import case_accounts as ca
import case_pages
import case_registry as cr
import portal_ui


class SubsidyOnlyLoginTests(unittest.TestCase):
    def setUp(self):
        store = cr.MemoryStore()
        self.reg = cr.CaseRegistry(store)
        self.book = ca.AccountBook(store)
        self.book.ensure_seeded()
        patches = [mock.patch.object(case_pages, "get_config", return_value={}),
                   mock.patch.object(case_pages, "get_registry", return_value=self.reg),
                   mock.patch.object(case_pages, "get_accounts", return_value=self.book)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_section_ttfd_account_logs_in_with_subsidy_password(self):
        ident, acct, err = portal_ui.subsidy_account_login("ttfd023", ca.DEFAULT_PASSWORD)
        self.assertEqual(err, "")
        self.assertTrue(ident["subsidy_only"])
        self.assertEqual(acct.login, "預防調查科")
        self.assertEqual(ident["display"], acct.unit or acct.login)

    def test_four_units_too(self):
        for acc, login in (("ttfd039", "利稻分隊"), ("ttfd040", "泰源分隊"), ("TTFD043", "都蘭分隊"), ("ttfd048", "搜救犬分隊")):
            ident, acct, err = portal_ui.subsidy_account_login(acc, ca.DEFAULT_PASSWORD)
            self.assertEqual(acct.login, login, acc)

    def test_wrong_password_and_other_accounts(self):
        ident, acct, err = portal_ui.subsidy_account_login("ttfd023", "wrong")
        self.assertIsNone(ident)
        self.assertTrue(err)
        # 一般分隊帳號（ttfd003）不走這條路，交給專長資料庫核對
        self.assertEqual(portal_ui.subsidy_account_login("ttfd003", "x"), (None, None, ""))
