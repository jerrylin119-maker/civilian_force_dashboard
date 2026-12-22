"""重新部署後，記憶體裡的案件登錄模組若還是舊版，app.py 要自動重新載入。"""
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import case_registry as cr  # noqa: E402


class CaseModuleReloadTests(unittest.TestCase):
    def test_app_revision_matches_case_registry(self):
        text = (ROOT / "app.py").read_text(encoding="utf-8")
        m = re.search(r"^_CASE_MODULES_REVISION = (\d+)", text, re.M)
        self.assertIsNotNone(m)
        self.assertEqual(int(m.group(1)), cr.MODULE_REVISION)

    def test_stale_case_modules_are_reloaded_when_app_runs(self):
        from streamlit.testing.v1 import AppTest
        stale = sys.modules["case_registry"]
        stale.MODULE_REVISION = 0                                   # 模擬記憶體裡是舊版
        stale.STAGE_LABELS["first_review"] = "② 申請初審"
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
        at.query_params["view"] = "subsidy"
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        fresh = sys.modules["case_registry"]
        self.assertEqual(fresh.MODULE_REVISION, cr.MODULE_REVISION)
        self.assertEqual(fresh.STAGE_LABELS["first_review"], "② 大隊初審")
        self.assertIs(sys.modules["case_pages"].cr, fresh)        # case_pages 也換成新版


if __name__ == "__main__":
    unittest.main()
