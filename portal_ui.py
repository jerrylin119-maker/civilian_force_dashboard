"""義消統一登入的畫面。

跟補捐助案件的帳號無關：那邊仍用 case_accounts，這邊用專長資料庫帳號與 Google 帳號。
沒有 [auth] 就不顯示 Google 按鈕；沒有 SSO_SHARED_SECRET 時，登入仍可用，但跳到其他系統的按鈕停用。
"""
from __future__ import annotations

from html import escape

import streamlit as st

import portal_accounts as pa
from styles import portal_theme as theme

_READONLY_SCOPE = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
_MISSING_SSO_NOTE = "尚未設定 SSO_SHARED_SECRET，暫時無法帶入登入狀態。請與業務科聯繫。"

# 入口卡片上的圖示與一句話說明（只影響畫面；系統名稱、網址與跳轉參數仍以 portal_accounts.JUMP_TARGETS 為準）
_SYSTEM_CARD_META = {
    "specialty": ("🧑‍🚒", "人員專長與裝備清冊、服務證製作"),
    "assessment": ("📝", "各單位填寫業務自評表，評核前先自我檢視"),
    "training": ("🎯", "訓練場次填報、成果與核銷"),
    "subsidy": ("💰", "補捐助申請、核銷規定與案件登錄"),
}


def load_portal_secrets() -> dict:
    try:
        src = st.secrets
    except Exception:
        return {}
    found = {}
    for key in (
        pa.SECRET_SERVICE_ACCOUNT, pa.SECRET_ACCOUNT_SHEET, pa.SECRET_HASH_SCHEME,
        pa.SECRET_MAP_SHEET, pa.SECRET_SSO, pa.SECRET_TRAINING_URL, "auth", "case_registry",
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
    info = pa.service_account_from_secrets(secrets)
    if not info or info.get("client_email") != client_email:
        raise pa.SheetFormatError("服務帳戶")
    return fetch_sheet_values(info, spreadsheet_id, tab)


def _read_tab(secrets, spreadsheet_id: str, tab: str):
    info = pa.service_account_from_secrets(secrets)
    if not info or not spreadsheet_id:
        return None
    return _cached_tab(spreadsheet_id, tab, info["client_email"])


def _optional_unit_rows(secrets):
    sheet_id = pa.secret_text(secrets, pa.SECRET_MAP_SHEET)
    if not sheet_id or not pa.service_account_from_secrets(secrets):
        return None
    try:
        return _read_tab(secrets, sheet_id, pa.MAP_UNIT_TAB)
    except Exception:
        return None


def _optional_account_rows(secrets):
    """專長資料庫帳號表。讀不到時不擋 Google 登入，只是少一個角色判斷。"""
    sheet_id = pa.secret_text(secrets, pa.SECRET_ACCOUNT_SHEET)
    if not sheet_id or not pa.service_account_from_secrets(secrets):
        return None
    try:
        return _read_tab(secrets, sheet_id, pa.ACCOUNT_TAB)
    except Exception:
        return None


def _do_logout():
    user = st.session_state.get("portal_user") or {}
    google = user.get("method") == "google"
    st.session_state.pop("portal_user", None)
    if user.get("subsidy_only"):
        st.session_state.pop("case_user", None)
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
    if not sheet_id or not pa.service_account_from_secrets(secrets):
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


def _card_columns(count, compact):
    """入口卡片的欄位：側邊欄一張一列，主畫面兩張一列（手機版由 CSS 自動改成單欄）。"""
    if compact:
        return [st.container() for _ in range(count)]
    columns = []
    for start in range(0, count, 2):
        columns.extend(st.columns(2))
    return columns[:count]


def _system_card(key, label, compact, tag=""):
    """一張白底入口卡片：圖示、系統名稱、簡短說明。回傳容器，按鈕由呼叫端放進去。"""
    icon, desc = _SYSTEM_CARD_META.get(key, ("🔗", ""))
    card = theme.card_container(f"pt-sys-{key}" + ("-side" if compact else ""))
    if compact:  # 側邊欄很窄，只留圖示與名稱
        desc, tag = "", ""
    card.markdown(theme.system_card_head(icon, label, desc, tag), unsafe_allow_html=True)
    return card


def _render_jumps(user, secrets, compact=False):
    secret = pa.secret_text(secrets, pa.SECRET_SSO)
    training = pa.secret_text(secrets, pa.SECRET_TRAINING_URL)
    st.markdown(theme.section_title("進入其他系統"), unsafe_allow_html=True)
    st.caption("按下按鈕會另開分頁，並帶入剛剛的登入狀態。連結大約 15 分鐘內有效，請直接點，不要把網址轉傳給別人。若打不開，回到這一頁再按一次。")
    if not secret:
        st.info(_MISSING_SSO_NOTE)
    links = pa.build_jump_links(user, secret, training)
    columns = _card_columns(len(links) + 1, compact)
    for column, item in zip(columns, links):
        with column:
            with _system_card(item["key"], item["label"], compact):
                if item["url"]:
                    _wide(st.link_button, "進入系統 ↗", item["url"], type="primary")
                else:
                    _wide(st.button, "暫時無法進入", disabled=True, key=f"portal_jump_off_{item['key']}")
                    if item["note"] and secret:
                        st.markdown(f'<div class="pt-sys-note">{escape(item["note"])}</div>',
                                    unsafe_allow_html=True)
    with columns[-1]:
        _render_subsidy_sso_link(user, secret, compact)


def _render_subsidy_sso_link(user, secret, compact=False):
    """登入後的補捐助按鈕：帶通行證，直接登入並打開計畫書產生器。"""
    import sso

    url = None
    if secret:
        try:
            url = sso.append_sso(pa.SUBSIDY_GENERATOR_URL, sso.sign_token(secret, user))
        except sso.TokenError:
            url = None
    if url:
        with _system_card("subsidy", "補捐助專區", compact, tag="計畫書產生器"):
            st.markdown('<div class="pt-sys-note">會直接以本單位的補捐助帳號登入，並打開計畫書產生器。'
                        '業務科室帳號仍在補捐助頁用原帳密登入。</div>', unsafe_allow_html=True)
            _wide(st.link_button, "進入計畫書產生器 ↗", url, type="primary")
    else:
        _render_subsidy_link(compact)


def _render_subsidy_link(compact=False):
    """補捐助專區不用統一登入：任何人都能瀏覽，案件登錄仍用業務科帳號在那一頁登入。"""
    with _system_card("subsidy", "補捐助專區", compact, tag="免登入瀏覽"):
        st.markdown('<div class="pt-sys-note">補捐助專區不需要先登入就能瀏覽；案件登錄仍用業務科的帳號密碼，'
                    '在補捐助頁登入。</div>', unsafe_allow_html=True)
        _wide(st.link_button, "進入補捐助專區 ↗", pa.SUBSIDY_URL)


def _render_jump_preview(compact=False):
    """還沒登入時先列出各系統；點了只提示要先登入，不會開出連結。"""
    st.markdown(theme.section_title("可前往的系統"), unsafe_allow_html=True)
    targets = list(pa.JUMP_TARGETS)
    columns = _card_columns(len(targets) + 1, compact)
    for column, item in zip(columns, targets):
        with column:
            with _system_card(item["key"], item["label"], compact, tag="需登入"):
                if _wide(st.button, "登入後進入", key=f"portal_jump_preview_{item['key']}"):
                    st.session_state["portal_jump_need_login"] = item["label"]
    with columns[-1]:
        _render_subsidy_link(compact)
    wanted = st.session_state.get("portal_jump_need_login")
    if wanted:
        st.warning(f"請先在上方登入，才能進入「{wanted}」。")


def _render_logged_in(user, secrets, compact=False):
    st.session_state.pop("portal_jump_need_login", None)
    if user.get("subsidy_only"):
        _render_subsidy_only(user, compact)
        return
    label = pa.ROLE_LABELS.get(user.get("role"), "單位")
    scope = {
        pa.ROLE_UNIT: "可以進入本單位的系統",
        pa.ROLE_BATTALION: "可以進入所屬大隊各單位的系統",
        pa.ROLE_ADMIN: "可以進入全部單位的系統",
    }.get(user.get("role"), "")
    who = user.get("display") or user.get("unit") or user.get("acct") or ""
    google_line = ""
    if user.get("method") == "google" and user.get("email"):
        google_line = f'<span class="pt-login-scope">Google 帳號：{escape(user["email"])}</span>'
    with theme.card_container("pt-login-card-status" + ("-side" if compact else "")):
        st.markdown(
            f'<div class="pt-login-status">已登入：<strong>{escape(who)}</strong>（{escape(label)}）'
            f'<span class="pt-login-scope">{escape(scope)}。</span>{google_line}</div>',
            unsafe_allow_html=True,
        )
        _wide(st.button, "登出", key="portal_logout", on_click=_do_logout)
    _render_jumps(user, secrets, compact)


def unified_login_ready(secrets=None) -> bool:
    secrets = load_portal_secrets() if secrets is None else secrets
    return bool(pa.service_account_from_secrets(secrets) and pa.secret_text(secrets, pa.SECRET_ACCOUNT_SHEET))


def unified_authenticate(account, password, secrets=None):
    """用專長資料庫帳號密碼登入。回傳 (identity, 錯誤訊息)。入口網站與補捐助專區共用。"""
    secrets = load_portal_secrets() if secrets is None else secrets
    if not unified_login_ready(secrets):
        return None, "帳號密碼登入尚未設定完成，請與業務科聯繫。"
    if not str(account or "").strip() or not str(password or ""):
        return None, "請輸入帳號與密碼"
    scheme = pa.secret_text(secrets, pa.SECRET_HASH_SCHEME) or None
    try:
        rows = _read_tab(secrets, pa.secret_text(secrets, pa.SECRET_ACCOUNT_SHEET), pa.ACCOUNT_TAB)
        identity, err = pa.authenticate(rows, account, password, scheme, _optional_unit_rows(secrets))
    except pa.SheetFormatError:
        return None, "帳號表欄位無法讀取，請與業務科聯繫。"
    except Exception:
        return None, "目前無法讀取帳號資料，請稍後再試或與業務科聯繫。"
    if not identity:
        return None, err or "帳號或密碼錯誤"
    return identity, ""


def subsidy_account_login(account, password):
    """業務科室與利稻、泰源、都蘭、搜救犬分隊的 ttfd 帳號：專長資料庫沒有這些帳號，
    改用補捐助專區自己的密碼核對。回傳 (identity, 補捐助帳號, 錯誤訊息)；不是這類帳號回傳 (None, None, "")。"""
    import subsidy_sso

    login = subsidy_sso.section_login_for_id(account)
    if not login:
        return None, None, ""
    if not str(password or ""):
        return None, None, "請輸入帳號與密碼"
    try:
        import case_pages
        book = case_pages.get_accounts(case_pages.get_registry(case_pages.get_config()))
        acct, err = book.login(login, password)
    except Exception:
        return None, None, "目前無法讀取補捐助帳號資料，請稍後再試或與業務科聯繫。"
    if not acct:
        return None, None, err or "帳號或密碼錯誤"
    identity = {"method": "subsidy", "subsidy_only": True, "acct": str(account).strip(),
                "display": acct.unit or acct.login, "unit": acct.unit, "battalion": acct.battalion,
                "role": pa.ROLE_UNIT}
    return identity, acct, ""


def _render_subsidy_only(user, compact=False):
    """補捐助專用帳號登入後：只有補捐助專區（其他系統沒有這個帳號）。"""
    who = user.get("display") or user.get("acct") or ""
    with theme.card_container("pt-login-card-status" + ("-side" if compact else "")):
        st.markdown(
            f'<div class="pt-login-status">已登入：<strong>{escape(who)}</strong>（補捐助專區帳號）'
            '<span class="pt-login-scope">這個帳號只用於補捐助專區；專長資料庫、業務自主評核、訓練管制系統'
            '請用各單位在專長資料庫的帳號登入。</span></div>',
            unsafe_allow_html=True,
        )
        _wide(st.button, "登出", key="portal_logout", on_click=_do_logout)
    with _system_card("subsidy", "補捐助專區", compact, tag="已登入"):
        st.markdown('<div class="pt-sys-note">會以這個帳號直接進入補捐助專區。</div>', unsafe_allow_html=True)
        if _wide(st.button, "進入補捐助專區", key="portal_subsidy_only_go", type="primary"):
            try:
                st.query_params["view"] = "subsidy"
            except Exception:
                pass
            st.rerun()


def _render_password_login(secrets, compact=False):
    if not unified_login_ready(secrets):
        st.info("帳號密碼登入尚未設定完成。設定完成後，請使用義消專長資料庫的帳號與密碼。")
        return
    with st.form("portal_password_login"):
        account = st.text_input("帳號", placeholder="與義消專長資料庫相同")
        st.caption("業務科室與利稻、泰源、都蘭、搜救犬分隊：用 ttfd 帳號與補捐助密碼（只能進補捐助專區）。")
        password = st.text_input("密碼", type="password")
        submitted = _wide(st.form_submit_button, "登入", type="primary")
    if not submitted:
        return
    sub_identity, sub_acct, sub_err = subsidy_account_login(account, password)
    if sub_identity or sub_err:
        if not sub_identity:
            st.error(sub_err)
            return
        st.session_state["portal_user"] = sub_identity
        st.session_state["case_user"] = sub_acct
        st.rerun()
    identity, err = unified_authenticate(account, password, secrets)
    if not identity:
        st.error(err)
        return
    st.session_state["portal_user"] = identity
    st.rerun()


def _render_google_button(secrets):
    if pa.auth_is_ready(secrets):
        st.markdown('<div class="pt-login-divider">或</div>', unsafe_allow_html=True)
        st.markdown('<div class="pt-login-label"><span class="pt-step">G</span>Google 帳號登入</div>',
                    unsafe_allow_html=True)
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


def render_portal_section(compact=False):
    """登入區塊。主看板放在左側欄（compact=True），?view=portal 專用頁放在主畫面。"""
    try:
        _render_portal_section(compact)
    except Exception:
        import traceback
        traceback.print_exc()
        st.warning("統一登入暫時無法顯示，請稍後再試。看板其他功能不受影響。")


_LOGIN_TITLE = "🔐 義消系統統一登入"
_LOGIN_LEAD = "各分隊、大隊只要在這裡登入一次，就可以進入義消專長資料庫、業務自主評核和訓練管制系統，不必各自再登入一次。"


def _render_portal_section(compact=False):
    secrets = load_portal_secrets()
    blocked = _sync_google(secrets) if pa.auth_is_ready(secrets) else False
    user = None if blocked else st.session_state.get("portal_user")
    if user:
        st.markdown(f"#### {_LOGIN_TITLE}" if compact else f"### {_LOGIN_TITLE}")
        _render_logged_in(user, secrets, compact)
        return
    # 白底登入卡片：上面是單位帳號密碼，下面是 Google 登入，驗證流程與原本相同。
    # 主畫面時卡片置中（手機版由 CSS 改成單欄滿版）；側邊欄直接放。
    middle = st.container() if compact else st.columns([1, 1.6, 1])[1]
    with middle, theme.card_container("pt-login-card" + ("-side" if compact else "")):
        st.markdown(
            f'<div class="pt-login-title">{_LOGIN_TITLE}</div><p class="pt-login-lead">{_LOGIN_LEAD}</p>'
            '<div class="pt-login-label"><span class="pt-step">1</span>單位帳號登入</div>',
            unsafe_allow_html=True,
        )
        _render_password_login(secrets, compact)
        _render_google_button(secrets)
    _render_jump_preview(compact)


def render_sidebar_title():
    """側邊欄最上方的網站名稱。"""
    st.markdown(f'<div class="pt-sidebar-brand"><span class="pt-brand">{theme.BRAND_LABEL}</span></div>',
                unsafe_allow_html=True)
    st.title("民力科系統入口網站")
    st.caption("臺東縣消防局 民力運用及訓練科")


def render_sidebar_intro():
    """側邊欄登入框下方：這個網站是什麼、怎麼登入、各系統做什麼。"""
    st.markdown(
        "這裡是民力科各系統的入口。先登入，再前往需要的系統。\n\n"
        "**怎麼登入**\n\n"
        "義消單位：用專長資料庫的帳號密碼，或 Google 帳號，在左側上方登入。\n\n"
        "補捐助案件：仍用業務科的帳號密碼，在補捐助頁登入。\n\n"
        "**各系統**\n\n"
        "- 義消專長資料庫（人員專長與裝備清冊）\n"
        "- 義勇消防組織業務自主評核（各單位填寫自評）\n"
        "- 116年義消訓練管制系統（訓練場次填報、成果與核銷）\n"
        "- 補捐助案件專區（申請、核銷與案件登錄）\n"
        "- 本網站其他分頁（義消業務、福利、訓練說明，以及意見回報）"
    )
    st.caption("帳號或登入問題請洽民力運用及訓練科")


def render_portal_page():
    st.markdown(
        theme.header_html(
            "臺東縣消防局民力運用及訓練科 — 義消系統統一登入",
            "登入一次，即可進入專長資料庫、業務自主評核與訓練管制系統",
        ),
        unsafe_allow_html=True,
    )
    render_portal_section()
    st.divider()
    if st.button("回到義消及訓練業務資訊站", key="portal_back_home"):
        try:
            st.query_params.clear()
        except Exception:
            pass
        st.rerun()
