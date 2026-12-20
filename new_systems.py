"""三個新上線系統的連結與操作手冊重點（來源：「民力科業務重點說明」文件）。

資料寫在程式裡而不是資料庫：承辦人在維護模式改業務卡片、或雲端備份還原後，這三個入口都不會被蓋掉。
要換網址或補充說明，直接改下面的 NEW_SYSTEMS 即可。
"""
import html

NEW_SYSTEMS = [
    {
        "key": "roster_cert",
        "icon": "🧑‍🚒",
        "name": "義消專長資料庫及新進人員服務證",
        "short": "義消專長資料庫＋服務證",
        "url": "https://claude.ai/artifact/Mw8XkNJLZpgMZtEM6mXa63",
        "link_label": "系統操作教學",
        "entry_url": "https://reurl.cc/gN66v7",
        "entry_label": "義消專長資料庫入口",
        "color": "#ea580c",
        "tint": "#fff7ed",
        "tab": "🚒 義消業務",
        "summary": "新進義消人員（含顧問）服務證製作辦理流程與注意事項",
        "steps": [
            "**核對名冊與發證日期**：各大隊確認近 2 年新進義消人員（含顧問）名冊及大隊核發派令日期，提供給所屬分隊。服務證發證日期＝派令核發日期。",
            "**分隊系統建檔與配號**：分隊登入系統「義消人員資料維護」新增基本資料，「加入日期」務必填派令生效日期。必填項目填完後勾選「立即配發下一個可用服務證號」並儲存，系統自動選號。已有資料但沒有證號者，到編輯區補齊後用同樣方式配號。",
            "**上傳大頭照**：檔名設為「姓名」（同名者加註單位，如：臺東分隊_王小明.jpg），上傳到指定的大頭照雲端資料夾。",
            "**大隊審核與資料匯出**：確認轄屬分隊完成建檔、取號、照片上傳後，進入「義消服務證管理」核對名冊，點「匯出資料」下載 Excel 清冊，並把大頭照插入「照片」欄位。",
            "**報局複核與製證**：大隊把貼妥照片的清冊列印、核章後陳報消防局複核，再進行服務證印製。",
        ],
        "note": "證號異常修正：分隊登入系統若收到證號格式錯誤提醒，請對照實際服務證修正。",
    },
    {
        "key": "assessment",
        "icon": "📝",
        "name": "義勇消防組織業務評核系統",
        "short": "義消業務評核系統",
        "url": "https://claude.ai/artifact/RVdUWGnPJyBM8Rm6mNcJW6#d2c397f6-7cc1",
        "link_label": "系統操作手冊",
        "entry_url": "",
        "entry_label": "",
        "color": "#7c3aed",
        "tint": "#f5f3ff",
        "tab": "🚒 義消業務",
        "summary": "本局預計 12 月底辦理義消業務評核",
        "steps": [
            "**辦理時程**：本局預計於 **12 月底** 辦理義消業務評核。",
            "**系統用途**：本系統提供各單位填寫「自評表」，在評核前先自我檢視。",
            "**操作方式**：請依系統操作手冊填寫，手冊連結在上方按鈕。",
        ],
        "note": "",
    },
    {
        "key": "subsidy_plan",
        "icon": "💰",
        "name": "補捐助案件計畫產生系統",
        "short": "補捐助計畫產生系統",
        "url": "https://claude.ai/artifact/8BaVrukXwZhCyqpJGR4fcw",
        "link_label": "系統操作說明",
        "entry_url": "https://civilianforcedashboard.streamlit.app/?view=subsidy&tab=generator",
        "entry_label": "計畫產生器",
        "entry_icon": "✏️",
        "color": "#0f766e",
        "tint": "#f0fdfa",
        "tab": "💰 補捐助業務",
        "summary": "被派任務寫議員補助款案件但沒有頭緒，就從這裡開始",
        "steps": [
            "**適用情境**：被指派辦理議員補助款案件，但不知道從哪裡下手。",
            "**怎麼用**：先看「系統操作說明」，再按「計畫產生器」進入系統，依畫面引導產生補捐助案件計畫。",
        ],
        "note": "",
    },
]

_BY_KEY = {s["key"]: s for s in NEW_SYSTEMS}


def _bold(text):
    """把 **粗體** 轉成 <b>，其餘文字先跳脫，避免手冊內容裡的符號弄壞版面。"""
    parts = html.escape(text).split("**")
    return "".join(f"<b>{p}</b>" if i % 2 else p for i, p in enumerate(parts))


def render_sidebar_new_systems(st):
    """側邊欄最上方：三個新系統連結。白底卡片，左側色條保留各系統的識別色。"""
    st.markdown("#### ⭐ 三大新系統操作手冊")
    for i, s in enumerate(NEW_SYSTEMS, start=1):
        st.markdown(
            f'<a class="pt-newsys-link" href="{s["url"]}" target="_blank" rel="noopener" '
            f'style="--pt-accent:{s["color"]};">'
            f'<span class="pt-newsys-tag">NEW {i}</span>{s["icon"]} {html.escape(s["short"])} ↗</a>',
            unsafe_allow_html=True,
        )
    st.caption("以上為新上線系統，操作重點在對應的業務分頁。")


def _render_card(st, s):
    """新系統的入口卡片：名稱、一句話說明、開啟系統的按鈕。"""
    links = (
        f'<a class="pt-btn pt-btn-primary" href="{s["url"]}" target="_blank" rel="noopener">'
        f'🔗 開啟{html.escape(s["link_label"])}</a>'
    )
    if s["entry_url"]:
        links += (
            f'<a class="pt-btn pt-btn-secondary" href="{s["entry_url"]}" target="_blank" rel="noopener">'
            f'{s.get("entry_icon", "🔑")} {html.escape(s["entry_label"])}</a>'
        )
    st.markdown(
        f'<div class="pt-newsys-card" style="--pt-accent:{s["color"]};">'
        f'<span class="pt-newsys-tag">🆕 新系統</span>'
        f'<span class="pt-newsys-name">{s["icon"]} {html.escape(s["name"])}</span>'
        f'<div class="pt-newsys-summary">{html.escape(s["summary"])}</div>'
        f'{links}</div>',
        unsafe_allow_html=True,
    )


def _render_steps(st, s):
    for n, step in enumerate(s["steps"], start=1):
        st.markdown(
            f'<div style="margin:0.25rem 0;"><span class="pt-step-num">{n}</span>{_bold(step)}</div>',
            unsafe_allow_html=True,
        )
    if s["note"]:
        st.markdown(
            f'<div style="background:#fef3c7; border:1px solid #fde68a; color:#92400e; border-radius:8px; '
            f'padding:0.5rem 0.8rem; margin-top:0.6rem; font-weight:600;">⚠️ {html.escape(s["note"])}</div>',
            unsafe_allow_html=True,
        )


def render_system_highlights(st, tab_label):
    """在對應的業務分頁最上方，顯示該分頁的新系統入口與操作手冊重點。

    已取代業務卡片內容的系統（REPLACE_TASK_CONTENT）不在這裡重複顯示。
    """
    for s in NEW_SYSTEMS:
        if s["tab"] != tab_label or s["key"] in REPLACE_TASK_CONTENT.values():
            continue
        _render_card(st, s)
        with st.expander(f"📖 {s['name']}：操作手冊重點", expanded=True):
            _render_steps(st, s)


# 業務卡片標題 -> 對應的新系統
TASK_SYSTEM = {
    "義消專長資料庫定期維護": "roster_cert",
    "115年義消評核": "assessment",
    "義消申請補縣府及各鄉鎮公所補捐助案件": "subsidy_plan",
}


def render_system_for_task(st, task_title):
    """在情境說明裡，業務若有對應的新系統，就顯示該系統的入口卡片。回傳是否有顯示。"""
    s = _BY_KEY.get(TASK_SYSTEM.get(task_title))
    if not s:
        return False
    _render_card(st, s)
    return True


# 這兩個系統就是原本的業務，業務卡片的 SOP 內容改由系統入口與操作手冊重點取代
REPLACE_TASK_CONTENT = {
    "義消專長資料庫定期維護": "roster_cert",
    "115年義消評核": "assessment",
}


def render_replaced_task_content(st, task_title):
    """業務卡片展開後的內容：若該業務已由新系統取代，顯示系統入口與操作手冊並回傳 True。"""
    s = _BY_KEY.get(REPLACE_TASK_CONTENT.get(task_title))
    if not s:
        return False
    _render_card(st, s)
    _render_steps(st, s)
    return True
