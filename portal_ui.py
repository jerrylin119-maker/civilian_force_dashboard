"""義消統一登入的畫面。

跟補捐助案件的帳號無關：那邊仍用 case_accounts，這邊用專長資料庫帳號與 Google 帳號。
沒有 [auth] 就不顯示 Google 按鈕；沒有 SSO_SHARED_SECRET 時，登入仍可用，但跳到其他系統的按鈕停用。
"""
from __future__ import annotations

import streamlit as st

import portal_accounts as pa

_READONLY_SCOPE = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
_MISSING_SSO_NOTE = "尚未設定 SSO_SHARED_SECRET，暫時無法帶入登入狀態。請與業務科聯繫。"


def load_portal_secrets() -> dict:
    try:
        src = st.secrets
    except Exception:
        return {}
    found = {}
    for key in (
        pa.SECRET_SERVICE_ACCOUNT, pa.SECRET_ACCOUNT_SHEET, pa.SECRET_HASH_SCHEME,
        pa.SECRET_MAP_SHEET, pa.SECRET_SSO, pa.SECRET_TRAINING_URL, "auth",
    ):
        try:
            if key in src:
                found[key] = src[key]
        except Exception:
            continue
    return found


def _google_profile(secrets):
    if not pa.auth_is_ready(secrets):
        return None
    try:
        user = st.user
        if not bool(getattr(user, "is_logged_in", False)):
            return None
    except Exception:
        return None
    email = getattr(user, "email", None) or ""
    if not email:
        try:
            email = user["email"]
        except Exception:
            email = ""
    name = getattr(user, "name", "") or ""
    return {"email": str(email or "").strip().lower(), "name": str(name or "").strip()}


def fetch_sheet_values(info: dict, spreadsheet_id: str, tab: str):
    import gspread

    client = gspread.service_account_from_dict(info, scopes=_READONLY_SCOPE)
    sheet = client.open_by_key(spreadsheet_id)
    try:
        worksheet = sheet.worksheet(tab)
    except gspread.WorksheetNotFound as exc:
        raise pa.SheetFormatError(tab) from exc
    return worksheet.get_all_values()


@st.cache_data(ttl=60, show_spinner=False)
def _cached_tab(spreadsheet_id: str, tab: str, client_email: str):
    secrets = load_portal_secrets()
    info = pa.coerce_service_account(secrets.get(pa.SECRET_SERVICE_ACCOUNT))
    if not info or info.get("client_email") != client_email:
        raise pa.SheetFormatError("服務帳戶")
    return fetch_sheet_values(info, spreadsheet_id, tab)


def _read_tab(secrets, spreadsheet_id: str, tab: str):
    info = pa.coerce_service_account(secrets.get(pa.SECRET_SERVICE_ACCOUNT))
    if not info or not spreadsheet_id:
        return None
    return _cached_tab(spreadsheet_id, tab, info["client_email"])


def _optional_unit_rows(secrets):
    sheet_id = pa.secret_text(secrets, pa.SECRET_MAP_SHEET)
    if not sheet_id or not pa.coerce_service_account(secrets.get(pa.SECRET_SERVICE_ACCOUNT)):
        return None
    try:
        return _read_tab(secrets, sheet_id, pa.MAP_UNIT_TAB)
    except Exception:
        return None


def _optional_account_rows(secrets):
    """專長資料庫帳號表。讀不到時不擋 Google 登入，只是少一個角色判斷。"""
    sheet_id = pa.secret_text(secrets, pa.SECRET_ACCOUNT_SHEET)
    if not sheet_id or not pa.coerce_service_account(secrets.get(pa.SECRET_SERVICE_ACCOUNT)):
        return None
    try:
        return _read_tab(secrets, sheet_id, pa.ACCOUNT_TAB)
    except Exception:
        return None


def _do_logout():
    user = st.session_state.get("portal_user") or {}
    google = user.get("method") == "google"
    st.session_state.pop("portal_user", None)
    if google or _google_profile(load_portal_secrets()):
        try:
            st.logout()
            return
        except Exception:
            pass
    st.rerun()


def _sync_google(secrets) -> bool:
    """Google 已登入時核對對照表。回傳 True 代表這次不能進入系統（已顯示原因）。"""
    profile = _google_profile(secrets)
    if not profile:
        return False
    if not profile["email"]:
        st.session_state.pop("portal_user", None)
        st.error("Google 沒有提供電子郵件，無法確認身分。請改用帳號密碼，或與業務科聯繫。")
        _wide(st.button, "登出這個 Google 帳號", key="portal_google_logout_noemail", on_click=st.logout)
        return True
    current = st.session_state.get("portal_user") or {}
    if current.get("method") == "google" and current.get("email") == profile["email"]:
        return False
    sheet_id = pa.secret_text(secrets, pa.SECRET_MAP_SHEET)
    if not sheet_id or not pa.coerce_service_account(secrets.get(pa.SECRET_SERVICE_ACCOUNT)):
        st.session_state.pop("portal_user", None)
        st.warning("尚未設定統一登入對照表，暫時不能用 Google 帳號進入。請改用帳號密碼，或與業務科聯繫。")
        _wide(st.button, "登出這個 Google 帳號", key="portal_google_logout_noconfig", on_click=st.logout)
        return True
    try:
        email_rows = _read_tab(secrets, sheet_id, pa.MAP_EMAIL_TAB)
        unit_rows = _optional_unit_rows(secrets)
        identity, code = pa.resolve_google_email(
            profile["email"], email_rows, unit_rows, _optional_account_rows(secrets))
    except pa.SheetFormatError:
        st.session_state.pop("portal_user", None)
        st.error("統一登入對照表的欄位讀不到，請與業務科聯繫。")
        _wide(st.button, "登出這個 Google 帳號", key="portal_google_logout_format", on_click=st.logout)
        return True
    except Exception:
        st.session_state.pop("portal_user", None)
        st.error("目前無法核對 Google 帳號，請稍後再試或與業務科聯繫。")
        _wide(st.button, "登出這個 Google 帳號", key="portal_google_logout_read", on_click=st.logout)
        return True
    if code in ("not_registered", "not_enabled"):
        st.session_state.pop("portal_user", None)
        st.error(pa.GOOGLE_NOT_REGISTERED)
        _wide(st.button, "登出這個 Google 帳號", key="portal_google_logout_denied", on_click=st.logout)
        return True
    if not identity:
        st.session_state.pop("portal_user", None)
        st.error("目前無法使用這個 Google 帳號，請與業務科聯繫。")
        _wide(st.button, "登出這個 Google 帳號", key="portal_google_logout_other", on_click=st.logout)
        return True
    st.session_state["portal_user"] = identity
    return False


def _render_jumps(user, secrets):
    secret = pa.secret_text(secrets, pa.SECRET_SSO)
    training = pa.secret_text(secrets, pa.SECRET_TRAINING_URL)
    st.markdown("#### 進入其他系統")
    st.caption("按下按鈕會另開分頁，並帶入剛剛的登入狀態。連結大約 3 分鐘內有效，請直接點，不要把網址轉傳給別人。若打不開，回到這一頁再按一次。")
    if not secret:
        st.info(_MISSING_SSO_NOTE)
    links = pa.build_jump_links(user, secret, training)
    columns = st.columns(len(links) or 1)
    for column, item in zip(columns, links):
        with column:
            if item["url"]:
                _wide(st.link_button, item["label"], item["url"], type="primary")
            else:
                _wide(st.button, item["label"], disabled=True, key=f"portal_jump_off_{item['key']}")
                if item["note"] and secret:
                    st.caption(item["note"])


def _render_logged_in(user, secrets):
    label = pa.ROLE_LABELS.get(user.get("role"), "單位")
    scope = {
        pa.ROLE_UNIT: "可以進入本單位的系統",
        pa.ROLE_BATTALION: "可以進入所屬大隊各單位的系統",
        pa.ROLE_ADMIN: "可以進入全部單位的系統",
    }.get(user.get("role"), "")
    who = user.get("display") or user.get("unit") or user.get("acct") or ""
    st.success(f"已登入：{who}（{label}）。{scope}。")
    if user.get("method") == "google" and user.get("email"):
        st.caption(f"Google 帳號：{user['email']}")
    _wide(st.button, "登出", key="portal_logout", on_click=_do_logout)
    _render_jumps(user, secrets)


def _render_password_login(secrets):
    info = pa.coerce_service_account(secrets.get(pa.SECRET_SERVICE_ACCOUNT))
    sheet_id = pa.secret_text(secrets, pa.SECRET_ACCOUNT_SHEET)
    if not info or not sheet_id:
        st.info("帳號密碼登入尚未設定完成。設定完成後，請使用義消專長資料庫的帳號與密碼。")
        return
    with st.form("portal_password_login"):
        left, right = st.columns(2)
        account = left.text_input("帳號", placeholder="與義消專長資料庫相同")
        password = right.text_input("密碼", type="password")
        submitted = st.form_submit_button("登入", type="primary")
    if not submitted:
        return
    if not str(account or "").strip() or not str(password or ""):
        st.error("請輸入帳號與密碼")
        return
    scheme = pa.secret_text(secrets, pa.SECRET_HASH_SCHEME) or None
    try:
        rows = _read_tab(secrets, sheet_id, pa.ACCOUNT_TAB)
        identity, err = pa.authenticate(rows, account, password, scheme, _optional_unit_rows(secrets))
    except pa.SheetFormatError:
        st.error("帳號表欄位無法讀取，請與業務科聯繫。")
        return
    except Exception:
        st.error("目前無法讀取帳號資料，請稍後再試或與業務科聯繫。")
        return
    if not identity:
        st.error(err or "帳號或密碼錯誤")
        return
    st.session_state["portal_user"] = identity
    st.rerun()


def _render_google_button(secrets):
    if pa.auth_is_ready(secrets):
        st.caption("或")
        if _wide(st.button, "用 Google 帳號登入", key="portal_google_login"):
            st.login()
        return
    if pa.auth_section_exists(secrets):
        st.caption("Google 登入的設定還不完整，按鈕暫時不顯示。")


def _wide(fn, *args, **kwargs):
    """按鈕拉滿欄寬。新版用 width，舊版才退回 use_container_width。"""
    try:
        return fn(*args, width="stretch", **kwargs)
    except TypeError:
        return fn(*args, use_container_width=True, **kwargs)


def render_portal_section():
    """主看板上方，以及 ?view=portal 專用頁，都用這一個區塊。"""
    try:
        _render_portal_section()
    except Exception:
        import traceback
        traceback.print_exc()
        st.warning("統一登入暫時無法顯示，請稍後再試。看板其他功能不受影響。")


def _render_portal_section():
    secrets = load_portal_secrets()
    st.markdown("### 🔐 義消系統統一登入")
    st.caption(
        "各分隊、大隊只要在這裡登入一次，就可以進入義消專長資料庫、業務自主評核和訓練管制系統，不必各自再登入一次。"
        " 只看登入頁的網址：https://civilianforcedashboard.streamlit.app/?view=portal"
    )
    blocked = _sync_google(secrets) if pa.auth_is_ready(secrets) else False
    user = None if blocked else st.session_state.get("portal_user")
    if user:
        _render_logged_in(user, secrets)
        return
    _render_password_login(secrets)
    _render_google_button(secrets)


def render_sidebar_intro():
    """側邊欄最上方：這個網站是什麼、怎麼登入、各系統做什麼。"""
    st.title("民力科系統入口網站")
    st.caption("臺東縣消防局 民力運用及訓練科")
    st.markdown(
        "這裡是民力科各系統的入口。先登入，再前往需要的系統。\n\n"
        "**怎麼登入**\n\n"
        "義消單位：用專長資料庫的帳號密碼，或 Google 帳號，在主畫面上方登入。\n\n"
        "補捐助案件：仍用業務科的帳號密碼，在補捐助頁登入。\n\n"
        "**各系統**\n\n"
        "- 義消專長資料庫（人員專長與裝備清冊）\n"
        "- 義勇消防組織業務自主評核（各單位填寫自評）\n"
        "- 116年義消訓練管制系統（訓練場次填報、成果與核銷）\n"
        "- 補捐助案件專區（申請、核銷與案件登錄）\n"
        "- 本網站其他分頁（義消業務、福利、訓練說明，以及意見回報）"
    )
    st.caption("帳號或登入問題請洽民力運用及訓練科")


def render_portal_sidebar():
    user = st.session_state.get("portal_user")
    st.markdown("#### 🔐 義消統一登入")
    if not user:
        st.caption("請用主畫面上方的「義消系統統一登入」。")
        return
    who = user.get("display") or user.get("acct") or ""
    label = pa.ROLE_LABELS.get(user.get("role"), "")
    st.caption(f"已登入：{who}" + (f"（{label}）" if label else ""))
    _wide(st.button, "登出義消系統", key="portal_side_logout", on_click=_do_logout)


def render_portal_page():
    st.markdown(
        """
        <div class="main-header">
            <h1>🔐 臺東縣消防局民力運用及訓練科 — 義消系統統一登入</h1>
            <p>登入一次，即可進入專長資料庫、業務自主評核與訓練管制系統</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    render_portal_section()
    st.divider()
    if st.button("回到義消業務資訊看板", key="portal_back_home"):
        try:
            st.query_params.clear()
        except Exception:
            pass
        st.rerun()
