import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import portal_accounts as pa  # noqa: E402
import sso  # noqa: E402

FAST = "pbkdf2_sha256_1_bytes"
SALT = "00112233445566778899aabbccddeeff"
PLAIN = "正確密碼"
# 26 萬次、鹽值當十六進位位元組。寫死的答案，避免演算法被悄悄改掉。
PBKDF2_VECTOR = "b2beb1baa829d56843180356e37f909c92514ed1af6838b2df3594b6ffa2e901"


def account_sheet(rows, headers=None):
    headers = headers or ["帳號", "所屬單位", "角色", "顯示名稱", "狀態", "密碼雜湊", "密碼鹽值"]
    return [headers, *rows]


class PasswordTests(unittest.TestCase):
    def test_default_scheme_is_pbkdf2_sha256_260000_hex_salt(self):
        digest = pa.hash_password("portal-test-pw", SALT, None)
        self.assertEqual(digest, PBKDF2_VECTOR)
        self.assertTrue(pa.verify_password("portal-test-pw", SALT, PBKDF2_VECTOR.upper(), None))
        self.assertFalse(pa.verify_password("其他密碼", SALT, PBKDF2_VECTOR, None))
        self.assertEqual(pa.DEFAULT_SCHEME, "pbkdf2_sha256_260000_bytes")

    def test_text_salt_scheme_differs_from_hex_salt(self):
        text_scheme = "pbkdf2_sha256_1_text"
        self.assertNotEqual(
            pa.hash_password("pw", "abcd", FAST),
            pa.hash_password("pw", "abcd", text_scheme),
        )
        with self.assertRaises(pa.HashSchemeError):
            pa.hash_password("pw", SALT, "sha256")

    def test_only_enabled_accounts_and_plaintext_column_is_ignored(self):
        good = pa.hash_password(PLAIN, SALT, FAST)
        headers = ["顯示名稱", "加密密碼(管理員查看用)", "狀態", "密碼鹽值", "所屬單位", "密碼雜湊", "角色", "帳號"]
        rows = account_sheet([
            ["臺東分隊", PLAIN, "啟用", SALT, "臺東分隊", good, "分隊", "台東分隊"],
            ["關山大隊", PLAIN, "停用", SALT, "關山義消大隊", good, "大隊", "關山大隊"],
            ["民力科", PLAIN, "啟用", SALT, "民力科", "not-the-hash", "管理員", "admin"],
        ], headers)
        parsed = pa.parse_account_rows(rows)
        self.assertNotIn(PLAIN, str(parsed["台東分隊"].values()))
        self.assertEqual(set(parsed["台東分隊"]), {"account", "org", "role", "display", "status", "hash", "salt"})

        user, err = pa.authenticate(rows, "臺東分隊", PLAIN, FAST)
        self.assertEqual(err, "")
        self.assertEqual(user["role"], pa.ROLE_UNIT)
        self.assertEqual(user["battalion"], "臺東大隊")
        self.assertEqual(user["acct"], "台東分隊")
        self.assertEqual(user["method"], "password")

        banned, banned_err = pa.authenticate(rows, "關山大隊", PLAIN, FAST)
        self.assertIsNone(banned)
        self.assertEqual(banned_err, "帳號或密碼錯誤")

        admin, admin_err = pa.authenticate(rows, "admin", PLAIN, FAST)
        self.assertIsNone(admin)
        self.assertEqual(admin_err, "帳號或密碼錯誤")

    def test_wrong_password_and_blank_input(self):
        good = pa.hash_password(PLAIN, SALT, FAST)
        rows = account_sheet([["成功分隊", "成功分隊", "單位", "成功", "啟用", good, SALT]])
        user, err = pa.authenticate(rows, "成功分隊", "不對", FAST)
        self.assertIsNone(user)
        self.assertEqual(err, "帳號或密碼錯誤")
        missing, missing_err = pa.authenticate(rows, "", "", FAST)
        self.assertEqual(missing_err, "請輸入帳號與密碼")

    def test_battalion_and_admin_roles_and_mapping_sheet(self):
        good = pa.hash_password(PLAIN, SALT, FAST)
        rows = account_sheet([
            ["東河分隊", "東河分隊", "", "東河", "啟用", good, SALT],
            ["台東義消大隊", "台東義消大隊", "大隊帳號", "臺東大隊", "啟用", good, SALT],
            ["admin", "民力運用及訓練科", "", "業務科", "啟用", good, SALT],
        ])
        unit_rows = [
            ["說明列，不是標題"],
            ["帳號ID", "專長資料庫單位名稱", "所屬大隊", "角色", "status", "備註"],
            ["東河分隊", "東河分隊", "成功大隊", "單位", "啟用", "對照用"],
            ["停用單位", "不該用", "大武大隊", "單位", "停用", ""],
        ]
        user, _ = pa.authenticate(rows, "東河分隊", PLAIN, FAST, unit_rows)
        self.assertEqual(user["battalion"], "成功大隊")
        self.assertEqual(user["role"], "unit")
        battalion, _ = pa.authenticate(rows, "台東義消大隊", PLAIN, FAST)
        self.assertEqual(battalion["role"], "battalion")
        self.assertIn("大隊", battalion["battalion"])
        admin, _ = pa.authenticate(rows, "admin", PLAIN, FAST)
        self.assertEqual(admin["role"], "admin")
        self.assertEqual(admin["display"], "業務科")

    def test_missing_headers_raise(self):
        with self.assertRaises(pa.SheetFormatError):
            pa.parse_account_rows([["帳號", "狀態"], ["a", "啟用"]])

    def test_bad_scheme_is_reported_without_accepting_the_password(self):
        good = pa.hash_password(PLAIN, SALT, FAST)
        rows = account_sheet([["池上分隊", "池上分隊", "分隊", "", "啟用", good, SALT]])
        user, err = pa.authenticate(rows, "池上分隊", PLAIN, "md5")
        self.assertIsNone(user)
        self.assertIn("設定不正確", err)


class GoogleMapTests(unittest.TestCase):
    def _email_rows(self):
        return [
            ["標題"],
            ["Email", "帳號ID", "單位名稱", "角色", "啟用"],
            ["Unit@Example.com", "卑南分隊", "卑南分隊", "單位", "啟用"],
            ["off@example.com", "大武分隊", "大武分隊", "分隊", "停用"],
            ["bn@example.com", "大武大隊", "大武大隊", "大隊", "是"],
            ["hq@example.com", "admin", "民力科", "民力科", "TRUE"],
        ]

    def _unit_rows(self):
        return [
            ["帳號ID", "專長資料庫單位名稱", "所屬大隊", "角色", "status", "備註"],
            ["卑南分隊", "卑南分隊", "臺東大隊", "單位", "", ""],
            ["大武大隊", "大武義消大隊", "大武大隊", "大隊", "啟用", ""],
        ]

    def test_email_lookup_is_case_insensitive_and_joins_battalion(self):
        user, err = pa.resolve_google_email("  unit@example.com ", self._email_rows(), self._unit_rows())
        self.assertEqual(err, "")
        self.assertEqual(user["email"], "unit@example.com")
        self.assertEqual(user["acct"], "卑南分隊")
        self.assertEqual(user["role"], "unit")
        self.assertEqual(user["battalion"], "臺東大隊")
        self.assertEqual(user["method"], "google")

    def test_missing_or_disabled_email(self):
        _, missing = pa.resolve_google_email("nobody@example.com", self._email_rows(), self._unit_rows())
        _, disabled = pa.resolve_google_email("OFF@example.com", self._email_rows(), self._unit_rows())
        self.assertEqual(missing, "not_registered")
        self.assertEqual(disabled, "not_enabled")
        self.assertIn("尚未登記", pa.GOOGLE_NOT_REGISTERED)
        self.assertIn("Google帳號登入", pa.GOOGLE_NOT_REGISTERED)

    def test_battalion_and_admin_from_email_sheet(self):
        battalion, _ = pa.resolve_google_email("bn@example.com", self._email_rows(), self._unit_rows())
        admin, _ = pa.resolve_google_email("hq@example.com", self._email_rows(), None)
        self.assertEqual(battalion["role"], "battalion")
        self.assertEqual(battalion["battalion"], "大武大隊")
        self.assertEqual(admin["role"], "admin")

    def test_header_aliases(self):
        rows = [
            ["電子郵件", "帳號", "單位", "role", "狀態"],
            ["a@b.example", "池上分隊", "池上分隊", "unit", "y"],
        ]
        found = pa.parse_email_rows(rows)
        self.assertTrue(found["a@b.example"]["enabled"])
        self.assertEqual(found["a@b.example"]["account"], "池上分隊")

    def test_real_sheet_headers_roles_and_several_emails(self):
        """正式對照表沒有狀態欄；啟用填「是」；多個信箱可以對同一個帳號 ID。"""
        units = [
            ["帳號ID", "專長資料庫單位名稱", "資料連結表單位名稱", "所屬大隊", "角色", "備註"],
            ["ttfd012", "池上分隊", "池上救災義消分隊", "關山大隊", "承辦人", ""],
            ["ttfd013", "池上分隊", "池上", "關山大隊", "單位", ""],
            ["test_battalion", "關山義消大隊", "關山", "關山大隊", "大隊", "停用"],
            ["bn02", "成功義消大隊", "", "成功大隊", "", ""],
            ["admin", "民力科", "", "", "科內管理者（可看全部）", ""],
        ]
        emails = [
            ["Email", "帳號ID", "單位名稱", "角色", "啟用", "來源欄位", "備註"],
            ["A@Example.com", "ttfd012", "池上分隊", "承辦人", "是", "專長資料庫", ""],
            ["second@example.com", "ttfd012", "池上分隊", "承辦人", "是", "", "第二個信箱"],
            ["off@example.com", "ttfd099", "某分隊", "承辦人", "否", "", ""],
            ["hq@example.com", "admin", "民力科", "科內管理者（可看全部）", "啟用", "", ""],
            ["bn@example.com", "bn02", "成功義消大隊", "", "Y", "", ""],
            ["one@example.com", "ttfd013", "池上分隊", "unit", "1", "", ""],
            ["stopped@example.com", "test_battalion", "關山義消大隊", "大隊", "TRUE", "", ""],
        ]
        parsed = pa.parse_unit_rows(units)
        self.assertTrue(parsed[pa.fold_key("ttfd012")]["enabled"])
        self.assertEqual(parsed[pa.fold_key("ttfd012")]["unit"], "池上分隊")
        self.assertFalse(parsed[pa.fold_key("test_battalion")]["enabled"])
        self.assertTrue(parsed[pa.fold_key("bn02")]["enabled"])

        first, err = pa.resolve_google_email("a@example.com", emails, units)
        second, err2 = pa.resolve_google_email("second@example.com", emails, units)
        self.assertEqual(err, "")
        self.assertEqual(err2, "")
        self.assertEqual(first["acct"], "ttfd012")
        self.assertEqual(second["acct"], "ttfd012")
        self.assertEqual(first["role"], "unit")
        self.assertEqual(first["unit"], "池上分隊")
        self.assertEqual(first["battalion"], "關山大隊")

        admin, _ = pa.resolve_google_email("hq@example.com", emails, units)
        battalion, _ = pa.resolve_google_email("bn@example.com", emails, units)
        english_unit, _ = pa.resolve_google_email("one@example.com", emails, units)
        self.assertEqual(admin["role"], "admin")
        self.assertEqual(battalion["role"], "battalion")
        self.assertEqual(battalion["battalion"], "成功大隊")
        self.assertEqual(english_unit["role"], "unit")

        _, disabled_email = pa.resolve_google_email("off@example.com", emails, units)
        _, disabled_account = pa.resolve_google_email("stopped@example.com", emails, units)
        self.assertEqual(disabled_email, "not_enabled")
        self.assertEqual(disabled_account, "not_enabled")

    def test_account_sheet_role_and_battalion_name_when_mapping_role_is_blank(self):
        self.assertEqual(pa.normalize_role("科內管理者（可看全部）"), "admin")
        self.assertEqual(pa.normalize_role("大隊"), "battalion")
        self.assertEqual(pa.normalize_role("承辦人"), "unit")
        self.assertEqual(pa.normalize_role("admin"), "admin")
        self.assertEqual(pa.normalize_role("battalion"), "battalion")
        self.assertEqual(pa.normalize_role("", "池上分隊", "ttfd012", account_sheet_role="大隊"), "battalion")
        self.assertEqual(pa.normalize_role("", "台東義消大隊", "bn02"), "battalion")
        self.assertEqual(pa.normalize_role("承辦人", "池上分隊", "admin"), "admin")

    def test_disabled_mapping_row_blocks_password_login(self):
        good = pa.hash_password(PLAIN, SALT, FAST)
        rows = account_sheet([
            ["test_battalion", "關山義消大隊", "大隊", "測試大隊", "啟用", good, SALT],
            ["ttfd012", "池上分隊", "承辦人", "池上", "啟用", good, SALT],
        ])
        unit_rows = [
            ["帳號ID", "專長資料庫單位名稱", "資料連結表單位名稱", "所屬大隊", "角色", "備註"],
            ["test_battalion", "關山義消大隊", "", "關山大隊", "大隊", "停用"],
            ["ttfd012", "池上分隊", "池上救災義消分隊", "關山大隊", "承辦人", ""],
        ]
        blocked, err = pa.authenticate(rows, "test_battalion", PLAIN, FAST, unit_rows)
        self.assertIsNone(blocked)
        self.assertEqual(err, "帳號或密碼錯誤")
        user, _ = pa.authenticate(rows, "ttfd012", PLAIN, FAST, unit_rows)
        self.assertEqual(user["acct"], "ttfd012")
        self.assertEqual(user["role"], "unit")
        self.assertEqual(user["unit"], "池上分隊")
        self.assertEqual(user["battalion"], "關山大隊")


class SecretAndLinkTests(unittest.TestCase):
    def test_service_account_from_secrets_prefers_google_then_case_registry(self):
        def account(email):
            return {
                "type": "service_account",
                "project_id": "demo",
                "client_email": email,
                "private_key": "-----BEGIN PRIVATE KEY-----\nFAKE\n",
            }

        google = account("google@example.com")
        case = account("case@example.com")
        only_google = pa.service_account_from_secrets({pa.SECRET_SERVICE_ACCOUNT: google})
        only_case = pa.service_account_from_secrets({"case_registry": {"service_account": case}})
        both = pa.service_account_from_secrets({
            pa.SECRET_SERVICE_ACCOUNT: google,
            "case_registry": {"service_account": case},
        })
        neither = pa.service_account_from_secrets({})
        self.assertEqual(only_google["client_email"], "google@example.com")
        self.assertEqual(only_case["client_email"], "case@example.com")
        self.assertEqual(both["client_email"], "google@example.com")
        self.assertIsNone(neither)
        self.assertIsNone(pa.service_account_from_secrets(None))
        invalid_google = pa.service_account_from_secrets({
            pa.SECRET_SERVICE_ACCOUNT: {"client_email": "half@example.com"},
            "case_registry": {"service_account": case},
        })
        self.assertEqual(invalid_google["client_email"], "case@example.com")

    def test_service_account_and_auth_section(self):
        self.assertIsNone(pa.coerce_service_account(""))
        self.assertIsNone(pa.coerce_service_account('{"client_email":"a@b.c"}'))
        info = pa.coerce_service_account({"client_email": "sa@example.com", "private_key": "-----BEGIN PRIVATE KEY-----\nFAKE\n"})
        self.assertEqual(info["client_email"], "sa@example.com")
        ready = {"auth": {field: "x" for field in pa.AUTH_FIELDS}}
        self.assertTrue(pa.auth_is_ready(ready))
        self.assertTrue(pa.auth_section_exists({"auth": {"client_id": "only"}}))
        self.assertFalse(pa.auth_is_ready({"auth": {"client_id": "only"}}))
        self.assertFalse(pa.auth_section_exists({}))

    def test_jump_links_need_shared_secret_and_carry_a_verifiable_token(self):
        user = {"acct": "池上分隊", "unit": "池上分隊", "role": "unit", "battalion": "關山大隊"}
        blocked = pa.build_jump_links(user, "")
        self.assertTrue(all(item["url"] is None for item in blocked))
        self.assertIn("SSO_SHARED_SECRET", blocked[0]["note"])
        links = pa.build_jump_links(user, "sso-test-secret", "https://script.google.com/macros/s/abc/exec", now=2_000)
        self.assertEqual([item["label"] for item in links], ["義消專長資料庫", "義勇消防組織業務自主評核", "116年義消訓練管制系統"])
        self.assertTrue(links[0]["url"].startswith("https://ttfd-volunteer.streamlit.app/%E7%BE%A9%E6%B6%88%E5%B0%88%E9%95%B7%E8%B3%87%E6%96%99%E5%BA%AB?sso="))
        self.assertIn("sso=", links[2]["url"])
        tokens = [item["url"].split("sso=", 1)[1] for item in links]
        self.assertEqual(len(set(tokens)), 3)
        claims = sso.verify_token("sso-test-secret", tokens[0], now=2_000)
        self.assertEqual(claims["acct"], "池上分隊")
        self.assertEqual(claims["battalion"], "關山大隊")
        self.assertEqual(claims["iss"], "portal")
        no_training = pa.build_jump_links(user, "sso-test-secret", "", now=2_000)
        self.assertIsNone(no_training[2]["url"])
        self.assertIn("SSO_TARGET_TRAINING_URL", no_training[2]["note"])

    def test_ui_source_keeps_subsidy_login_and_hides_google_without_auth(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "portal_ui.py"), encoding="utf-8") as fh:
            ui = fh.read()
        with open(os.path.join(root, "app.py"), encoding="utf-8") as fh:
            app = fh.read()
        with open(os.path.join(root, "case_accounts.py"), encoding="utf-8") as fh:
            accounts = fh.read()
        self.assertIn("用 Google 帳號登入", ui)
        self.assertIn("auth_is_ready", ui)
        self.assertIn("pa.GOOGLE_NOT_REGISTERED", ui)
        self.assertIn("st.logout", ui)
        self.assertIn("view=portal", app)
        self.assertIn('view", "") == "subsidy"', app)
        self.assertIn("民力科系統入口網站", app)
        self.assertIn("render_sidebar_intro", app)
        # 登入框在左側欄，說明文字在登入框下面；主畫面不再放登入區塊。
        sidebar = app[app.index("with st.sidebar:"):]
        self.assertLess(sidebar.index("render_portal_section(compact=True)"), sidebar.index("render_sidebar_intro()"))
        self.assertEqual(app.count("portal_ui.render_portal_section("), 1)
        self.assertNotIn("民力看板控制台", app)
        self.assertIn("帳號或登入問題請洽民力運用及訓練科", ui)
        self.assertIn("人員專長與裝備清冊", ui)
        self.assertIn("訓練場次填報、成果與核銷", ui)
        awake = os.path.join(root, ".github", "scripts", "keep_awake.py")
        with open(awake, encoding="utf-8") as fh:
            self.assertIn('READY_TEXT = "民力科系統入口網站"', fh.read())
        self.assertIn("case_pages.render_login_status_bar", app)
        self.assertIn('DEFAULT_PASSWORD = "0000"', accounts)
        self.assertIn("FORCE_PASSWORD_CHANGE = False", accounts)


if __name__ == "__main__":
    unittest.main()


def test_logged_out_sidebar_lists_systems_and_subsidy():
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[1].joinpath("portal_ui.py").read_text(encoding="utf-8")
    section = src[src.index("def _render_portal_section"):]
    section = section[: section.index("\ndef ", 1)]
    assert section.index("_render_google_button") < section.index("_render_jump_preview")
    assert "請先在上方登入" in src
    assert pa.SUBSIDY_URL.endswith("?view=subsidy")
