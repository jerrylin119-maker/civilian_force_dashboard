"""雲端備份：金鑰讀取、結果顯示，以及承辦人存檔後看得到備份成功或失敗。"""
import pathlib
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import backup_status as bs  # noqa: E402
import database as db  # noqa: E402


class PatTests(unittest.TestCase):
    def test_top_level_nested_and_missing(self):
        self.assertEqual(bs.pat_from_secrets({"github_pat": " a "}), "a")
        self.assertEqual(bs.pat_from_secrets({"x": "1", "auth": {"github_pat": "b"}}), "b")
        self.assertEqual(bs.pat_from_secrets({"auth": {"client_id": "c"}}), "")

    def test_push_exception_is_recorded(self):
        def boom(pat):
            raise RuntimeError("HTTP Error 403: Forbidden")
        self.assertFalse(bs.run_backup(boom, "k")[0])
        kind, text = bs.banner("k")
        self.assertEqual(kind, "error")
        self.assertIn("沒有寫入權限", text)


class AdminSaveTests(unittest.TestCase):
    def setUp(self):
        bs._LAST.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = pathlib.Path(tmp.name) / "t.db"
        shutil.copy(ROOT / "minli_tasks.db", path)
        for name, value in (("DB_PATH", str(path)),
                            ("get_github_pat", lambda: "")):
            p = mock.patch.object(db, name, value)
            p.start()
            self.addCleanup(p.stop)

    def _add_task(self, secrets, push_result=(True, "", "")):
        from streamlit.testing.v1 import AppTest
        nav = "⚙️ 科內線上維護 (Excel介面)"
        with mock.patch.object(db, "push_full_backup_to_github", return_value=push_result) as push:
            at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
            for k, v in secrets.items():
                at.secrets[k] = v
            for k, v in {"is_admin": True, "top_main_nav": nav, "active_tab": nav,
                         "maintenance_subtab": "📋 交辦協助事項管理"}.items():
                at.session_state[k] = v
            at.run()
            self.assertFalse(push.called)      # 只是打開頁面，不用備份
            next(t for t in at.text_input if t.label == "交辦事項內容 *").input("測試交辦")
            next(b for b in at.button if "新增交辦事項" in b.label).click()
            at.run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertIn("測試交辦", [t["item_content"] for t in db.get_all_assigned_tasks()])
        return at, push

    def test_missing_pat_shows_warning(self):
        at, push = self._add_task({})
        self.assertFalse(push.called)
        self.assertTrue(any("尚未設定備份金鑰" in e.value for e in at.error))

    def test_success_shows_backup_time(self):
        at, push = self._add_task({"auth": {"github_pat": "k"}})
        self.assertEqual(push.call_count, 1)
        self.assertTrue(any("最近一次雲端備份成功" in s.value for s in at.success))

    def test_expired_pat_shows_error(self):
        at, _ = self._add_task({"github_pat": "k"}, (False, "", "HTTP Error 401: Unauthorized"))
        self.assertTrue(any("無效或已過期" in e.value for e in at.error))


if __name__ == "__main__":
    unittest.main()
