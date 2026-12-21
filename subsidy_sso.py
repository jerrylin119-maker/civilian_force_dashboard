"""補捐助專區接受入口網站的統一登入（?view=subsidy&sso=…）。

入口網站登入後按「補捐助專區」，會帶一張短效通行證過來。這裡驗證後，
把單位對到補捐助的案件帳號，直接登入，不用再輸入補捐助的密碼。
對不到帳號（例如科技義消分隊）就不登入，畫面仍可用原本的補捐助帳號密碼登入。
其他業務科室（緊急救護科等）沒有統一登入，照舊用補捐助帳號密碼。
"""
from __future__ import annotations

import threading
import time

import case_accounts as ca

SECRET_SSO = "SSO_SHARED_SECRET"
ADMIN_LOGIN = "民力訓練科"
# 入口網站（專長資料庫）的單位名稱 → 補捐助帳號名稱
UNIT_ALIASES = {
    "特搜分隊": "特種搜救分隊",
    "民力運用及訓練科": ADMIN_LOGIN,
    "民力運用科": ADMIN_LOGIN,
}
NOTICE_KEY = "subsidy_sso_notice"
# 只在補捐助有帳號的單位：局內 ttfd 帳號（依「單位帳號」表）→ 補捐助帳號名稱。密碼仍是補捐助自己的。
SECTION_IDS = {
    "ttfd025": "民力訓練科",
    "ttfd035": "緊急救護科",
    "ttfd045": "資通作業科",
    "ttfd024": "災害搶救科",
    "ttfd023": "預防調查科",
    "ttfd022": "綜合企劃科",
    # 這幾個分隊在專長資料庫沒有自己的帳號（由海端、東河分隊代管），補捐助有，用自己的 ttfd 帳號登入
    "ttfd039": "利稻分隊",
    "ttfd040": "泰源分隊",
    "ttfd043": "都蘭分隊",
    "ttfd048": "搜救犬分隊",
}


def section_login_for_id(account) -> str:
    """用補捐助自己的密碼登入的帳號：科室與少數分隊的 ttfd 帳號，以及「補捐小組」。"""
    key = ("" if account is None else str(account)).strip().casefold()
    if ca.norm_login(account or "") == ca.TEAM_LOGIN:
        return ca.TEAM_LOGIN
    return SECTION_IDS.get(key, "")

_NONCE_LOCK = threading.Lock()
_USED_NONCES: dict = {}


def _norm(text) -> str:
    raw = "" if text is None else str(text)
    return raw.replace("臺", "台").replace(" ", "").replace("　", "").replace("義消", "").strip()


def case_login_for_claims(claims: dict) -> str:
    """通行證身分 → 補捐助帳號名稱；對不到回傳空字串。"""
    role = (claims or {}).get("role")
    if role == "admin":
        return ADMIN_LOGIN
    if role == "battalion":
        name = _norm(claims.get("battalion")) or _norm(claims.get("unit"))
        return name if name.endswith("大隊") else ""
    unit = _norm(claims.get("unit"))
    if not unit:
        return ""
    if unit in UNIT_ALIASES:
        return UNIT_ALIASES[unit]
    for login, full in ca.SECTIONS.items():
        if unit in (_norm(login), _norm(full)):
            return login
    return unit


def find_case_account(book_accounts: dict, claims: dict):
    login = case_login_for_claims(claims)
    if not login:
        return None
    return book_accounts.get(ca.norm_login(login))


def remember_nonce(claims: dict, now: float | None = None) -> bool:
    """同一張通行證只能用一次。第一次看到回傳 True。"""
    from sso import CLOCK_SKEW

    now = time.time() if now is None else now
    nonce = str((claims or {}).get("nonce") or "")
    with _NONCE_LOCK:
        for key in [k for k, until in _USED_NONCES.items() if now > float(until) + CLOCK_SKEW]:
            _USED_NONCES.pop(key, None)
        if not nonce or nonce in _USED_NONCES:
            return False
        _USED_NONCES[nonce] = claims.get("exp") or now
        return True


def _read_token(st):
    try:
        if "sso" not in st.query_params:
            return None
        raw = st.query_params["sso"]
    except Exception:
        return None
    if isinstance(raw, (list, tuple)):
        raw = raw[0] if raw else ""
    return "" if raw is None else str(raw).strip()


def _clear_token(st):
    try:
        if "sso" in st.query_params:
            del st.query_params["sso"]
    except Exception:
        pass


def _secret(st) -> str:
    try:
        value = st.secrets.get(SECRET_SSO, "")
    except Exception:
        return ""
    return "" if value is None else str(value).strip()


def accept(st, get_book) -> None:
    """補捐助專區一開始呼叫。get_book() 回傳 case_accounts.AccountBook；失敗時不擋畫面。"""
    token = _read_token(st)
    if token is None:
        _accept_portal_session(st, get_book)
        return
    try:
        if st.session_state.get("case_user") is not None:
            return
        secret = _secret(st)
        if not secret:
            return
        from sso import TokenError, verify_token

        try:
            claims = verify_token(secret, token)
        except TokenError:
            st.session_state[NOTICE_KEY] = "入口網站的登入連結已失效，請回到入口網站再按一次，或在下方用補捐助帳號登入。"
            return
        if not remember_nonce(claims):
            st.session_state[NOTICE_KEY] = "這個登入連結已經用過，請回到入口網站再按一次。"
            return
        acct = find_case_account(get_book().load(), claims)
        if acct is None:
            st.session_state[NOTICE_KEY] = "您的單位還沒有補捐助帳號，請用補捐助的帳號密碼登入，或洽民力運用及訓練科。"
            return
        st.session_state["case_user"] = acct
    except Exception as exc:
        print(f"[補捐助專區] 入口網站登入沒有完成：{type(exc).__name__}")
    finally:
        _clear_token(st)


def _accept_portal_session(st, get_book) -> None:
    """同一個分頁已在入口網站登入過，就直接帶入補捐助帳號。"""
    try:
        identity = st.session_state.get("portal_user")
        if not identity or st.session_state.get("case_user") is not None:
            return
        acct = find_case_account(get_book().load(), identity)
        if acct is not None:
            st.session_state["case_user"] = acct
    except Exception as exc:
        print(f"[補捐助專區] 帶入入口網站登入沒有完成：{type(exc).__name__}")


def show_notice(st) -> None:
    msg = st.session_state.pop(NOTICE_KEY, None)
    if msg:
        st.warning(msg)
