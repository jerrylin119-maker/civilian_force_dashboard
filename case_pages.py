"""案件登錄與管制的 Streamlit 畫面。邏輯都在 case_registry.py，這裡只負責顯示與收資料。

設定放在 Streamlit Secrets（沒有設定時整個功能不出現，不影響現有網站）：

    [case_registry]
    backend = "sheet"                 # 或 "memory"（示範，資料不保存）
    spreadsheet_id = "..."
    worksheet = "表單回應 1"
    [case_registry.service_account]   # 服務帳號 JSON 的內容
    ...

帳號不放在 Secrets：第一次連線時依組織架構在試算表建立「帳號」工作表（只存雜湊）。
登入頁不列出全部單位，也不公告初始密碼。還沒更換初始密碼的帳號只能先改密碼。
"""
from __future__ import annotations

import time

import pandas as pd
import streamlit as st

import case_accounts as ca
import case_registry as cr
import suggestions as sg

CASE_CACHE_TTL = 45

STAGE_ORDER = ["first_review", "second_review", "reply", "settle_first", "settle_second", "defect", "note"]

# 各階段畫面欄位：(key, 標籤, 型態, 選項)
# approve / settle 是固定清單。return_reason 只在退回時必填，寫進異動紀錄，不寫進案件主表。
STAGE_WIDGETS = {
    "first_review": [("first_result", "審核結果", "select", [""] + cr.FIRST_REVIEW_RESULTS),
                     ("first_by", "審核人員（留空會填您的名稱）", "text", None),
                     ("return_reason", "退回原因（選「退回分隊修正」時必填，會顯示給分隊）", "area", None)],
    "second_review": [("received", "已收件", "bool", None), ("section_dept", "承辦單位（主辦科室；只有公所補捐為所屬大隊。改選其他單位＝轉交，轉交後您就看不到這案）",
                                             "lead", None),
                      ("section_officer", "承辦人", "text", None),
                      ("apply_doc_no", "申請補助發文字號（陳報單收文字號）（多筆請換行）", "area", None)],
    "reply": [("approve_status", "補助單位核准進度（函文給補捐單位後選「本局已函文」，案件進入補捐小組審核；核准後選「補捐單位已核准」，核准函回寄分隊後下方選「已回寄」，案件交回分隊執行）",
               "approve", None),
              ("approve_no", "核准案號（或公文文號）", "area", None),
              ("approve_amount", "核准金額", "area", None), ("letter_back", "核准函是否回寄分隊（選「已回寄」，案件交回分隊執行計畫；核准進度會一併改成「補捐單位已核准」）", "letter", None)],
    "settle_first": [("settle_first_result", "核銷初審結果", "select", [""] + cr.FIRST_REVIEW_RESULTS),
                     ("settle_first_by", "審核人員（留空會填您的名稱）", "text", None),
                     ("return_reason", "退回原因（選「退回分隊修正」時必填，會顯示給分隊）", "area", None)],
    "settle_second": [("settle_doc_no", "核銷發文字號", "area", None), ("settle_amount", "核銷金額", "area", None),
                      ("settle_status", "核銷進度（選「已函發」即結案）", "settle", None)],
    "defect": [("no_defect", "審查無缺失", "bool", None), ("defect", "簡寫缺失", "text", None)],
    "note": [("note", "備註（日期異動等）", "area", None)],
}


# ---------------------------------------------------------------- 設定與連線
def get_config():
    try:
        cfg = st.secrets.get("case_registry")
    except Exception:
        return None
    return dict(cfg) if cfg else None


@st.cache_resource(show_spinner=False)
def _make_store(backend, spreadsheet_id, worksheet, sa_items, revision=0):
    """試算表連線只建立一次並記住。revision 是案件模組版本：程式更新後一定換新連線，
    不會沿用舊版程式建立的物件（舊物件缺新功能會出錯）。"""
    if backend == "memory":
        return cr.MemoryStore()
    return cr.SheetStore(spreadsheet_id, worksheet, dict(sa_items))


def get_registry(cfg):
    sa = cfg.get("service_account") or {}
    store = _make_store(cfg.get("backend", "sheet"), cfg.get("spreadsheet_id", ""),
                        cfg.get("worksheet", "表單回應 1"), tuple(sorted(dict(sa).items())),
                        revision=cr.MODULE_REVISION)
    if not isinstance(store, (cr.MemoryStore, cr.SheetStore)):    # 舊版類別建立的物件：清掉重建
        _make_store.clear()
        store = _make_store(cfg.get("backend", "sheet"), cfg.get("spreadsheet_id", ""),
                            cfg.get("worksheet", "表單回應 1"), tuple(sorted(dict(sa).items())),
                            revision=cr.MODULE_REVISION)
    return cr.CaseRegistry(store)


@st.cache_resource(show_spinner=False)
def _seed_accounts(_store, key):
    """每個伺服器程序只檢查一次：帳號工作表不存在或缺帳號就補上。"""
    return ca.AccountBook(_store).ensure_seeded()


def get_accounts(reg):
    _seed_accounts(reg.store, id(reg.store))
    return ca.AccountBook(reg.store)


def is_enabled():
    return get_config() is not None


# ---------------------------------------------------------------- 登入
def _account_label(account):
    return cr.account_menu_label(account)


def _case_cache_key(reg):
    return f"case_cache_{id(reg.store)}"


def cached_cases(reg):
    """同一輪重繪、以及短時間內換分頁，不再重讀案件表。"""
    return cr.cached_value(st.session_state, _case_cache_key(reg), time.time(), CASE_CACHE_TTL, reg.cases)


def invalidate_cases(reg):
    try:
        st.session_state.pop(_case_cache_key(reg), None)
    except Exception:
        pass


def _sheet_busy_text(exc):
    """試算表讀寫失敗時給使用者看的話。"""
    return cr.sheet_error_text(exc)


def _logout_case_user():
    # 也清掉入口網站登入，否則補捐助專區會馬上再自動登入回來
    for key in ("case_user", "case_handoff", "case_handoff_detail", "case_nav", "portal_user"):
        st.session_state.pop(key, None)


def render_login_status_bar(can_jump=False):
    """補捐助各子頁頁首：目前登入的單位，以及待辦件數。"""
    if not is_enabled():
        return
    acct = st.session_state.get("case_user")
    if acct is None:
        return
    pending = []
    if not acct.must_change:
        try:
            reg = get_registry(get_config())
            pending = reg.action_cases(acct, cached_cases(reg))
        except Exception:
            pending = []
    left, mid, right = st.columns([5, 1.4, 1])
    badge = f"　🔔 {len(pending)} 件待處理" if pending else ""
    left.markdown(f"**👤 目前登入：{_account_label(acct)}**{badge}")
    if acct.role != cr.ROLE_TEAM:
        mid.button("💡 建議修正", key="case_header_suggest", on_click=_open_suggest,
                   help="用的時候想到可以改進的地方，都可以在這裡提出")
    right.button("登出", key="case_header_logout", on_click=_logout_case_user)
    if not pending:
        return
    lines = "、".join(f"{c.case_no}（{c['plan_name'][:16]}）" for c in pending[:8])
    extra = f" 等共 {len(pending)} 件" if len(pending) > 8 else ""
    st.warning(f"🔔 您有 {len(pending)} 件案件待審核：{lines}{extra}")
    if can_jump:
        st.button("前往處理案件", key="case_header_jump", on_click=_open_case_queue)


def is_team_user():
    """目前登入的是補捐小組：補捐助專區只顯示案件列表。"""
    acct = st.session_state.get("case_user")
    return acct is not None and getattr(acct, "role", "") == cr.ROLE_TEAM


def _open_case_queue():
    st.session_state["top_main_nav"] = "📮 案件登錄"
    st.session_state["case_nav"] = "✍️ 處理案件"


def _open_suggest():
    st.session_state["top_main_nav"] = "📮 案件登錄"
    st.session_state["case_nav"] = "💡 建議修正"


def _login_box(book):
    """一個登入框：義消單位用專長資料庫帳號密碼；業務科室用 ttfd 帳號＋補捐助密碼。"""
    import portal_ui
    import subsidy_sso

    st.markdown("#### 🔐 登入")
    st.caption("義消大隊、分隊：與義消專長資料庫、入口網站同一組帳號密碼。業務科室，以及利稻、泰源、都蘭、搜救犬分隊：用自己的 ttfd 帳號（例如緊急救護科 ttfd035）與補捐助密碼。")
    with st.form("case_login"):
        account = st.text_input("帳號", placeholder="例如 ttfd003")
        pw = st.text_input("密碼", type="password")
        go = st.form_submit_button("登入", type="primary")
    if not go:
        return
    if not str(account or "").strip() or not pw:
        st.error("請輸入帳號與密碼")
        return
    section = subsidy_sso.section_login_for_id(account)
    if section:
        acct, err = book.login(section, pw)
        if not acct:
            st.error(err or "帳號或密碼錯誤")
            return
        st.session_state["case_user"] = acct
        st.rerun()
    if not portal_ui.unified_login_ready():
        st.error("義消單位的統一登入尚未設定完成，請洽民力運用及訓練科。")
        return
    identity, err = portal_ui.unified_authenticate(account, pw)
    if not identity:
        st.error(err)
        return
    try:
        acct = subsidy_sso.find_case_account(book.load(), identity)
    except Exception as exc:
        st.error(_sheet_busy_text(exc))
        return
    if acct is None:
        st.error("您的單位還沒有補捐助帳號，請洽民力運用及訓練科。")
        return
    st.session_state["portal_user"] = identity
    st.session_state["case_user"] = acct
    st.rerun()


def render_team_view():
    """補捐小組專用網址（?view=team）：不用帳號，只輸入「補捐小組」的密碼，進去就是案件列表。"""
    cfg = get_config()
    if cfg is None:
        st.info("案件登錄系統尚未啟用。")
        return
    try:
        reg = get_registry(cfg)
        book = get_accounts(reg)
    except Exception as exc:
        st.error("無法連線到案件資料：" + cr.sheet_error_text(exc))
        return
    acct = st.session_state.get("case_user")
    if acct is None or getattr(acct, "role", "") != cr.ROLE_TEAM:
        st.markdown("#### 🔐 補捐小組審核")
        st.caption("請輸入補捐小組密碼。忘記密碼請洽民力運用及訓練科。")
        with st.form("team_login"):
            pw = st.text_input("密碼", type="password")
            go = st.form_submit_button("進入", type="primary")
        if go:
            if not pw:
                st.error("請輸入密碼")
                return
            team, err = book.login(ca.TEAM_LOGIN, pw)
            if not team:
                st.error("密碼錯誤" if err and "密碼" in err else (err or "密碼錯誤"))
                return
            st.session_state.pop("portal_user", None)
            st.session_state["case_user"] = team
            st.rerun()
        return
    render_case_registry_page()


# ---------------------------------------------------------------- 共用
def _cases_df(cases, team=None):
    rows = []
    for c in cases:
        row = {
            "案件編號": c.case_no, "大隊": c["battalion"], "單位": c["unit"], "計畫名稱": c["plan_name"],
            "活動日期": c["date_start"], "爭取經費": cr.to_int(c["applied"]), "目前狀態": c.status,
            "輪到": cr.ROLE_LABELS.get(cr.pending_for(c), "—"),
        }
        if team is not None:
            row["補捐小組"] = (team.get(c.case_no) or {}).get("status", "")
        rows.append(row)
    return pd.DataFrame(rows)


def _visible(reg, acct):
    return reg.visible_cases(acct, cached_cases(reg))


def _flash():
    msg = st.session_state.pop("case_flash", None)
    if msg:
        st.success(msg)


# ---------------------------------------------------------------- 各頁
def _page_list(reg, acct):
    cases = _visible(reg, acct)
    mine = [c for c in cases if reg.is_mine(acct, c)]
    c1, c2, c3 = st.columns(3)
    c1.metric("案件數", len(cases))
    c2.metric("輪到我處理", len(mine))
    c3.metric("已結案", sum(1 for c in cases if c.status == "已結案"))
    only_mine = st.checkbox("只看輪到我處理的", value=bool(mine))
    show = mine if only_mine else cases
    if not show:
        st.info("目前沒有案件。")
        return
    st.dataframe(_cases_df(sorted(show, key=lambda c: c.case_no, reverse=True), team=reg.team_records()),
                 use_container_width=True, hide_index=True)


def _page_stats(reg, acct):
    """年度統計：件數與申請、核准、核銷金額，依大隊、補助來源、階段分列。範圍與案件總表相同（看得到的案件）。"""
    cases = _visible(reg, acct)
    years = cr.stat_years(cases)
    if not years:
        st.info("目前沒有案件可以統計。")
        return
    year = st.selectbox("年度（依案號開頭，例：116-台-0001 是 116 年度）", years,
                        format_func=lambda y: f"{y} 年度", key="case_stats_year")
    s = cr.case_stats(cases, year)
    t = s["total"]
    m = st.columns(5)
    m[0].metric("案件數", t["件數"])
    m[1].metric("已結案", t["已結案"])
    m[2].metric("申請金額", f"{t['申請金額']:,}")
    m[3].metric("核准金額", f"{t['核准金額']:,}")
    m[4].metric("核銷金額", f"{t['核銷金額']:,}")
    if acct.role in (cr.ROLE_UNIT, cr.ROLE_BATTALION) and not acct.is_admin:
        st.caption("範圍：您看得到的案件（與案件總表相同）。")

    def table(pairs, first):
        df = pd.DataFrame([{first: k, **v} for k, v in pairs])
        fmt = {c: "{:,}" for c in ("申請金額", "核准金額", "核銷金額")}
        return df.style.format(fmt) if not df.empty else df

    st.markdown("##### 各階段件數")
    st.dataframe(table([(k, {"件數": v["件數"], "申請金額": v["申請金額"]}) for k, v in s["by_stage"]], "階段"),
                 use_container_width=True, hide_index=True)
    st.caption("初審階段含待大隊初審、退回分隊修正、複審退回大隊；複審階段含待收件、複審中；"
               "核銷階段含待大隊核銷初審、核銷退回、核銷複審中、核銷辦理中。")
    st.markdown("##### 依大隊")
    st.dataframe(table(s["by_battalion"], "大隊"), use_container_width=True, hide_index=True)
    st.markdown("##### 依補助來源")
    st.dataframe(table(s["by_source"], "補助來源"), use_container_width=True, hide_index=True)
    st.caption("一個案件有多個補助來源時，各來源都會算一次，所以這張表的合計會大於總件數。"
               "公所、縣府、議會指直接補助；議員、代表指建議補助款。")


def _page_new(reg, acct, pg):
    hand = st.session_state.get("case_handoff")
    ver = st.session_state.get("case_form_ver", 0)
    data = {}
    if hand:
        data = dict(hand)
        st.success(f"已從計畫書產生器帶入「{hand['plan_name']}」（檢核無錯誤）。請核對後補上不足的欄位。")
    else:
        st.warning("這份資料沒有經過計畫書產生器檢核。建議先用「✏️ 計畫書產生器」製作並通過檢核，再回來登錄。")
    is_unit = acct.role == cr.ROLE_UNIT
    lock_battalion = acct.role in (cr.ROLE_UNIT, cr.ROLE_BATTALION)
    with st.form(f"case_new_{ver}"):
        bn_list = cr.BATTALIONS
        bn_default = acct.battalion if acct.battalion in bn_list else bn_list[0]
        battalion = st.selectbox("所屬大隊", bn_list, index=bn_list.index(bn_default), disabled=lock_battalion)
        if lock_battalion:
            st.caption("所屬大隊已鎖定為您登入的大隊，不能改成其他大隊。")
        unit = st.text_input("承辦單位（大隊本身辦理填大隊名稱）",
                             value=acct.unit if is_unit else (data.get("unit", "") or acct.battalion), disabled=is_unit)
        officer = st.text_input("承辦人", value=data.get("officer", ""))
        purpose = st.selectbox("經費用途", cr.PURPOSES,
                               index=cr.PURPOSES.index(data["purpose"]) if data.get("purpose") in cr.PURPOSES else 0)
        plan_name = st.text_input("計畫名稱", value=data.get("plan_name", ""))
        d1, d2 = st.columns(2)
        ds = d1.text_input("活動日期（始）YYYY/M/D", value=cr.date_text(data.get("date_start", "")))
        de = d2.text_input("活動日期（末）YYYY/M/D", value=cr.date_text(data.get("date_end", "")))
        m1, m2 = st.columns(2)
        total = m1.number_input("計畫總經費概算（新臺幣）", min_value=0, step=100, value=int(data.get("total", 0)))
        applied = m2.number_input("爭取經費（新臺幣）", min_value=0, step=100, value=int(data.get("applied", 0)))
        source_kind = st.text_input("補助款來源", value=data.get("source_kind", ""))
        source_detail = st.text_input("補助款來源細項（○○議員、○○代表、○○公所；同一計畫有多個來源請全部填在這一案）",
                                      value=data.get("source_detail", ""))
        leads = [""] + list(cr.SECTION_DEPTS) + list(cr.BATTALIONS)
        lead = st.selectbox("主辦單位（依業務權責選科室；只有公所補捐選所屬大隊；不確定可留空，由科室接案）", leads,
                            index=leads.index(data.get("section_dept")) if data.get("section_dept") in leads else 0)
        go = st.form_submit_button("送出登錄", type="primary")
    if go:
        if acct.role in (cr.ROLE_UNIT, cr.ROLE_BATTALION) and acct.battalion:
            battalion = acct.battalion
        if is_unit and acct.unit:
            unit = acct.unit
        try:
            case_no = reg.submit(acct, {
                "battalion": battalion, "unit": unit, "officer": officer, "purpose": purpose, "plan_name": plan_name,
                "date_start": ds, "date_end": de, "total": total, "applied": applied,
                "source_kind": source_kind, "source_detail": source_detail, "section_dept": lead,
                "year": (hand or {}).get("year", ""),
            }, source="計畫產生器" if hand else "手動填寫",
               detail=st.session_state.get("case_handoff_detail") if hand else None)
        except cr.RegistryError as exc:
            reg.log_event(acct, "登錄未成功", str(exc), "計畫產生器" if hand else "手動填寫")
            st.error(str(exc))
            return
        except Exception as exc:
            reg.log_event(acct, "登錄失敗", f"{type(exc).__name__}", "計畫產生器" if hand else "手動填寫")
            st.error(f"寫入失敗，案件沒有登錄：{type(exc).__name__}。請稍後再試或通知管理者。")
            return
        st.session_state.pop("case_handoff", None)
        st.session_state.pop("case_handoff_detail", None)
        invalidate_cases(reg)
        st.session_state["case_form_ver"] = ver + 1
        st.session_state["case_flash"] = f"✅ 已登錄。案件編號：{case_no}　請把單號寫在紙本文件上。"
        st.rerun()


def _progress_input(label, current, choices, normalize, canonical):
    opts, start = cr.progress_options(current, choices, normalize)
    picked = st.selectbox(label, opts, index=opts.index(start) if start in opts else 0,
                          format_func=lambda v: v or "（尚未填寫）")
    raw = cr._clean(current)
    if raw and normalize(raw) != raw and normalize(raw) in choices:
        st.caption(f"目前試算表記的是「{raw}」，先視同「{normalize(raw)}」。按儲存會改寫成「{normalize(raw)}」。")
    elif raw and raw not in choices:
        st.caption("這是以前自由輸入的內容，不會因此進入下一階段。請改選清單中的項目。")
    return picked


def _review_hints(case, detail):
    lines = [f"案件編號：{case.case_no}（請核對紙本計畫與陳報單是否寫上這個案號）"]
    head = cr._clean(detail.get("headcount"))
    lines.append(f"系統人數：{head}" if head else "系統沒有登錄人數，請對紙本名冊自行清點。")
    start = cr._parse_date(case["date_start"])
    if start:
        due = cr.one_month_before(start)
        lines.append(f"活動日 {case['date_start']}，活動前 1 個月是 {due.year}年{due.month}月{due.day}日。請確認紙本是否在這天以前送達。")
    else:
        lines.append("這件案子沒有活動日期（設備類或未填），送件期限請自行判斷。")
    return lines


def _stage_form(reg, acct, case, stage, expanded):
    widgets = STAGE_WIDGETS[stage]
    with st.expander(cr.STAGE_LABELS[stage], expanded=expanded):
        if cr.battalion_led(case) and stage in cr.DEPT_STAGES:
            st.caption(f"本案只有公所補捐，由{case['section_dept']}主辦（初審、複審、發文），這個階段由大隊辦理。")
        if acct.is_admin and (cr.stage_is_locked(case, stage) or (stage == "first_review" and acct.role != cr.ROLE_BATTALION)):
            st.caption("您正在以民力訓練科權限修改。儲存後會記入異動紀錄，來源為「管理者覆核」。只改這個階段，不會自動清掉後面已填的欄位。")
        agencies = _case_agencies(reg, case) if stage == "reply" else []
        multi = len(agencies) >= 2
        if stage in ("settle_first", "settle_second"):
            _show_settle_checks(reg, case)
        with st.form(f"stage_{stage}_{case.case_no}"):
            vals = {}
            review_checked = None
            per_agency = []
            if multi:
                per_agency = _agency_reply_inputs(case, agencies)
            if stage == "first_review":
                manual = not reg.submitted_by_generator(case.case_no)
                detail = reg.submission_detail(case.case_no) or {}
                saved = set(detail.get("review_checks") or [])
                if manual:
                    st.warning("非產生器定稿，請逐項審")
                for line in _review_hints(case, detail):
                    st.caption(line)
                review_checked = []
                for key, label in cr.review_items(manual):
                    if st.checkbox(label, value=key in saved):
                        review_checked.append(key)
                st.caption("要選「通過」，上面每一項都要勾。沒勾的請改選「退回分隊修正」並寫原因。")
            for key, label, kind, opts in widgets:
                cur = case[key]
                if multi and key in ("approve_status", "approve_no", "approve_amount", "letter_back"):
                    continue                    # 多個補捐來源：上面已分機關填寫（核准函逐一轉交）
                if kind == "letter":
                    opts = list(cr.LETTER_BACK_CHOICES)
                    start = cr.normalize_letter_back(cur)
                    vals[key] = st.selectbox(label, opts, index=opts.index(start) if start in opts else 0)
                    if cur and start != cur:
                        st.caption(f"目前試算表記的是「{cur}」，先視同「{start}」，按儲存後改成標準寫法。")
                elif kind == "lead":
                    opts = cr.lead_choices(case)
                    start = cur or (acct.battalion if acct.role == cr.ROLE_BATTALION else acct.unit)
                    vals[key] = st.selectbox(label, opts, index=opts.index(start) if start in opts else 0)
                elif kind == "select":
                    start = cur or (acct.unit if key == "section_dept" else "")
                    vals[key] = st.selectbox(label, opts, index=opts.index(start) if start in opts else 0)
                elif kind == "approve":
                    vals[key] = _progress_input(label, cur, cr.APPROVE_STATUS_CHOICES, cr.normalize_approve_status, cr.APPROVED)
                elif kind == "settle":
                    vals[key] = _progress_input(label, cur, cr.SETTLE_STATUS_CHOICES, cr.normalize_settle_status, "已函發")
                elif kind == "bool":
                    vals[key] = st.checkbox(label, value=cr._truthy(cur))
                elif kind == "area":
                    vals[key] = st.text_area(label, value=cur)
                else:
                    default = cur or (acct.unit if key == "section_dept" else "")
                    vals[key] = st.text_input(label, value=default)
            go = st.form_submit_button("儲存")
        if go:
            if review_checked is not None:
                vals["review_checks"] = review_checked
            if multi:
                vals["approve_status"] = cr.overall_approve_status([r["status"] for r in per_agency])
                vals["approve_no"] = cr.format_agency_approvals(per_agency)
                total = sum(cr.to_int(r["amount"]) for r in per_agency)
                vals["approve_amount"] = str(total) if total else ""
                vals["letter_back"] = cr.agencies_letter_back(per_agency)
            try:
                diff = reg.update_stage(acct, case.case_no, stage, vals)
            except cr.RegistryError as exc:
                st.error(str(exc))
                return
            except Exception as exc:
                st.error(f"寫入失敗，沒有更新：{type(exc).__name__}")
                return
            invalidate_cases(reg)
            st.session_state["case_flash"] = "已儲存。" if diff else "沒有變更。"
            st.rerun()


def _show_settle_checks(reg, case):
    """核銷初審、複審：顯示分隊送核銷時的附件檢查結果。"""
    try:
        rows = (reg.submission_detail(case.case_no) or {}).get("settle_checks") or []
    except Exception:
        rows = []
    if not rows:
        st.caption("📎 分隊送核銷時沒有附件檢查紀錄（舊案件）。")
        return
    done = sum(1 for _, ok in rows if ok)
    st.markdown(f"**📎 分隊核銷附件檢查（{done}/{len(rows)} 項已勾選）** 請對照紙本：")
    st.markdown("\n".join(f"- {'☑' if ok else '☐'} {name}" for name, ok in rows))


def _case_agencies(reg, case):
    """這件案子的補捐機關（依縣政府、縣議會、各鄉鎮市公所排序）與各自申請金額。"""
    import settlement as sm
    try:
        detail = reg.submission_detail(case.case_no) or {}
    except Exception:
        detail = {}
    amounts = {}
    ctx = sm.ctx_from_snapshot(detail.get("snapshot"))
    if ctx is not None:
        for src in ctx.sources:
            payer = _pg().source_payer(src)
            amounts[payer] = amounts.get(payer, 0) + int(round(src.get("amount") or 0))
    for agency in cr.parse_agency_approvals(case["approve_no"]):
        amounts.setdefault(agency, 0)
    return [(a, amounts[a]) for a in sm.order_agencies(amounts)]


def _agency_reply_inputs(case, agencies):
    """④ 多個補捐來源時，每個機關分開填核准進度、案號、核准金額。"""
    saved = cr.parse_agency_approvals(case["approve_no"])
    legacy_status = cr.normalize_approve_status(case["approve_status"]) if not saved else ""
    st.markdown(f"**本案有 {len(agencies)} 個補捐來源，請依各機關分別填寫：**")
    rows = []
    for i, (agency, applied) in enumerate(agencies):
        cur = saved.get(agency, {})
        with st.container(border=True):
            st.markdown(f"**{i + 1}. {agency}**" + (f"（申請 {applied:,} 元）" if applied else ""))
            c1, c2, c3, c4 = st.columns([2, 2, 1.4, 1.6])
            opts = list(cr.APPROVE_STATUS_CHOICES)
            start = cur.get("status", legacy_status)
            status = c1.selectbox("核准進度", opts, index=opts.index(start) if start in opts else 0,
                                  format_func=lambda v: v or "（尚未填寫）", key=f"ag_st_{case.case_no}_{i}")
            no = c2.text_input("核准案號（或公文文號）", value=cur.get("no", ""), key=f"ag_no_{case.case_no}_{i}")
            amount = c3.number_input("核准金額", min_value=0, step=100, value=int(cur.get("amount") or 0),
                                     key=f"ag_amt_{case.case_no}_{i}")
            letter = c4.checkbox("核准函已轉交分隊", value=bool(cur.get("letter")), key=f"ag_lt_{case.case_no}_{i}",
                                 help="收到這個機關的核准函後直接轉交分隊保管，並勾選這裡")
        rows.append({"agency": agency, "status": status, "no": no, "amount": amount, "letter": letter})
    st.caption("各補捐單位核准有先後：收到哪個機關的核准函，就選「補捐單位已核准」、填案號金額、勾「核准函已轉交分隊」後儲存。"
               "所有補捐來源都有結果（核准或未獲補助），而且核准函都已轉交，案件才會交回分隊辦理計畫、製作核銷資料。")
    return rows


def _show_team_status(reg, case):
    """補捐小組登記的處理進度，給分隊、大隊、科室看（只記狀態，不改流程）。"""
    rec = reg.team_records().get(case.case_no)
    if not rec or not (rec.get("status") or rec.get("note")):
        if cr.in_team_stage(case):
            st.caption("補捐小組：尚未登記處理進度")
        return
    text = f"補捐小組處理進度：{rec.get('status') or '—'}（{rec.get('time', '')}）"
    if rec.get("note"):
        text += f"\n\n說明：{rec['note']}"
    (st.warning if rec.get("status") == "退回修正" else st.info)(text)


TEAM_PAGE = "📋 補捐小組審核"
TEAM_EMPTY = "（未處理）"   # 表格裡「還沒登記」的顯示文字，存檔時視為空白
TEAM_DONE = "已入案"        # 選了這個就算處理完，移到「已處理」
TEAM_TABS = ("待處理", "已處理")
_PLAN_PREFIX = "臺東縣消防局辦理"


def _short_plan(name):
    """計畫名稱去掉共同開頭「臺東縣消防局辦理」，表格比較不會太寬。"""
    name = str(name or "")
    return name[len(_PLAN_PREFIX):] if name.startswith(_PLAN_PREFIX) else name


def _team_rows(cases, records):
    rows = []
    for c in sorted(cases, key=lambda c: c.case_no, reverse=True):
        rec = records.get(c.case_no, {})
        rows.append({
            "案件編號": c.case_no, "單位": c["unit"], "計畫名稱": _short_plan(c["plan_name"]),
            "爭取經費": cr.to_int(c["applied"]), "發文字號": c["apply_doc_no"],
            "說明": rec.get("note", ""), "處理進度": rec.get("status") or TEAM_EMPTY,
        })
    return rows


TEAM_PASSWORD_TAB = "🔑 更改密碼"


def _team_view(reg, book, acct):
    """補捐小組畫面：一排按鈕切換 待處理／已處理／更改密碼。"""
    cases = _visible(reg, acct)
    records = reg.team_records()
    done = [c for c in cases if (records.get(c.case_no) or {}).get("status") == TEAM_DONE]
    todo = [c for c in cases if c not in done]
    labels = {TEAM_TABS[0]: "📋 待處理", TEAM_TABS[1]: "✅ 已處理", TEAM_PASSWORD_TAB: TEAM_PASSWORD_TAB}
    options = list(TEAM_TABS) + [TEAM_PASSWORD_TAB]
    if st.session_state.get("team_tab") not in options:
        st.session_state["team_tab"] = options[0]
    tab = st.radio("補捐小組", options, horizontal=True, label_visibility="collapsed",
                   format_func=lambda t: labels[t], key="team_tab")
    if tab == TEAM_PASSWORD_TAB:
        _page_password(book, acct)
        return
    st.caption(f"待處理 {len(todo)} 件 ・ 已處理 {len(done)} 件")
    _page_team(reg, acct, tab, todo if tab == TEAM_TABS[0] else done, records)


def _page_team(reg, acct, tab, show, records):
    """補捐小組案件表：處理進度在最後一欄用下拉選單選，選「已入案」就移到已處理。"""
    if not show:
        st.info("目前沒有待處理的案件。" if tab == TEAM_TABS[0] else "還沒有已入案的案件。")
        return
    st.caption("在最後一欄「處理進度」選已入案、退回修正或電話聯繫，需要時在「說明」寫原因，再按「儲存」。"
               "選「已入案」的案件會移到「已處理」。")
    df = pd.DataFrame(_team_rows(show, records))
    edited = st.data_editor(
        df, key=f"team_editor_{tab}", use_container_width=True, hide_index=True,
        height=min(38 + 35 * len(df), 38 + 35 * 10),   # 最多顯示 10 列，案件多時在表格內捲動，頁面不變長
        disabled=[c for c in df.columns if c not in ("說明", "處理進度")],
        column_config={
            "案件編號": st.column_config.TextColumn("案件編號", width="small"),
            "單位": st.column_config.TextColumn("單位", width="small"),
            "計畫名稱": st.column_config.TextColumn("計畫名稱", width="large"),
            "爭取經費": st.column_config.NumberColumn("爭取經費", format="%d", width="small"),
            "發文字號": st.column_config.TextColumn("發文字號", width="small"),
            "說明": st.column_config.TextColumn("說明", width="medium", help="退回修正請寫原因；電話聯繫可寫聯繫對象與結果"),
            "處理進度": st.column_config.SelectboxColumn(
                "處理進度", width="small", required=True,
                options=[TEAM_EMPTY] + [x for x in cr.TEAM_STATUS_CHOICES if x]),
        })
    if st.button("💾 儲存", type="primary", key="team_save"):
        saved, errors = save_team_edits(reg, acct, df, edited)
        if errors:
            st.error("\n\n".join(errors))
        if saved:
            st.session_state["case_flash"] = f"已儲存 {len(saved)} 件：" + "、".join(saved)
            st.rerun()
        elif not errors:
            st.info("沒有變更。")


def save_team_edits(reg, acct, before_df, after_df):
    """比對表格前後，只把有改的列寫回。回傳 (已儲存的案號, 錯誤訊息)。"""
    def _txt(v):
        if v is None:
            return ""
        try:
            if pd.isna(v):
                return ""
        except (TypeError, ValueError):
            pass
        text = str(v).strip()
        return "" if text == TEAM_EMPTY else text

    before = {r["案件編號"]: r for r in before_df.to_dict("records")}
    saved, errors = [], []
    for r in after_df.to_dict("records"):
        old = before.get(r["案件編號"], {})
        status, note = _txt(r.get("處理進度")), _txt(r.get("說明"))
        if status == _txt(old.get("處理進度")) and note == _txt(old.get("說明")):
            continue
        try:
            if reg.set_team_status(acct, r["案件編號"], status, note):
                saved.append(r["案件編號"])
        except cr.RegistryError as exc:
            errors.append(f"{r['案件編號']}：{exc}")
    return saved, errors


def _show_return_reason(reg, case):
    if "退回" not in case.status:
        return
    reason = reg.latest_return_reason(case.case_no)
    if case.status == cr.SECOND_RETURNED_STATUS:
        st.error(f"複審單位（{case['section_dept'] or '科室'}）退回大隊，原因：{reason or '（沒有留下原因）'}")
        st.caption("請在「② 大隊初審」判斷：問題已釐清就選「通過」交回複審單位；需要分隊修正或補件就選「退回分隊修正」並寫原因。")
        return
    if reason:
        st.error(f"退回原因：{reason}")
    else:
        st.warning("這件案子已退回，但沒有留下退回原因。請直接向大隊確認要修正的地方。")


def _render_submission_summary(reg, acct, case):
    """審核畫面上方的唯讀摘要。項目明細若沒寫進「案件內容」表，就明白標出來。"""
    try:
        detail = reg.submission_detail(case.case_no) or {}
    except Exception:
        detail = {}
    brief = cr.submission_brief(case, detail)
    st.markdown("##### 送審內容（唯讀）")
    for label, value in brief["fields"]:
        st.markdown(f"**{label}**　{value}")
    st.markdown("**項目明細**")
    if brief["items"]:
        for it in brief["items"]:
            remark = f"　{it['remark']}" if it.get("remark") else ""
            st.markdown(f"- {it['name']}　{it['qty']}{it['unit']} × {it['price']} 元＝{it['total']} 元{remark}")
    else:
        st.markdown("- 這件案子登錄時沒有把項目明細寫進系統，案件主表只有摘要欄位。")
    st.markdown("**附件／檢陳**")
    if brief["attachments"]:
        for name in brief["attachments"]:
            st.markdown(f"- {name}")
    else:
        st.markdown("- 沒有一併登錄的附件清單。紙本仍請附計畫書與概算表。")
    saved = detail.get("review_checks") or []
    if saved:
        labels = dict(cr.review_items(True))
        st.markdown("**大隊初審勾選**")
        for key in saved:
            st.markdown(f"- {labels.get(key, key)}")
    settle = detail.get("settle_checks") or []
    if settle:
        st.markdown("**📎 分隊核銷附件檢查**（分隊送核銷時勾選）")
        for name, ok in settle:
            st.markdown(f"- {'☑' if ok else '☐'} {name}")
    history = [r for r in reg.visible_log(acct) if r.get("案件編號") == case.case_no]
    st.markdown("**異動紀錄**")
    if history:
        for row in history[::-1][:8]:
            st.markdown(f"- {row.get('時間', '')}　{row.get('階段', '')}　{row.get('異動內容', '')}")
    else:
        st.markdown("- 尚無異動紀錄")


def _show_return_and_history(reg, acct, case):
    if "退回" in case.status:
        reason = reg.latest_return_reason(case.case_no)
        if reason:
            st.error(f"退回原因：{reason}")
        else:
            st.warning("這件案子已退回，但沒有留下退回原因。請直接向大隊確認要修正的地方。")
    mine = [r for r in reg.visible_log(acct) if r.get("案件編號") == case.case_no]
    if mine:
        with st.expander("這件案子的異動紀錄", expanded=("退回" in case.status and acct.role == cr.ROLE_UNIT)):
            st.dataframe(pd.DataFrame(mine[::-1]), use_container_width=True, hide_index=True)


def _stage_readonly(case, stage, view_only=False):
    lines = []
    for key, label, kind, _opts in STAGE_WIDGETS[stage]:
        if key not in cr.FIELDS:
            continue
        cur = case[key]
        if kind == "bool":
            shown = "是" if cr._truthy(cur) else "否"
        elif kind == "approve":
            shown = _progress_text(cur, cr.normalize_approve_status, cr.APPROVED)
        elif kind == "settle":
            shown = _progress_text(cur, cr.normalize_settle_status, "已函發")
        else:
            shown = cur or "—"
        lines.append(f"- {label.split('（')[0]}：{shown}")
    if view_only:
        with st.expander(cr.STAGE_LABELS[stage] + "（僅檢視）", expanded=False):
            st.markdown("\n".join(lines))
            st.caption("這個階段由主辦單位辦理，大隊可以查看進度，不能修改。")
        return
    with st.expander(cr.STAGE_LABELS[stage] + "（已鎖定）", expanded=False):
        st.markdown("\n".join(lines))
        st.caption("後面的階段已經開始，這裡不能再改。如需更正，請洽民力訓練科。")


def _progress_text(raw, normalize, canonical):
    raw = cr._clean(raw)
    if not raw:
        return "—"
    if normalize(raw) != raw:
        return f"{raw}（視同{normalize(raw)}）"
    return raw


def _page_handle(reg, acct):
    cases = list(_visible(reg, acct))
    if acct.is_admin:
        typed = st.text_input("管理者以案件編號開啟", placeholder="例如 115-成-0001",
                              help="可開啟其他科室已收件的案件，或修改已鎖定的前階段。修改會記入異動紀錄（管理者覆核）。")
        typed = typed.strip()
        if cr.CASE_NO_RE.match(typed):
            found = reg.get(typed)
            if found is None:
                st.warning(f"找不到案件 {typed}")
            elif all(c.case_no != found.case_no for c in cases):
                cases.append(found)
    if not cases:
        st.info("目前沒有案件。")
        return
    mine = [c.case_no for c in cases if reg.is_mine(acct, c)]
    options = sorted((c.case_no for c in cases), key=lambda n: (n not in mine, n))
    by_no = {c.case_no: c for c in cases}
    pick = st.selectbox("選擇案件", options, format_func=lambda n: (
        f"{'🔔 ' if n in mine else ''}{n}｜{by_no[n]['unit']}｜{by_no[n]['plan_name'][:24]}｜{by_no[n].status}"))
    case = by_no[pick]
    _show_return_reason(reg, case)
    _show_team_status(reg, case)
    _render_submission_summary(reg, acct, case)
    if acct.role == cr.ROLE_UNIT and (case.status in SETTLE_PACKAGE_STATUSES or case.status.startswith("核銷")):
        _settle_package(reg, acct, case)          # 核銷資料由申請單位（分隊）製作；大隊、科室不顯示
    if acct.role == cr.ROLE_UNIT:
        if case.status in (cr.EXECUTING, "核銷退回分隊修正"):
            _settle_submit_form(reg, acct, case)
        elif case.status == cr.SETTLE_WAITING:
            st.info("已送核銷，等大隊核銷初審。")
        elif cr.pending_for(case) == cr.ROLE_UNIT:
            _resubmit_form(reg, acct, case)
        elif (prog := cr.agency_progress(case)) and prog[1]:
            got = "、".join(prog[0]) if prog[0] else "尚無"
            st.info(f"📨 已收到核准函：{got}；尚待：{'、'.join(prog[1])}。"
                    "請先妥善保管已收到的核准函，等所有補捐來源都確認後，案件會交回分隊辦理計畫並製作核銷資料。")
        else:
            st.info("這件案子目前不需要分隊處理。")
        return
    current = {"待大隊初審": "first_review", "待業務科收件": "second_review", "業務科複審中（已收件）": "reply",
               "待大隊收件": "second_review", "大隊複審中（已收件）": "reply",
               cr.APPROVED: "reply", cr.SETTLE_WAITING: "settle_first", "核銷複審中": "settle_second",
               cr.SECOND_RETURNED_STATUS: "first_review"}.get(case.status)
    for stage in STAGE_ORDER:
        if reg.can_edit(acct, stage, case):
            _stage_form(reg, acct, case, stage, expanded=(stage == current))
            if stage == "second_review":
                _return_to_battalion_form(reg, acct, case)
        elif reg.can_edit(acct, stage, case, ignore_lock=True):
            _stage_readonly(case, stage)
        elif acct.role == cr.ROLE_BATTALION and reg.can_view(acct, case) and stage != "defect":
            _stage_readonly(case, stage, view_only=True)    # 直屬上級：看得到科室的辦理進度，不能改
    _next_step_notice(reg, acct, case)


def _next_step_notice(reg, acct, case):
    """大隊、科室頁面最下方：一句話說明案件現在輪到誰、要辦什麼（比照分隊頁面的提示）。"""
    role, name, what = cr.next_step(case)
    if role is None:
        st.success(f"✅ {what}。")
    elif reg.is_mine(acct, case):
        st.warning(f"🔔 輪到您處理：{what}。請展開上方對應的階段填寫。")
    else:
        me = cr.ROLE_LABELS.get(acct.role, "")
        st.info(f"這件案子目前不需要{me}處理，輪到「{name}」：{what}。")


SETTLE_PACKAGE_STATUSES = (cr.EXECUTING, cr.SETTLE_WAITING, "核銷複審中", "已結案", cr.APPROVED)


def _settle_package(reg, acct, case):
    """核銷資料產生：核銷陳報單、計畫書、概算表（與申請時相同）、收支清單（縣府）、實際總收入支出明細表（公所）。"""
    import hashlib
    import settlement as sm
    from datetime import date as _date
    with st.expander("📦 核銷資料產生（核銷陳報單、計畫書、概算表、收支清單、明細表、統一收據、分攤表、代墊款申請表）",
                     expanded=case.status in (cr.EXECUTING, "核銷退回分隊修正")):
        try:
            detail = reg.submission_detail(case.case_no) or {}
        except Exception:
            detail = {}
        ctx = sm.ctx_from_snapshot(detail.get("snapshot"))
        if ctx is not None:
            ctx.case_no = case.case_no
            base = sm.settlement_from_ctx(ctx, case)
        else:
            base = sm.settlement_from_case(case, detail)
            st.warning("這件案子登錄時還沒有保存完整計畫內容（較早登錄的案件），無法重新產出計畫書與概算表，"
                       "請用申請時的檔案。核銷陳報單、收支清單、實際總收入支出明細表仍可產出，請核對下方預設的機關與金額。")
        key = f"settle_{case.case_no}"
        c1, c2, c3 = st.columns(3)
        report_date = c1.date_input("陳報日期", value=_date.today(), key=f"{key}_date")
        doc_no = c2.text_input("陳報單字號", value=pg_doc_no(), key=f"{key}_no")
        phone = c3.text_input("聯絡電話（明細表用）", value=base.contact_phone, key=f"{key}_phone")
        st.markdown(":red[**⚠️ 計畫名稱以補捐單位核准函為準**]：核准函上的名稱可能和申請時不同，"
                    "除了「原申請計畫書與概算表」照申請時的名稱外，其餘核銷附件（陳報單、收支清單、明細表、收據、代墊款申請表）都用下面這個名稱。")
        st.markdown(":red[**🚫 原計畫書與經費概算表不得修改**]：核銷時照申請時奉核的版本原樣檢附，計畫名稱、內容、金額都不能改；"
                    "實際支出與原概算不同的地方，寫在收支清單或明細表。")
        approved_name = st.text_input("核准函上的計畫名稱（「」內的文字）", value=base.plan_name, key=f"{key}_approved_name").strip() \
            or base.plan_name
        if approved_name != base.plan_name:
            st.caption(f"申請時的名稱：{base.plan_name}")
        mark = st.checkbox("核銷附件裡的計畫名稱用紅字標示（提醒逐份核對；正式送印前可在 Word／Excel 改回黑色）",
                           value=True, key=f"{key}_mark_name")
        a1, a2 = st.columns(2)
        apply_date = a1.date_input("申請時陳報單日期（自動帶入案件登錄日，可修改）", value=_submitted_on(case),
                                   key=f"{key}_apply_date")
        known_no = next((x.strip() for x in cr._clean(case["apply_doc_no"]).splitlines() if x.strip()), "")
        apply_doc_no = a2.text_input("申請時陳報單字號", value=known_no or pg_doc_no(), key=f"{key}_apply_no",
                                     help="系統自動帶入業務科複審時登記的「陳報單收文字號」，可修改；"
                                          "例：消成字第1150000001號（漏了「第」「號」會自動補上）")

        st.markdown("**① 核定公文**（依各補助機關核准函填寫；陳報單第二點、收據、收支清單、明細表會用到）")
        ap = pd.DataFrame([{"補助機關": a["agency"], "核定日期": a["date"], "核定文號": a["doc_no"],
                            "核定金額": a["amount"], "案號": a["ref"]} for a in base.approvals])
        ap = st.data_editor(ap, key=f"{key}_ap", num_rows="dynamic", use_container_width=True, hide_index=True,
                            column_config={
                                "補助機關": st.column_config.TextColumn(help="全銜，例：臺東縣政府、臺東市公所"),
                                "核定日期": st.column_config.TextColumn(help="例：115年07月15日（填115/7/15、115.7.15也可以，陳報單會自動改寫）"),
                                "核定文號": st.column_config.TextColumn(help="例：府民捐字第1150156691號（漏了「第」「號」會自動補上）"),
                                "核定金額": st.column_config.NumberColumn(min_value=0, step=100, format="%d"),
                                "案號": st.column_config.TextColumn(help="縣府補助編號等，沒有可留空")})
        approvals = [{"agency": str(r["補助機關"] or "").strip(), "date": str(r["核定日期"] or "").strip(),
                      "doc_no": str(r["核定文號"] or "").strip(), "amount": sm._num(r["核定金額"]),
                      "ref": str(r["案號"] or "").strip()}
                     for r in ap.to_dict("records") if str(r.get("補助機關") or "").strip()]
        approvals = sm.order_approvals(approvals)      # 縣政府、縣議會、各鄉鎮市公所的順序

        st.markdown("**② 實際支出**（項目與預算金額照申請時的概算表；項目名稱可改成實際購買品名，填實際金額）")
        it = pd.DataFrame([{"項目名稱": i["name"], "預算金額": i["budget"], "實際金額": i["actual"]} for i in base.items])
        it = st.data_editor(it, key=f"{key}_items", use_container_width=True, hide_index=True,
                            column_config={"預算金額": st.column_config.NumberColumn(disabled=True, format="%d"),
                                           "實際金額": st.column_config.NumberColumn(min_value=0, step=1, format="%d")})
        items = [{"name": str(r["項目名稱"] or ""), "budget": sm._num(r["預算金額"]), "actual": sm._num(r["實際金額"]),
                  "alloc": {}} for r in it.to_dict("records")]
        s = sm.Settlement(plan_name=approved_name, plan_type=base.plan_type, org_title=base.org_title,
                          signoff=base.signoff, lead=base.lead, funders=base.funders, approvals=approvals,
                          items=items, report_date=report_date, doc_no=doc_no, contact_phone=phone,
                          remarks=dict(base.remarks), apply_date=apply_date, apply_doc_no=apply_doc_no, mark_name=mark)
        st.session_state[f"settle_attach_{case.case_no}"] = sm.attachment_list(s)     # 送核銷時的附件檢查用
        sm.allocate(s.items, [(a["agency"], a["amount"]) for a in approvals])

        st.markdown("**③ 各機關分攤**（收支清單要列明每個項目由哪個機關支付；預設依機關順序填滿，可改）")
        st.caption("欄位順序：臺東縣政府、臺東縣議會、各鄉鎮市公所，最右邊是自籌。"
                   "有其他機關補助時，在上面「① 核定公文」新增一列填該機關，這裡就會多一欄。")
        cols = s.agencies + [sm.SELF_FUND]
        al = pd.DataFrame([{"項目名稱": i["name"], "實際金額": i["actual"], **{c: i["alloc"].get(c, 0) for c in cols}}
                           for i in s.items])
        sig = "|".join(f"{a['agency']}:{a['amount']}" for a in approvals) + "|" + "|".join(f"{i['name']}:{i['actual']}" for i in items)
        al = st.data_editor(al, key=f"{key}_alloc_{hashlib.md5(sig.encode()).hexdigest()[:10]}", use_container_width=True, hide_index=True,
                            column_config={"項目名稱": st.column_config.TextColumn(disabled=True),
                                           "實際金額": st.column_config.NumberColumn(disabled=True, format="%d"),
                                           **{c: st.column_config.NumberColumn(min_value=0, step=1, format="%d") for c in cols}})
        for i, r in zip(s.items, al.to_dict("records")):
            i["alloc"] = {c: sm._num(r.get(c)) for c in cols if sm._num(r.get(c))}

        st.markdown("**④ 代墊款申請表**（非本局正職員工代墊經費時才需要，例：義消分隊聯名帳戶代墊飯店住宿費）")
        if st.checkbox("本案有代墊款", key=f"{key}_has_adv"):
            import re as _re
            m = _re.match(r"^(.*?分隊)", s.plan_name or "")
            s.unit_name = st.text_input("單位（代墊款申請表）", value=(m.group(1) if m else case["unit"]).replace("義消分隊", "救災義消分隊"),
                                        key=f"{key}_adv_unit")
            payee0 = f"臺東縣義勇消防總隊{case['battalion']}{case['unit']}"
            adv = pd.DataFrame([{"補助機關": a, "代墊原因": "", "代墊金額": 0, "代墊方式": "現金", "受款人姓名": payee0}
                                for a in s.agencies])
            adv = st.data_editor(adv, key=f"{key}_adv_{hashlib.md5('|'.join(s.agencies).encode()).hexdigest()[:10]}",
                                 use_container_width=True, hide_index=True,
                                 column_config={"補助機關": st.column_config.TextColumn(disabled=True),
                                                "代墊金額": st.column_config.NumberColumn(min_value=0, step=1, format="%d"),
                                                "代墊方式": st.column_config.SelectboxColumn(options=["現金", "信用卡"]),
                                                "受款人姓名": st.column_config.TextColumn(help="例：臺東縣義勇消防總隊臺東大隊○○分隊○○○")})
            s.advances = [{"agency": r["補助機關"], "reason": str(r.get("代墊原因") or "").strip(),
                           "amount": sm._num(r.get("代墊金額")), "method": r.get("代墊方式") or "現金",
                           "payee": str(r.get("受款人姓名") or "").strip()} for r in adv.to_dict("records")]
            st.caption("每個有代墊的補助機關各產出一張（代墊金額填 0 的機關不產出）；受款人姓名請補上代墊人姓名。")
        st.session_state[f"settle_attach_{case.case_no}"] = sm.attachment_list(s)

        probs = sm.check(s)
        for w in sm.warnings(s):
            st.caption("⚠️ " + w)
        if probs:
            for p_ in probs:
                st.error(p_)
            st.info("修正上面的金額後才能下載。")
            return
        with st.container(border=True):
            st.markdown(sm.markdown(s))
        safe = s.plan_name
        b1, b2, b3 = st.columns(3)
        b1.download_button("📝 1. 核銷陳報單（Word）", data=sm.build_submission_docx(s, case.case_no),
                           file_name=f"{safe}核銷陳報單.docx", use_container_width=True,
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        if ctx is not None:
            b2.download_button("📄 2. 原計畫書（Word，與申請時相同，不得修改）", data=_pg().build_docx(ctx), file_name=f"{safe}計畫書.docx",
                               use_container_width=True,
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            b3.download_button("📊 4. 原經費概算表（Excel，與申請時相同，不得修改）", data=_pg().build_xlsx(ctx),
                               file_name=f"{safe}經費概算表.xlsx", use_container_width=True,
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        b4, b5 = st.columns(2)
        if sm.has_township(s):
            b4.download_button("🧾 5. 實際總收入支出明細表（公所，Word；依各公所格式為準，本表僅供參考）", data=sm.build_township_statement_docx(s),
                               file_name=f"{safe}實際總收入支出明細表.docx", use_container_width=True,
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        if sm.has_county(s):
            b5.download_button("📒 6. 收支清單（縣府，Excel）", data=sm.build_county_ledger_xlsx(s),
                               file_name=f"{safe}收支清單.xlsx", use_container_width=True,
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        b6, b7 = st.columns(2)
        receipts = sm.build_receipts_xlsx(s)
        n_rcpt = len(sm.receipt_rows(s))
        if receipts:
            b6.download_button(f"🧾 自行收納款項統一收據（{n_rcpt} 張，Excel）", data=receipts,
                               file_name=f"{safe}自行收納款項統一收據.xlsx", use_container_width=True, mime=xlsx_mime)
        advance = sm.build_advance_docx(s)
        if advance:
            st.download_button(f"🧾 代墊款申請表（Word，{len(sm.advance_rows(s))} 份）", data=advance,
                               file_name=f"{safe}代墊款申請表.docx", use_container_width=True,
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        share = sm.build_share_xlsx(s)
        if share:
            b7.download_button(f"⚖️ 支出機關分攤表（Excel，{sm.share_print_text(s)}）", data=share,
                               file_name=f"{safe}支出機關分攤表.xlsx", use_container_width=True, mime=xlsx_mime)
        st.caption("統一收據：每個補助機關一張（一張四聯，印在兩頁 A4），收入科目及代號固定為本局帳戶；"
                   "字號由行政科出納填寫。"
                   + ("支出機關分攤表：同一筆支出由多個機關分攤時才需要，每筆印「補助機關數＋1」張，多的一張給消防局。"
                      if share else "本案沒有同一筆支出由多個機關分攤，不需要支出機關分攤表。"))
        st.caption("3. 核准公文、7. 成果照片由申請單位自行檢附；憑證黏貼單、收據及存摺影本也請一併附上。"
                   "各公所的實際總收入支出明細表格式大同小異，若公所另有指定格式，請把數字照抄到公所格式。")


def _pg():
    import plan_generator
    return plan_generator


def _submitted_on(case):
    """案件登錄日期（申請陳報單日期的預設值）；讀不到就用今天。"""
    import re as _re
    from datetime import date as _date
    m = _re.match(r"\s*(\d{4})[/-](\d{1,2})[/-](\d{1,2})", cr._clean(case["timestamp"]))
    try:
        return _date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else _date.today()
    except ValueError:
        return _date.today()


def pg_doc_no():
    return _pg().SUBMISSION_DOC_NO


def _return_to_battalion_form(reg, acct, case):
    """③ 收件後、函文前，複審單位發現問題可退回大隊初審。"""
    if cr.battalion_led(case) or not cr._truthy(case["received"]) or cr._clean(case["approve_status"]):
        return
    with st.expander("↩️ 退回大隊初審（收件後審核發現問題時使用）"):
        st.caption("案件會回到大隊，大隊看得到原因，再決定通過交回，或退回分隊修正補件。選了「本局已函文」之後就不能退回。")
        with st.form(f"return_bn_{case.case_no}"):
            reason = st.text_area("退回原因（必填，寫具體，例：建議表缺議員簽章、經費來源與計畫不符）")
            go = st.form_submit_button("↩️ 退回大隊初審")
        if go:
            try:
                reg.return_to_battalion(acct, case.case_no, reason)
            except cr.RegistryError as exc:
                st.error(str(exc))
                return
            invalidate_cases(reg)
            st.session_state["case_flash"] = "已退回大隊初審。"
            st.rerun()


SETTLE_ATTACH_FALLBACK = ("補捐單位核准公文乙份。", "本案計畫及經費概算表乙份。", "收支清單或實際經費收支明細表乙份。",
                          "自行收納款項統一收據（每個補助機關各乙份）。", "憑證黏貼單、收據及存摺影本乙份。", "成果照片。")


def _settle_submit_form(reg, acct, case):
    """核准函回寄後，案件交回分隊執行；辦完、核銷資料送大隊後按鈕通知大隊核銷初審。"""
    if case.status == cr.EXECUTING:
        st.success(f"補捐單位已核准（核准案號：{case['approve_no'] or '—'}；核准金額：{case['approve_amount'] or '—'}），"
                   "核准函已回寄分隊。請依計畫辦理活動或購置設備。")
    else:
        st.warning("核銷被大隊退回，請依退回原因修正核銷資料後再送一次。")
    st.markdown("##### ⑤ 執行計畫與送核銷")
    st.caption("活動辦理完竣（或設備購置完成）、核銷資料備齊送大隊後，按下方按鈕通知大隊做核銷初審。")
    attach = st.session_state.get(f"settle_attach_{case.case_no}") or SETTLE_ATTACH_FALLBACK
    with st.form(f"settle_submit_{case.case_no}"):
        st.markdown("**📎 附件檢查**（逐項確認紙本附件已備齊；勾選結果大隊核銷初審、業務科核銷複審都看得到）")
        ticks = [(name, st.checkbox(name, key=f"settle_att_{case.case_no}_{i}")) for i, name in enumerate(attach)]
        note = st.text_input("說明（選填，例：活動已於 2 月 5 日辦理完竣，核銷資料已送大隊）")
        sure = st.checkbox("活動已辦理完竣（設備已購置），核銷資料已備齊送大隊")
        go = st.form_submit_button("📤 送大隊核銷初審", type="primary")
    if go:
        missing = [name for name, ok in ticks if not ok]
        if missing:
            st.error("還有附件沒勾選：" + "、".join(m.rstrip("。") for m in missing) + "。請備齊後再送。")
            return
        if not sure:
            st.error("請先勾選確認核銷資料已備齊。")
            return
        try:
            reg.submit_settlement(acct, case.case_no, note)
        except cr.RegistryError as exc:
            st.error(str(exc))
            return
        reg.save_settle_checks(case.case_no, ticks)
        invalidate_cases(reg)
        st.session_state["case_flash"] = "已送大隊核銷初審。"
        st.rerun()


def _resubmit_form(reg, acct, case):
    st.warning(f"這件案子被退回：{case.status}。修正後送出會重新交給大隊初審。")
    with st.form(f"resubmit_{case.case_no}"):
        plan_name = st.text_input("計畫名稱", value=case["plan_name"])
        officer = st.text_input("承辦人", value=case["officer"])
        m1, m2 = st.columns(2)
        total = m1.number_input("計畫總經費概算", min_value=0, step=100, value=cr.to_int(case["total"]))
        applied = m2.number_input("爭取經費", min_value=0, step=100, value=cr.to_int(case["applied"]))
        d1, d2 = st.columns(2)
        ds = d1.text_input("活動日期（始）", value=case["date_start"])
        de = d2.text_input("活動日期（末）", value=case["date_end"])
        source_kind = st.text_input("補助款來源", value=case["source_kind"])
        source_detail = st.text_input("補助款來源細項", value=case["source_detail"])
        go = st.form_submit_button("修正並重新送審", type="primary")
    if go:
        try:
            reg.resubmit(acct, case.case_no, {
                "plan_name": plan_name, "officer": officer, "total": total, "applied": applied, "date_start": ds,
                "date_end": de, "source_kind": source_kind, "source_detail": source_detail})
        except cr.RegistryError as exc:
            st.error(str(exc))
            return
        invalidate_cases(reg)
        st.session_state["case_flash"] = "已重新送審。"
        st.rerun()


def _page_log(reg, acct):
    rows = reg.visible_log(acct)
    if not rows:
        st.info("還沒有異動紀錄。")
        return
    st.dataframe(pd.DataFrame(rows[::-1]), use_container_width=True, hide_index=True)


# ---------------------------------------------------------------- 入口
def login_gate():
    """給其他頁面（計畫書產生器）用：回傳 (是否啟用登入, 已登入的帳號)。
    沒有設定案件登錄時不要求登入；已啟用但未登入時，顯示登入框並回傳 (True, None)。"""
    cfg = get_config()
    if cfg is None:
        return False, None
    try:
        reg = get_registry(cfg)
        book = get_accounts(reg)
    except cr.StoreError as exc:
        st.error(str(exc))
        return True, None
    except Exception as exc:
        st.error("無法連線到案件資料：" + cr.sheet_error_text(exc))
        return True, None
    acct = st.session_state.get("case_user")
    if acct is None:
        st.info("使用計畫書產生器要先登入，系統才能帶入您的單位，之後也能直接登錄案件。")
        try:
            _login_box(book)
        except Exception as exc:
            st.error(_sheet_busy_text(exc))
        return True, None
    if acct.must_change:
        st.warning("這個帳號還在使用初始密碼，或密碼剛被重設。請先設定新密碼。設定完成前不能使用計畫書產生器與案件登錄。")
        _page_password(book, acct)
        if st.button("登出", key="logout_gate"):
            st.session_state.pop("case_user", None)
            st.rerun()
        return True, None
    return True, acct


def submit_draft(acct, draft):
    """計畫書產生器定稿登錄用。回傳 (案件編號, 錯誤訊息)；成功時錯誤訊息是空字串。"""
    reg = get_registry(get_config())
    draft = dict(draft)
    detail = draft.pop("_detail", None)
    try:
        case_no = reg.submit(acct, draft, source="計畫產生器", detail=detail)
        invalidate_cases(reg)
        return case_no, ""
    except cr.RegistryError as exc:
        reg.log_event(acct, "登錄未成功", str(exc), "計畫產生器")
        return "", str(exc)
    except Exception as exc:
        reg.log_event(acct, "登錄失敗", type(exc).__name__, "計畫產生器")
        return "", f"寫入失敗，案件沒有登錄（{type(exc).__name__}）。請稍後再試或通知管理者。"


def _page_password(book, acct):
    if acct.must_change:
        st.warning("請先設定新密碼。設定完成前，不能登錄案件、處理案件，也不能使用計畫書產生器。")
    with st.form("case_pw"):
        old = st.text_input("目前的密碼", type="password")
        new = st.text_input("新密碼（不可與初始密碼相同）", type="password")
        new2 = st.text_input("再輸入一次新密碼", type="password")
        go = st.form_submit_button("更改密碼")
    if go:
        if new != new2:
            st.error("兩次輸入的新密碼不一致")
            return
        try:
            book.change_password(acct.login, old, new)
        except cr.RegistryError as exc:
            st.error(str(exc))
            return
        fresh = book.authenticate(acct.login, new)
        st.session_state["case_user"] = fresh or acct
        st.session_state["case_flash"] = "密碼已更新。"
        st.rerun()


TEAM_VIEW_URL = "https://civilianforcedashboard.streamlit.app/?view=team"


def sheet_url(cfg):
    """案件登錄試算表的網址（由 Secrets 的 spreadsheet_id 組成，程式裡不寫死）。"""
    sid = str((cfg or {}).get("spreadsheet_id") or "").strip()
    return f"https://docs.google.com/spreadsheets/d/{sid}/edit" if sid else ""


def _admin_links():
    """管理者常用連結：補捐小組專用網址、案件登錄試算表。"""
    st.markdown("#### 🔗 管理者連結")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**補捐小組專用網址**（只輸入補捐小組密碼）")
        st.code(TEAM_VIEW_URL, language=None)
        st.link_button("開啟補捐小組頁面", TEAM_VIEW_URL)
        st.caption("交給補捐小組前，請先在下方重設或請小組更改「補捐小組」密碼，不要用預設密碼。")
    with c2:
        url = sheet_url(get_config())
        st.markdown("**案件登錄雲端試算表**（Google 試算表）")
        if url:
            st.code(url, language=None)
            st.link_button("開啟雲端試算表", url)
            st.caption("需用有權限的 Google 帳號開啟；這個連結只在管理者頁面顯示。")
        else:
            st.info("目前案件登錄沒有連到 Google 試算表（Secrets 未設定 spreadsheet_id）。")
    st.divider()


def _page_accounts(book, acct):
    _admin_links()
    st.markdown("#### 🔑 帳號密碼")
    st.caption("忘記密碼時，把該帳號重設回必須立即更換的狀態。系統只存雜湊，看不到原本的密碼。"
               "請個別告知對方暫時密碼，不要寫在登入頁或群組公告。對方換完密碼之前不能使用系統。")
    accounts = book.list_accounts()
    pick = st.selectbox("要處理的帳號", accounts, format_func=lambda a: f"{a.battalion} {a.login}".strip())
    if st.button("重設密碼並要求更改"):
        try:
            book.reset_password(acct, pick.login)
        except cr.RegistryError as exc:
            st.error(str(exc))
            return
        st.success(f"已重設「{pick.login}」。暫時密碼是 {ca.DEFAULT_PASSWORD}。"
                   "請個別告知，不要公開張貼。對方登入後必須先換密碼，換完之前不能使用系統。")
    st.dataframe(pd.DataFrame([{
        "帳號": a.login, "角色": cr.ROLE_LABELS[a.role], "所屬大隊": a.battalion,
        "仍須更改密碼": "是" if a.must_change else "",
    } for a in accounts]), use_container_width=True, hide_index=True)


def _page_delete(reg, acct):
    """管理者刪除案件（例如測試案件）。整列先備份到「已刪除案件」工作表，再從案件表清空。"""
    if not acct.is_admin:
        st.warning("只有管理者可以刪除案件。")
        return
    st.markdown("#### 🗑️ 刪除案件")
    st.caption("用來清掉測試案件或誤登錄的案件。刪除後案件從案件總表消失，各單位都看不到；"
               "整列原始資料會先備份到試算表的「已刪除案件」工作表（需要時可人工還原），刪除動作也會記入異動紀錄。"
               "刪掉的案號不會再分配給新案件。")
    cases = sorted(reg.cases(), key=lambda c: c.case_no)
    if not cases:
        st.info("目前沒有案件。")
        return
    kw = st.text_input("搜尋（案號、單位或計畫名稱，留空列出全部）", placeholder="例：115-成、泰源、山域").strip()
    shown = [c for c in cases if not kw or kw in f"{c.case_no}{c['battalion']}{c['unit']}{c['plan_name']}"]
    if not shown:
        st.info(f"沒有符合「{kw}」的案件。")
        return
    label = {c.case_no: f"{c.case_no}｜{c['unit']}｜{c['plan_name']}｜{c.status}" for c in shown}
    pick_all = st.checkbox(f"全選目前列出的 {len(shown)} 件（例：搜尋「115-」後全選＝清空 115 年度案件）")
    if pick_all:
        picks = list(label)
    else:
        picks = st.multiselect(f"要刪除的案件（目前列出 {len(shown)} 件，可多選）", list(label), format_func=label.get)
    reason = st.text_input("刪除原因（必填）", placeholder="例：說明會示範用測試案件")
    if picks:
        st.dataframe(pd.DataFrame([{"案件編號": n, "說明": label[n].split("｜", 1)[1]} for n in picks]),
                     use_container_width=True, hide_index=True)
    sure = st.checkbox(f"我確認要刪除上面 {len(picks)} 件案件" if picks else "我確認要刪除選取的案件")
    if st.button("🗑️ 刪除", type="primary", disabled=not (picks and reason.strip() and sure)):
        try:
            done = reg.delete_cases(acct, picks, reason)
        except cr.RegistryError as exc:
            st.error(str(exc))
            return
        except Exception as exc:
            st.error("刪除失敗：" + cr.sheet_error_text(exc))
            return
        invalidate_cases(reg)
        st.success(f"已刪除 {len(done)} 件：{'、'.join(done)}。原始資料已備份到「已刪除案件」工作表。")
        if getattr(reg, "log_failed", False):
            st.warning("異動紀錄寫入失敗，請到試算表確認。")
    try:
        rec = reg.deleted_records()
    except Exception:
        rec = []
    if rec:
        with st.expander(f"已刪除的案件（{len(rec)} 件）"):
            st.dataframe(pd.DataFrame([{k: r.get(k, "") for k in ("刪除時間", "刪除者", "刪除原因", "案件編號", "計畫名稱")}
                                       for r in reversed(rec)]), use_container_width=True, hide_index=True)


# ---------------------------------------------------------------- 建議修正
SUGGEST_CACHE_TTL = 30
AI_POLISH_LIMIT = 10      # 每個連線最多請 AI 整理幾次
AI_DIGEST_LIMIT = 5       # 每個連線最多請 AI 彙整幾次


def _suggest_config():
    """Streamlit Secrets：[suggestions] anthropic_api_key = "..."，model 可不填。沒有金鑰時 AI 功能關閉，仍可送出原話。"""
    try:
        cfg = st.secrets.get("suggestions")
    except Exception:
        return {}
    return dict(cfg) if cfg else {}


def _ai_complete():
    cfg = _suggest_config()
    key = str(cfg.get("anthropic_api_key") or "").strip()
    if not key:
        return None
    return sg.make_completer(key, str(cfg.get("model") or "claude-sonnet-5-5"))


def _suggest_cache_key(reg):
    return f"suggest_cache_{id(reg.store)}"


def _cached_suggestions(reg):
    book = sg.SuggestionBook(reg.store)
    return cr.cached_value(st.session_state, _suggest_cache_key(reg), time.time(), SUGGEST_CACHE_TTL, book.all)


def _clear_suggest_form():
    for k in ("sg_raw", "sg_polished", "sg_t", "sg_p", "sg_r", "sg_i", "sg_u"):
        st.session_state.pop(k, None)


def _page_suggest(reg, acct):
    st.markdown("#### 💡 建議修正")
    st.caption("用的時候想到可以改進的地方（操作不順、規定檢查太嚴或漏掉、欄位不好填、說明看不懂…），都可以在這裡提出。"
               "可以請 AI 幫你整理成清楚的建議，你看過、修改後才會送出；你寫的原話一定會一併保留。管理者會彙整後決定怎麼處理。")
    book = sg.SuggestionBook(reg.store)
    complete = _ai_complete()

    screen = st.selectbox("哪個畫面或功能？", sg.SCREENS, key="sg_screen")
    raw = st.text_area("你的建議（用口語寫就可以）", key="sg_raw", height=130, max_chars=sg.MAX_RAW,
                       placeholder="例：概算表的便當單價每次都要重打，希望可以記住上次填的")
    c1, c2, _ = st.columns([1.4, 1.4, 3])
    if c1.button("🤖 請 AI 幫我整理", disabled=complete is None or len(raw.strip()) < 5, key="sg_ai_btn"):
        used = st.session_state.get("sg_ai_used", 0)
        if used >= AI_POLISH_LIMIT:
            st.warning("這次連線請 AI 整理的次數已達上限，請直接送出原話。")
        else:
            st.session_state["sg_ai_used"] = used + 1
            try:
                with st.spinner("AI 整理中…"):
                    res = sg.polish(raw, screen, complete)
            except sg.SuggestionError as exc:
                st.error(str(exc))
                res = None
            if res is None:
                st.warning("AI 這次沒有整理成功，請直接送出原話。")
            else:
                st.session_state["sg_polished"] = res
                st.session_state.update({"sg_t": res["title"], "sg_p": res["problem"], "sg_r": res["proposal"],
                                         "sg_i": res["impact"], "sg_u": res["urgency"]})
    if complete is None:
        st.caption("AI 整理功能目前未啟用，可以直接送出原話，管理者看得到。")

    polished = None
    if st.session_state.get("sg_polished"):
        st.markdown("**AI 整理結果（可直接修改；以下內容和你的原話一起送出）**")
        t = st.text_input("標題", key="sg_t")
        p = st.text_area("問題描述", key="sg_p", height=90)
        r = st.text_area("建議修正方式", key="sg_r", height=90)
        i = st.text_input("影響範圍", key="sg_i")
        u = st.selectbox("急迫程度", sg.URGENCY, key="sg_u")
        polished = {"title": t, "problem": p, "proposal": r, "impact": i, "urgency": u}
    label = "✅ 送出整理後的建議" if polished else "送出原話"
    if c2.button(label, type="primary", disabled=len(raw.strip()) < 5, key="sg_send"):
        try:
            no = book.add(acct, screen, raw, polished)
        except sg.SuggestionError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"送出失敗（{type(exc).__name__}），請稍後再試或通知管理者。")
        else:
            st.session_state.pop(_suggest_cache_key(reg), None)
            _clear_suggest_form()
            st.session_state["case_flash"] = f"已送出建議 {no}，謝謝你。管理者處理後會在下面顯示進度。"
            st.rerun()

    st.markdown("##### 我提出的建議")
    try:
        mine = [r for r in _cached_suggestions(reg) if r["帳號"] == acct.login]
    except Exception as exc:
        st.warning(f"暫時讀不到建議清單（{type(exc).__name__}）")
        mine = []
    if mine:
        st.dataframe(pd.DataFrame([{
            "編號": r["編號"], "畫面": r["畫面"], "標題": r["整理後標題"] or r["原始建議"][:24],
            "狀態": r["狀態"], "管理者回覆": r["管理者回覆"]} for r in mine[::-1]]),
            use_container_width=True, hide_index=True)
    else:
        st.caption("你還沒有提出過建議。")

    if acct.is_admin:
        _suggest_admin(reg, acct, book, complete)


def _suggest_admin(reg, acct, book, complete):
    st.divider()
    st.markdown("#### 🔧 管理者：建議彙整與處理")
    try:
        rows = _cached_suggestions(reg)
    except Exception as exc:
        st.warning(f"暫時讀不到建議清單（{type(exc).__name__}）")
        return
    if not rows:
        st.info("目前還沒有人提出建議。")
        return
    counts = {s: sum(1 for r in rows if r["狀態"] == s) for s in sg.STATUSES}
    st.caption("　".join(f"{s} {n}" for s, n in counts.items()))
    pick = st.multiselect("篩選狀態", sg.STATUSES, default=list(sg.OPEN_STATUSES), key="sg_filter")
    show = [r for r in rows if r["狀態"] in pick]
    st.dataframe(pd.DataFrame([{
        "編號": r["編號"], "時間": r["提出時間"], "單位": r["單位"], "畫面": r["畫面"],
        "標題": r["整理後標題"] or r["原始建議"][:24], "急迫": r["急迫程度"], "狀態": r["狀態"],
    } for r in show[::-1]]), use_container_width=True, hide_index=True)

    st.markdown("**🤖 AI 彙整**（只整理成參考，採納與否由你決定）")
    open_rows = [r for r in rows if r["狀態"] in sg.OPEN_STATUSES]
    if complete is None:
        st.caption("AI 功能未啟用（Secrets 沒有設定金鑰）。可以先篩選、手動處理。")
    elif st.button(f"彙整目前待處理與討論中的 {len(open_rows)} 筆建議", disabled=not open_rows, key="sg_digest_btn"):
        used = st.session_state.get("sg_digest_used", 0)
        if used >= AI_DIGEST_LIMIT:
            st.warning("這次連線的彙整次數已達上限。")
        else:
            st.session_state["sg_digest_used"] = used + 1
            try:
                with st.spinner("AI 彙整中…"):
                    st.session_state["sg_digest"] = sg.digest(open_rows, complete)
            except sg.SuggestionError as exc:
                st.error(str(exc))
    if st.session_state.get("sg_digest"):
        st.markdown(st.session_state["sg_digest"])
        st.download_button("下載彙整（文字檔）", st.session_state["sg_digest"], file_name="建議修正彙整.txt",
                           key="sg_digest_dl")

    st.markdown("**處理單筆建議**")
    ids = [r["編號"] for r in rows[::-1]]
    sel = st.selectbox("選擇編號", ids, key="sg_sel")
    cur = next(r for r in rows if r["編號"] == sel)
    st.markdown(f"**{cur['整理後標題'] or '（未經 AI 整理）'}**｜{cur['單位']}｜{cur['畫面']}｜急迫：{cur['急迫程度'] or '未評'}")
    st.text(f"原話：{cur['原始建議']}")
    if cur["問題描述"]:
        st.text(f"問題描述：{cur['問題描述']}\n建議修正：{cur['建議修正方式']}\n影響範圍：{cur['影響範圍']}")
    with st.form("sg_update"):
        status = st.selectbox("狀態", sg.STATUSES,
                              index=sg.STATUSES.index(cur["狀態"]) if cur["狀態"] in sg.STATUSES else 0)
        reply = st.text_area("回覆（提出的人看得到；不採納時必填）", value=cur["管理者回覆"])
        go = st.form_submit_button("儲存")
    if go:
        try:
            book.update(acct, sel, status, reply)
        except sg.SuggestionError as exc:
            st.error(str(exc))
        else:
            st.session_state.pop(_suggest_cache_key(reg), None)
            st.session_state["case_flash"] = f"已更新 {sel}。"
            st.rerun()


def render_case_registry_page(pg=None):
    cfg = get_config()
    if not is_team_user():
        st.markdown("### 📮 案件登錄與管制")
    if cfg is None:
        st.info("案件登錄系統尚未啟用。")
        return
    try:
        reg = get_registry(cfg)
        book = get_accounts(reg)
        problems = reg.check_layout()
    except cr.StoreError as exc:
        st.error(str(exc))
        return
    except Exception as exc:
        st.error("無法連線到案件資料：" + cr.sheet_error_text(exc))
        return

    acct = st.session_state.get("case_user")
    if acct is None:
        _login_box(book)
        return

    top, right = st.columns([5, 1])
    if acct.role == cr.ROLE_TEAM:
        top.caption(f"登入：{acct.label}")
    else:
        top.caption(f"登入：{acct.label}（{cr.ROLE_LABELS[acct.role]}"
                    f"{'｜' + acct.battalion if acct.battalion else ''}{'｜' + acct.unit if acct.unit else ''}）")
    if right.button("登出"):
        for k in ("case_user", "case_handoff", "case_nav"):
            st.session_state.pop(k, None)
        st.rerun()
    _flash()
    if acct.must_change:
        st.warning("這個帳號還在使用初始密碼，或密碼剛被重設。請先設定新密碼。設定完成前不能使用其他功能。")
        _page_password(book, acct)
        return
    if problems:
        st.error("試算表欄位與系統預期不一致，為避免寫錯欄，已停止寫入：\n\n- " + "\n- ".join(problems[:8]))
        return
    if getattr(reg, "log_failed", False):
        st.warning("異動紀錄寫入失敗，請通知管理者。")

    if acct.role == cr.ROLE_TEAM:
        _team_view(reg, book, acct)
        return

    pages = ["📋 案件總表", "📊 統計"]
    if acct.role in (cr.ROLE_UNIT, cr.ROLE_BATTALION):
        pages.append("➕ 登錄新案件")
    pages.append("✍️ 處理案件")
    pages.append("🧾 異動紀錄")
    pages.append("💡 建議修正")
    if acct.is_admin:
        pages.append("🔧 帳號管理")
        pages.append("🗑️ 刪除案件")
    pages.append("🔑 更改密碼")
    if st.session_state.get("case_nav") not in pages:
        st.session_state["case_nav"] = pages[0]
    nav = st.radio("案件系統", pages, horizontal=True, label_visibility="collapsed", key="case_nav")
    if nav == "📋 案件總表":
        _page_list(reg, acct)
    elif nav == "➕ 登錄新案件":
        _page_new(reg, acct, pg)
    elif nav == "✍️ 處理案件":
        _page_handle(reg, acct)
    elif nav == "📊 統計":
        _page_stats(reg, acct)
    elif nav == "🧾 異動紀錄":
        _page_log(reg, acct)
    elif nav == "💡 建議修正":
        _page_suggest(reg, acct)
    elif nav == "🔧 帳號管理":
        _page_accounts(book, acct)
    elif nav == "🗑️ 刪除案件":
        _page_delete(reg, acct)
    else:
        _page_password(book, acct)
