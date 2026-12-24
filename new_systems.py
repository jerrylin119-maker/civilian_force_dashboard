"""新上線系統的連結與操作手冊重點（來源：各系統操作手冊）。

資料寫在程式裡而不是資料庫：承辦人在維護模式改業務卡片、或雲端備份還原後，這些入口都不會被蓋掉。
要換網址或補充說明，直接改下面的 NEW_SYSTEMS 即可。
"""
import html

from styles import portal_theme as theme

NEW_SYSTEMS = [
    {
        "key": "roster_cert",
        "icon": "🧑‍🚒",
        "name": "義消專長資料庫管理系統",
        "short": "義消專長資料庫＋服務證",
        "url": "https://claude.ai/artifact/3LUXRN34oyUFfR3cbgYtnh",
        "link_label": "系統操作手冊",
        "entry_url": "https://ttfd-volunteer.streamlit.app/",
        "entry_label": "義消專長資料庫入口",
        "color": "#ea580c",
        "tint": "#fff7ed",
        "tab": "🚒 義消業務",
        "summary": "義消名冊、專長、服務證、裝備與健康檢查資料線上維護；各分隊只看得到、也只維護本單位的資料",
        "steps": [
            "**登入**：從本入口網站登入後按「義消專長資料庫」，或直接開啟系統，用民力科核發的本單位帳號（例如 ttfd029）登入。系統含身分證字號、戶籍地址等個資，帳號密碼請勿交給他人，也不要用 LINE 或電子郵件傳送。",
            "**名冊維護**：在「📋 義消人員資料維護」新增、修改、刪除本單位人員，「加入日期」請填派令生效日期。每次存檔都會自動備份到 Google 試算表。新進或退隊異動請於**每月 5 日前**更新（義消評核的編組人數與平均年齡由這裡自動帶入）。",
            "**服務證全面換發取號**：本單位所有義消（含近二年新進隊員、顧問）建檔核對無誤後，到「🪪 義消服務證管理」按「✅ 本單位義消人員資料皆核對完成，自動取號」。新證統一發證日期 **116 年 1 月 1 日**、有效日期 **118 年 12 月 31 日**，由系統自動寫入；換發期間已暫停手動填寫證號。",
            "**大頭照與製證清冊**：大頭照以「姓名」為檔名（同名者加註單位，如「臺東分隊_王小明.jpg」）上傳到本單位大頭照雲端資料夾，按「🔍 比對大頭照」確認後，選擇單位按「📸 產生附照片清冊並下載」取得 Word 清冊。",
            "**核章送件**：清冊印出後由承辦人、主管核章送大隊；大隊核對轄區照片與清冊後彙整核章，送業務科複審，再交廠商製作。",
            "**裝備與健檢**：「📦 火搶及機能型義消裝備」登錄個人裝備配發數量與堪用情形；「🩺 義消健康檢查（測試中）」在每季名額內預排人員，3 年內已做過健檢者無法預排。",
        ],
        "note": "名冊人數不對或突然變成 0 人：請先不要新增或修改資料，立即通知民力科協助補回。",
    },
    {
        "key": "assessment",
        "icon": "📝",
        "name": "義勇消防組織業務評核系統",
        "short": "義消業務評核系統",
        "url": "https://claude.ai/artifact/2MNFn9mzfqAvoKuByCBuv2",
        "link_label": "系統操作手冊",
        "entry_url": "https://civilianforcedashboard.streamlit.app/?view=portal",
        "entry_label": "從入口網站登入評核系統",
        "color": "#7c3aed",
        "tint": "#f5f3ff",
        "tab": "🚒 義消業務",
        "summary": "分隊線上填報自評表並上傳佐證，大隊檢視轄下分隊成績，業務科複評；本局於 12 月底辦理評核",
        "steps": [
            "**登入**：評核系統要從本入口網站進入。登入入口網站後按「義勇消防組織業務自主評核」，系統會在新分頁自動登入。進入連結只能用一次、約 15 分鐘內有效，請勿加入書籤。知本分隊請在「填報分隊」分別切換「知本救災」「知本救護」填報。",
            "**分隊填報八個項目**：一 編組狀況（10 分）、二 協勤民力資訊管理系統（40 分）、三 訓練情形（20 分）、四 協勤情形（10 分）、五 裝備器材維護（10 分）、六 全年度爭取經費（2 分）、七 財務管理（3 分）、八 加分項目。**每個區塊填完都要按該區塊的「儲存」或「新增」才會存檔。**",
            "**上傳佐證**：在各項目按「📁 開啟此項目的雲端資料夾」，把檔案放進資料夾即可（系統本身沒有上傳功能）。請勿搬移、改名或刪除分隊與各項目的資料夾。",
            "**訓練時數**：全年度專業訓練須達 20 小時（救災分隊火災搶救類、救護分隊緊急救護類各至少 8 小時）；常年訓練每月至少 4 小時，救護義消每月至少 2 小時。",
            "**第四、五、七項記得勾選並儲存**：這三項未勾選合計會先扣 15 分。第六、八項逐筆新增，業務科確認後才計分。",
            "**自評與複評**：「自評試算總分」僅供參考，正式成績以業務科複評為準；複評完成後資料會鎖定，要修改請洽業務科。大隊總分＝已完成複評分隊平均分數 × 70%＋業務科配合事項（最高 30 分）。",
        ],
        "note": "第一項的編制人數、現有人數與平均年齡由義消專長資料庫自動帶入，請先把名冊更新正確。",
    },
    {
        "key": "training_control",
        "icon": "🎯",
        "name": "116年義消訓練管制系統（義消中程計畫）",
        "short": "116年義消訓練管制系統",
        "url": "https://claude.ai/artifact/JexdPA4wxFrSeBS4fFTSgR",
        "link_label": "系統操作手冊",
        "entry_url": "https://script.google.com/a/macros/eoc.ttfd.gov.tw/s/AKfycby6-5x3YkVqkUgw9cjORSkU1OsUPV6SZeCDG3ANtEhp0gZ4iuazr43CKBveXRmF_vBY/exec",
        "entry_label": "訓練管制系統",
        "color": "#1d4ed8",
        "tint": "#eff6ff",
        "tab": "🚒 義消業務",
        "summary": "116 年義消中程計畫各場訓練，依序完成 ① 填報期程 → ② 上傳成果 → ③ 核銷，三步都送出才會「已結案」",
        "steps": [
            "**登入**：從本入口網站點「116年義消訓練管制系統」，或用機關公務 Google 帳號（eoc.ttfd.gov.tw）直接開啟。請只操作自己單位的場次，每次填報、修改、上傳都會記錄帳號與時間。",
            "**① 填報期程（訓練前）**：在規劃首月的 **2 個月前**填報開始與結束日期、地點、承辦人和電話（後勤管理中心訓練為 **115 年 12 月 25 日**前）。確定日期必須在填報當天 1 個月以後；確定日期 1 個月前可自行修正，之後自動鎖定，須洽民力運用科。",
            "**② 上傳成果（訓練結束後 7 日內）**：訓練開始當天起即可上傳。訓練照片至少 4 張、每張都要填說明，簽到表 1 個檔案（多頁請合併成一份 PDF），單檔上限 15 MB；先按「儲存草稿」，檢查無誤再按「送出成果」。",
            "**③ 核銷（訓練結束後 14 日內）**：逐一填各經費科目實支金額（沒支用填 0）、核銷送件日期與簽辦／會計文號後按「送出核銷」。**任一科目超過上限都無法送出。**經常門經費須在 **116 年 10 月 14 日**前函報消防署核銷。",
            "**場次與經費**：全年共 31 場次，經費上限合計 1,347,905 元；各場次的填報期限、規劃月份與經費上限請看操作手冊附表。",
        ],
        "note": "逾期仍可送出，但會留下「逾期」註記；成果與核銷送出後不能自行修改，需由民力運用科退回後重送。",
    },
    {
        "key": "training_safety",
        "icon": "🦺",
        "name": "臺東縣消防局訓練安全管理平台",
        "short": "訓練安全管理平台",
        "url": "https://claude.ai/artifact/3L37KUFYXMzWspz6gPVMGf",
        "link_label": "系統操作手冊",
        "entry_url": "https://script.google.com/a/macros/eoc.ttfd.gov.tw/s/AKfycbzK0YPuOjrIbT0zF2SG2lOy2qKiEpdJQSeNQIoMR0bzpQoc2vJkMLhmJILJLQPCiie-ig/exec",
        "entry_label": "訓練安全管理平台",
        "color": "#0f766e",
        "tint": "#f0fdfa",
        "tab": "🎯 訓練業務",
        "summary": "依 SH-P3-001、SH-P3-002 程序書辦理訓練前風險評估、檢核表送件、成果上傳與送件清冊管制；115.12.20 起由「訓練安全計畫與檢核表填報系統」更名，網址不變",
        "steps": [
            "**登入**：用 Google 帳號登入，機關帳號或個人 Gmail 都可以。瀏覽器同時登入多個帳號而出現「目前無法開啟這個檔案」時，請改用無痕視窗或先登出其他帳號。",
            "**開始填報（正式訓練）**：由專責教官或承辦人填寫 A～F 欄並匯出檢核表（Word）。風險分數＝嚴重性 × 可能性：1～4 一般風險填 A～C；5～8 中度風險填 A～E 並完成場地檢查；9～12 高度風險全部填寫、必須指定安全官並加會局長；**13 以上不受理送件**，須變更訓練方式。",
            "**確認送件與檢附**：送件後系統在所屬大隊雲端資料夾建立專案資料夾並登錄送件清冊。訓練計畫及課程表放「1_計畫及課程表」，核章後的檢核表放「2_訓練安全計畫與檢核表」。",
            "**成果上傳**：訓練後由專責教官填 H 欄（異常事件）與 I 欄（訓後安全檢討），並在**訓練日期後 14 天內**把簽到表、照片、考核紀錄、複核後檢核表上傳「3_成果資料」，逾期會以紅字提醒。",
            "**分隊自主訓練**：平日在隊自主訓練免辦風險評估，安全官宣達程序書要點並完成安全檢核後送出即可。涉及實火或煙霧、人員入水、垂降懸吊、超過二層樓的高處作業、雲梯車載人升空、船艇下水時，須改走「開始填報」。",
            "**程序書快速查詢與送件清冊**：可用關鍵字查詢 47 份安全程序書重點，發生事故時用「事故調查對照」比對。送件清冊全體可檢視送件、檢附、成果與影片繳交情形，由民力運用科勾稽管制。",
        ],
        "note": "訓練檢核表的風險分數（1～16）與勤務程序書 6.2 的 1～5 級矩陣是兩套算法，請不要混用。",
    },
    {
        "key": "training_video",
        "icon": "🎬",
        "name": "訓練影片繳交平台",
        "short": "訓練影片繳交平台",
        "url": "https://claude.ai/artifact/HHX2194jYssf6EtpLEsYkw",
        "link_label": "系統操作手冊",
        "entry_url": "https://script.google.com/macros/s/AKfycbw2bo65vYJXnRJC447SmlUSSO7pfzwJiQY1YXRdq9BxedYg3I3v7x6h-rME-n7TC7Odrg/exec",
        "entry_label": "訓練影片繳交網頁",
        "color": "#7c3aed",
        "tint": "#f5f3ff",
        "tab": "🎯 訓練業務",
        "summary": "各大隊填報人繳交訓練課程資料與影片：拍攝 → 壓縮 → 填報建立專屬資料夾 → 上傳；不需要 Google 帳號，也不需要繳交碼",
        "steps": [
            "**拍攝**：依網頁上的「攝影重點」拍攝。手機橫拿，設定 1080p、30fps，用腳架固定；一個動作或一段講解拍一支，示範動作正面、側面各拍一次。原檔用傳輸線或雲端複製到電腦，**不要用 LINE 傳**，畫質會被壓壞。",
            "**壓縮**：網頁只收壓縮過的影片。第一次先按「下載影片壓縮工具」並解壓縮；把同一堂課的影片放進一個資料夾，拖到「壓縮影片.bat」上，壓好的影片在「壓縮後」資料夾。單支影片上限 300MB。",
            "**填報建立資料夾**：填寫單位、課程名稱、上課日期、填報人姓名和聯絡電話，按「建立專屬教材資料夾」。畫面出現的「**專屬繳交連結**」請複製保存，例如貼到 LINE 記事本。",
            "**上傳並繳交**：課程表一定要交，講義、簽到表、照片可以一起選；影片到「壓縮後」資料夾全選。網頁會自動檢查並依拍攝時間排序、改檔名，全部顯示「通過」後按「上傳並繳交」，看到「繳交完成，雲端檢核通過」才算完成。",
            "**補交與期限**：補交、分批交、換電腦交或請同仁代傳，都用同一個專屬繳交連結；連結弄丟了，用相同的單位、課程名稱和上課日期再填一次就會回到同一個資料夾。經民力運用科在送件清冊指定需繳交影片的訓練，期限為**訓練日期後 14 天**。",
        ],
        "note": "上傳完成前不要關閉網頁；上傳到一半失敗時，網路恢復後再按一次「上傳並繳交」，同名檔案會被取代，不會重複。",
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
    """側邊欄最上方：新系統操作手冊連結。白底卡片，左側色條保留各系統的識別色。"""
    st.markdown("#### ⭐ 新系統操作手冊")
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
    "韌性臺灣－強化各類型義消科技化訓練與精進裝備中程計畫": "training_control",
    "義消申請補縣府及各鄉鎮公所補捐助案件": "subsidy_plan",
    "教育訓練管理": "training_safety",
}


def render_system_for_task(st, task_title):
    """在情境說明裡，業務若有對應的新系統，就顯示該系統的入口卡片。回傳是否有顯示。"""
    s = _BY_KEY.get(TASK_SYSTEM.get(task_title))
    if not s:
        return False
    _render_card(st, s)
    return True


# 這些系統就是原本的業務，業務卡片的 SOP 內容改由系統入口與操作手冊重點取代
REPLACE_TASK_CONTENT = {
    "義消專長資料庫定期維護": "roster_cert",
    "115年義消評核": "assessment",
    "韌性臺灣－強化各類型義消科技化訓練與精進裝備中程計畫": "training_control",
}


def render_replaced_task_content(st, task_title):
    """業務卡片展開後的內容：若該業務已由新系統取代，顯示系統入口與操作手冊並回傳 True。"""
    s = _BY_KEY.get(REPLACE_TASK_CONTENT.get(task_title))
    if not s:
        return False
    _render_card(st, s)
    _render_steps(st, s)
    return True


def render_sidebar_system_button(st, key):
    """側邊欄的系統入口卡片：圖示、名稱和一顆直接開啟系統的按鈕（該系統自己的 Google 登入）。"""
    s = _BY_KEY.get(key)
    if not s or not s["entry_url"]:
        return
    with theme.card_container(f"pt-sys-{key}-side"):
        st.markdown(theme.system_card_head(s["icon"], s["short"]), unsafe_allow_html=True)
        try:
            st.link_button(f"登入{s['short']} ↗", s["entry_url"], type="primary", width="stretch")
        except TypeError:
            st.link_button(f"登入{s['short']} ↗", s["entry_url"], type="primary", use_container_width=True)
