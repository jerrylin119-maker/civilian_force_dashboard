import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import case_accounts as ca  # noqa: E402
import sso  # noqa: E402
import subsidy_sso as ss  # noqa: E402
from case_registry import Account  # noqa: E402


def claims(role, unit="", battalion=""):
    return {"acct": "x", "unit": unit, "role": role, "battalion": battalion}


def test_login_names():
    assert ss.case_login_for_claims(claims("admin")) == "民力訓練科"
    assert ss.case_login_for_claims(claims("battalion", "台東義消大隊", "台東大隊")) == "台東大隊"
    assert ss.case_login_for_claims(claims("battalion", "關山義消大隊", "")) == "關山大隊"
    assert ss.case_login_for_claims(claims("unit", "臺東分隊", "台東大隊")) == "台東分隊"
    assert ss.case_login_for_claims(claims("unit", "特搜分隊", "台東大隊")) == "特種搜救分隊"
    assert ss.case_login_for_claims(claims("unit", "資通作業科")) == "資通作業科"
    assert ss.case_login_for_claims(claims("unit", "")) == ""


def test_every_portal_unit_with_case_account_is_found():
    book = {ca.norm_login(a["login"]): Account(login=a["login"], role=a["role"]) for a in ca.default_accounts()}
    for unit in ["台東分隊", "卑南分隊", "東河分隊", "太麻里分隊", "台東救護分隊", "特搜分隊"]:
        assert ss.find_case_account(book, claims("unit", unit)) is not None, unit
    assert ss.find_case_account(book, claims("unit", "科技義消分隊")) is None


def test_nonce_single_use():
    c = {"nonce": "n-test-1", "exp": 10_000}
    assert ss.remember_nonce(c, now=9_000)
    assert not ss.remember_nonce(c, now=9_001)


def test_portal_generator_link_carries_token():
    import portal_accounts as pa
    tok = sso.sign_token("k" * 32, {"acct": "ttfd003", "unit": "台東分隊", "role": "unit", "battalion": "台東大隊"})
    url = sso.append_sso(pa.SUBSIDY_GENERATOR_URL, tok)
    assert "view=subsidy" in url and "tab=generator" in url and "sso=" in url


def test_subsidy_login_box_offers_unified_login_first():
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[1].joinpath("case_pages.py").read_text(encoding="utf-8")
    box = src[src.index("def _login_box"):]
    box = box[: box.index("\ndef ", 1)]
    assert "unified_authenticate" in box and "section_login_for_id" in box
    assert "selectbox" not in box
    logout = src[src.index("def _logout_case_user"):]
    assert "portal_user" in logout[: logout.index("\ndef ", 1)]


def test_section_ids_map_to_existing_section_accounts():
    assert ss.section_login_for_id(" TTFD035 ") == "緊急救護科"
    assert ss.section_login_for_id("ttfd003") == ""
    assert set(ca.SECTIONS) <= set(ss.SECTION_IDS.values())
    assert ss.section_login_for_id("ttfd043") == "都蘭分隊"
    known = {a["login"] for a in ca.default_accounts()}
    assert set(ss.SECTION_IDS.values()) <= known
