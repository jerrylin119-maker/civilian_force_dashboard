"""案件登錄與管制（取代雲端表單 + 手動填寫）。

表格結構與現行「115年議員補助款一覽表 (回覆)」完全一致：同樣的欄位順序、同樣的兩列標題。
所以這個模組以「欄位位置」讀寫（標題有重複，例如兩個「審核結果」），連線時會逐欄核對標題，
對不上就拒絕寫入，不會悄悄寫錯欄。

分層：
  - 欄位與階段定義（FIELDS、STAGES）：誰能改哪幾欄
  - 儲存層（MemoryStore / SheetStore）：只管讀整張表、附加一列、改幾格。換成資料庫只要換這一層
  - 案件邏輯（CaseRegistry）：編號、驗證、依角色寫入、狀態判斷、異動紀錄
這個檔案不依賴 Streamlit，可以直接做單元測試。
"""
from __future__ import annotations

import hashlib
import hmac
import re
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))

HEADER_ROWS = 2          # 第 1 列：分組標題；第 2 列：欄位標題；資料從第 3 列開始
LOG_SHEET_NAME = "異動紀錄"
LOG_HEADERS = ["時間", "案件編號", "帳號", "角色", "階段", "異動內容", "來源"]
# 項目明細、附件、聯絡人備註不放進案件主表（欄位要跟表單回應一致）。另開這張小表。
DETAIL_SHEET_NAME = "案件內容"
DETAIL_HEADERS = ["案件編號", "聯絡人", "項目明細", "附件", "備註", "更新時間", "人數", "初審勾選", "計畫內容", "核銷附件勾選"]

# 大隊②初審必勾。手動登錄再加產生器才會擋的項目。
REVIEW_CHECKS = (
    ("suggest_form", "議員或公所建議表：全銜「臺東縣消防局」、統編 93501824、案件名稱與計畫名稱完全一致、關防欄空白"),
    ("suggest_amount", "每位議員一張建議表，各張建議補助金額加總等於計畫的補助款"),
    ("split_sources", "同一計畫不論有幾個補助來源，都只登錄一案（沒有拆成兩案重複申請）"),
    ("lead_time", "送件是否還趕得上「活動前 1 個月」"),
    ("roster", "參加人員名冊有沒有附上，人數和系統一不一致"),
    ("case_no_on_paper", "案號有沒有寫回紙本計畫和陳報單"),
)
MANUAL_EXTRA_CHECKS = (
    ("wording", "計畫名稱或內容沒有「聯誼、餐敘、聯歡、健身」"),
    ("award_in_plan", "計畫書內沒有寫獎勵或敘獎額度"),
    ("budget_rules", "自籌 30%、餐費紀念品 50%、雜支 5%，且補助不大於總經費"),
    ("nhi_capital", "二代健保沒有用補助款，活動類沒有併入設備購置"),
    ("item_note", "每個品項都有用途說明"),
    ("schedule_qty", "需要課程表的活動已列出，便當人數對得起來或已註明來源"),
)

# ---------------------------------------------------------------- 角色與階段
# 改了案件登錄相關程式（本檔、case_accounts、case_pages、subsidy_sso、suggestions）就把這個數字加 1，
# 並同步改 app.py 的 _CASE_MODULES_REVISION：Streamlit 重新部署後只重跑 app.py，
# 已載入記憶體的這些模組可能還是舊版，數字對不上時 app.py 會強制重新載入。
MODULE_REVISION = 24

ROLE_UNIT = "unit"            # 分隊承辦人
ROLE_BATTALION = "battalion"  # 大隊
ROLE_SECTION = "section"      # 業務科室
ROLE_TEAM = "team"            # 補捐小組：科室函文補捐單位後審核，只看案件列表、填處理進度
ROLE_LABELS = {ROLE_UNIT: "分隊", ROLE_BATTALION: "大隊", ROLE_SECTION: "業務科室", ROLE_TEAM: "補捐小組"}

# 補捐小組的處理進度另存「補捐小組」工作表，不動案件主表的 33 欄。只記狀態，不改案件流程。
TEAM_SHEET_NAME = "補捐小組"
TEAM_HEADERS = ["案件編號", "處理進度", "說明", "處理人", "更新時間"]
TEAM_STATUS_CHOICES = ("", "已入案", "退回修正", "電話聯繫")
TEAM_STAGE_LABEL = "補捐小組審核"

# 欄位：key -> (欄位位置 0 起算, 標題開頭, 階段)
# 「標題開頭」只用來核對，取標題去掉空白後的前幾個字即可。
FIELDS = {
    "timestamp":      (1,  "時間戳記",     "submit"),
    "battalion":      (2,  "所屬大隊",     "submit"),
    "unit":           (3,  "承辦單位",     "submit"),
    "officer":        (4,  "承辦人",       "submit"),
    "purpose":        (5,  "經費用途",     "submit"),
    "plan_name":      (6,  "計畫名稱",     "submit"),
    "date_start":     (7,  "活動日期(始)", "submit"),
    "date_end":       (8,  "活動日期(末)", "submit"),
    "total":          (9,  "計畫總經費概算", "submit"),
    "applied":        (10, "爭取經費",     "submit"),
    "source_kind":    (11, "補助款來源",   "submit"),
    "source_detail":  (12, "補助款來源細項", "submit"),
    "first_result":   (13, "審核結果",     "first_review"),
    "first_by":       (14, "審核人員",     "first_review"),
    "received":       (15, "收件",         "second_review"),
    "received_at":    (16, "收件",         "second_review"),
    "section_dept":   (17, "承辦科室",     "second_review"),
    "section_officer": (18, "承辦人",      "second_review"),
    "apply_doc_no":   (19, "申請補助",     "second_review"),
    "approve_status": (20, "補助單位",     "reply"),
    "approve_no":     (21, "核准案號",     "reply"),
    "approve_amount": (22, "核准金額",     "reply"),
    "letter_back":    (23, "核准函是否",   "reply"),
    "settle_first_result": (24, "審核結果", "settle_first"),
    "settle_first_by": (25, "審核人員",    "settle_first"),
    "settle_doc_no":  (26, "核銷",         "settle_second"),
    "settle_amount":  (27, "核銷金額",     "settle_second"),
    "settle_status":  (28, "核銷進度",     "settle_second"),
    "note":           (29, "備註",         "note"),
    "no_defect":      (30, "審查無缺失",   "defect"),
    "defect":         (31, "簡寫缺失",     "defect"),
    "case_no":        (32, "案件編號",     "system"),   # 新增在最後一欄（AG）
}
N_COLS = 33

STAGE_LABELS = {
    "submit": "① 登錄",
    "first_review": "② 大隊初審",
    "second_review": "③ 業務科複審",
    "reply": "④ 補捐單位回覆進度",
    "settle_first": "⑤ 核銷初審",
    "settle_second": "⑥ 核銷複審",
    "note": "備註",
    "defect": "缺失登記",
}
# 哪個角色能編輯哪個階段（大隊的審核只限自己所屬大隊的案件，見 can_edit）
# ② 大隊初審只給該案所屬大隊。民力訓練科可以代為覆核，但必須記入異動紀錄。
STAGE_ROLES = {
    "submit": {ROLE_UNIT, ROLE_BATTALION},   # 分隊登錄；大隊也可登錄大隊本身的案件
    "first_review": {ROLE_BATTALION},
    "second_review": {ROLE_SECTION},
    "reply": {ROLE_SECTION},          # 補捐單位回覆進度：只有主辦科室；只有公所補捐由大隊主辦時，大隊才能填（見 can_edit）
    "settle_first": {ROLE_BATTALION, ROLE_SECTION},
    "settle_second": {ROLE_SECTION},
    "note": {ROLE_BATTALION, ROLE_SECTION},
    "defect": {ROLE_SECTION},
}
# 後面階段一有資料，前面階段就鎖定。備註、缺失不在這條線上。
STAGE_SEQUENCE = ["first_review", "second_review", "reply", "settle_first", "settle_second"]
# 前一階段要先完成才能進下一階段：階段 -> (欄位, 必須等於)
# 補捐單位回覆進度（④）的固定選項
SENT_TO_COUNTY = "本局已函文"          # 科室函文給補捐單位（縣府、公所、議會…）後選這個，案件進入補捐小組審核
APPROVE_REVIEWING = "補捐單位審核中"
APPROVED = "補捐單位已核准"             # 選這個，大隊才能做核銷初審
NOT_GRANTED = "未獲補助（入案研議）"
# 核准函回寄分隊：選「已回寄」，案件交回分隊執行計畫（辦活動、購置設備）
LETTER_BACK_DONE = "已回寄"
LETTER_BACK_CHOICES = ("", LETTER_BACK_DONE, "尚未回寄")
EXECUTING = "分隊執行計畫中（已核准）"
# 分隊辦完活動或購置完成、核銷資料送大隊後按「送核銷」，寫在核銷初審結果欄，等大隊審
SETTLE_SUBMITTED = "分隊已送核銷"
SETTLE_WAITING = "待大隊核銷初審"

STAGE_PREREQ = {
    "second_review": ("first_result", "通過"),
    "reply": ("received", True),
    "settle_first": ("approve_status", APPROVED),
    "settle_second": ("settle_first_result", "通過"),
}

BOOL_FIELDS = {"received", "no_defect"}   # 試算表裡存 TRUE / FALSE（勾選方塊）

DELETED_SHEET_NAME = "已刪除案件"
DELETED_HEADERS = ["刪除時間", "刪除者", "刪除原因", "案件編號"]
ADMIN_LOGINS = {"民力訓練科"}   # 重設密碼、代為初審、修改已鎖定階段；案件清單仍不包含其他科室已收的案
# 承辦科室（寫進「承辦科室」欄的全名），需與 case_accounts.SECTIONS 的值一致
SECTION_DEPTS = ("民力運用及訓練科", "緊急救護科", "資通作業科", "災害搶救科", "預防調查科", "綜合企劃科")
# 這些階段的資料屬於「承辦科室」，收件後只有該科室能改（民力訓練科只在階段已鎖定時能覆核）
DEPT_STAGES = {"second_review", "reply", "settle_second", "defect"}
# 只有公所補捐的案件由大隊主辦：「承辦科室」欄寫大隊名稱，上面這些階段改由該大隊辦理（初審、複審、發文）。

FIRST_REVIEW_RESULTS =["通過", "退回分隊修正"]
# 複審單位（科室）收件後、函文前發現問題，退回大隊初審：寫在初審結果欄，等大隊重新判斷（通過或退回分隊）
SECOND_RETURNED = "複審退回大隊"
SECOND_RETURNED_STATUS = "複審退回，待大隊處理"
PURPOSES = ["設備費", "活動費"]
# 核准進度、核銷進度改成固定選項，避免自由輸入（例如「核准」「已函文」）讓流程卡住。
# 空白代表還沒填。既有的自由文字若不是下面的同義詞，會保留原值、不自動推進。
APPROVE_STATUS_CHOICES = ("", SENT_TO_COUNTY, APPROVE_REVIEWING, APPROVED, NOT_GRANTED)
# 科室函文給補捐單位（縣府、公所、議會…）後選這個，案件就進入補捐小組審核階段。
# 早期版本的寫法（已函文縣府、已函文、審核中、已核准、未獲補助…）讀到時一律對應到上面的新選項。
SETTLE_STATUS_CHOICES = ("", "辦理中", "已函發")
APPROVE_SYNONYMS = {"已核准": APPROVED, "核准": APPROVED, "審核中": APPROVE_REVIEWING, "未獲補助": NOT_GRANTED,
                    "未獲補助(入案研議)": NOT_GRANTED,
                    "已函文": SENT_TO_COUNTY, "已函文到縣府": SENT_TO_COUNTY, "已函縣府": SENT_TO_COUNTY,
                    "已函文縣府": SENT_TO_COUNTY, "函文": SENT_TO_COUNTY, "已發文": SENT_TO_COUNTY}
SETTLE_SYNONYMS = {"已函發": "已函發", "已函文": "已函發"}

BATTALION_CODES = {
    "台東大隊": "台", "關山大隊": "關", "成功大隊": "成", "大武大隊": "武",
}
BATTALIONS = list(BATTALION_CODES)


def battalion_led(case):
    """這件案子由大隊主辦（承辦科室欄寫的是大隊）。"""
    return case is not None and _clean(case["section_dept"]) in BATTALION_CODES


def lead_choices(case):
    """承辦單位可選：各科室，加上這件案子所屬的大隊。"""
    own = _clean(case["battalion"]) if case is not None else ""
    return [""] + list(SECTION_DEPTS) + ([own] if own in BATTALION_CODES else [])

CASE_NO_RE = re.compile(r"^(\d{3})-(.)-(\d{4})$")


# ---------------------------------------------------------------- 小工具
def _clean(v):
    return "" if v is None else str(v).strip()


FIELD_LABELS = {k: re.split(r"[\s(（]", head)[0] for k, (_i, head, _s) in FIELDS.items()}
FIELD_LABELS.update({"first_result": "初審結果", "first_by": "初審人員", "received": "收件", "received_at": "收件時間",
                     "section_officer": "科室承辦人", "settle_first_result": "核銷初審結果",
                     "settle_first_by": "核銷初審人員", "settle_doc_no": "核銷發文字號",
                     "apply_doc_no": "申請發文字號", "approve_status": "核准進度", "approve_no": "核准案號",
                     "approve_amount": "核准金額", "letter_back": "核准函回寄", "applied": "爭取經費",
                     "total": "總經費", "source_detail": "來源細項", "return_reason": "退回原因",
                     "review_checks": "初審勾選"})


def _norm_header(text):
    return re.sub(r"\s+", "", _clean(text))


def now_text(now=None):
    n = now or datetime.now(TZ)
    if n.tzinfo is None:
        n = n.replace(tzinfo=TZ)
    else:
        n = n.astimezone(TZ)
    return f"{n.year}/{n.month}/{n.day} {n:%H:%M:%S}"


def normalize_approve_status(value):
    text = _clean(value)
    return APPROVE_SYNONYMS.get(text, text)


def normalize_settle_status(value):
    text = _clean(value)
    return SETTLE_SYNONYMS.get(text, text)


def progress_options(current, choices, normalize):
    """下拉選項。舊的自由文字若不在清單裡，附在最後，避免一打開就把原值弄丟。"""
    current = _clean(current)
    opts = list(choices)
    canon = normalize(current)
    if current and canon not in opts and current not in opts:
        opts.append(current)
    selected = canon if canon in opts else (current if current in opts else "")
    return opts, selected


def _stage_has_progress(case, stage):
    """這個階段是否已經有人填過。預先放好的 FALSE 勾選方塊不算。
    承辦單位（主辦單位）登錄時就會帶入，不算③已開始，否則大隊初審會被鎖住。"""
    for key, (_idx, _head, st) in FIELDS.items():
        if st != stage or key == "section_dept":
            continue
        if key in BOOL_FIELDS:
            if _truthy(case[key]):
                return True
        elif _clean(case[key]):
            return True
    return False


def stage_is_locked(case, stage):
    """下一階段已經開始時，這一階段鎖定。備註與缺失不受此限。"""
    if stage not in STAGE_SEQUENCE or case is None:
        return False
    if stage == "first_review" and _clean(case["first_result"]) in (SECOND_RETURNED, "退回分隊修正") \
            and not _clean(case["approve_status"]):
        return False     # 複審退回大隊（或大隊再退分隊）：大隊初審重新開放
    if stage == "first_review" and not _truthy(case["received"]) and not _clean(case["approve_status"]):
        return False     # 分隊修正重送後還沒重新收件：複審欄位留著舊資料，不算已開始
    idx = STAGE_SEQUENCE.index(stage)
    return any(_stage_has_progress(case, later) for later in STAGE_SEQUENCE[idx + 1:])


def in_team_stage(case):
    """案件是否已進入（或走過）補捐小組審核：科室在「補助單位核准進度」選了已函文或之後的進度。"""
    return bool(_clean(case["approve_status"]))


def known_unit_battalion(unit):
    """分隊名稱對到所屬大隊。不是 27 個分隊之一（例如大隊自己辦）回傳空字串。"""
    name = _clean(unit).replace("臺", "台").replace(" ", "").replace("　", "")
    if not name:
        return ""
    import case_accounts as accounts
    for battalion, units in accounts.ORG.items():
        if name in units:
            return battalion
    return ""


def _require_password_changed(account):
    if getattr(account, "must_change", False):
        raise RegistryError("請先更改密碼後才能使用案件功能")


def _admin_override(account, stage, case):
    """民力訓練科代做初審，或修改已鎖定的前階段。"""
    if not getattr(account, "is_admin", False):
        return False
    return stage == "first_review" or stage_is_locked(case, stage)


def _coerce_progress(new, old, choices, normalize, label):
    """固定選項。同義詞改成標準寫法；舊的自由文字可以原樣留著，但不能改成另一段自由文字。"""
    new = normalize(_clean(new))
    old = _clean(old)
    allowed = set(choices)
    if old and old not in allowed:
        allowed.add(old)
    if new not in allowed:
        names = "、".join(item for item in choices if item)
        raise RegistryError(f"「{label}」請從清單選擇（{names}）")
    return new


def date_text(d):
    if isinstance(d, (date, datetime)):
        return f"{d.year}/{d.month}/{d.day}"
    return _clean(d)


def to_int(v):
    s = re.sub(r"[,\s]", "", _clean(v))
    if not s:
        return 0
    try:
        return int(round(float(s)))
    except ValueError:
        return 0


def roc_year(d=None):
    d = d or date.today()
    return d.year - 1911


def plan_year(data, today=None):
    """案號用的年度：計畫的年度（例：12 月就登錄的 116 年度案件編成 116-台-0001）。
    依序看 year 欄、計畫名稱的「○○○年度」、活動開始日期，都沒有才用登錄當天的民國年。"""
    this = roc_year(today)
    def ok(y):
        return isinstance(y, int) and this - 1 <= y <= this + 1
    y = to_int(data.get("year")) if data.get("year") not in (None, "") else None
    if ok(y):
        return y
    m = re.search(r"(\d{3})年度", _clean(data.get("plan_name")))
    if m and ok(int(m.group(1))):
        return int(m.group(1))
    d = data.get("date_start")
    if isinstance(d, date):
        return d.year - 1911 if ok(d.year - 1911) else this
    m = re.match(r"\s*(\d{4})[/-]", _clean(d))
    if m and ok(int(m.group(1)) - 1911):
        return int(m.group(1)) - 1911
    return this


# ---------------------------------------------------------------- 帳號
PBKDF2_ROUNDS = 120_000   # 測試時會調低；正式環境不要改


def hash_password(password, salt=None):
    """產生 'salt$hash' 格式，放進 Streamlit Secrets，不要放明碼。"""
    import os
    salt = salt or os.urandom(8).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ROUNDS).hex()
    return f"{salt}${digest}"


def verify_password(password, stored):
    try:
        salt, _ = stored.split("$", 1)
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, salt), stored)


@dataclass
class Account:
    login: str
    role: str
    display: str = ""
    battalion: str = ""   # 分隊與大隊帳號所屬大隊；科室帳號留空
    unit: str = ""        # 分隊帳號的單位名稱；科室帳號是科室全名（寫進「承辦科室」欄）
    password_hash: str = ""
    must_change: bool = False   # 還在用初始密碼，或被管理者重設後尚未更換

    @property
    def label(self):
        return self.display or self.login

    @property
    def is_admin(self):
        """民力訓練科：可重設密碼、代為初審、修改已鎖定的前階段（會記入管理者覆核）。"""
        return self.role == ROLE_SECTION and self.login in ADMIN_LOGINS


def account_menu_label(account):
    """登入清單與頁首用的單位名稱。"""
    if account.role == ROLE_SECTION:
        return f"科室｜{account.login}"
    if account.role == ROLE_TEAM:
        return account.login
    if account.role == ROLE_BATTALION:
        return f"大隊｜{account.login}"
    if account.battalion:
        return f"{account.battalion}　{account.login}"
    return account.login


def cached_value(cache, key, now, ttl, loader):
    """ttl 秒內重複讀同一個 key 不再呼叫 loader。給頁首待辦數字用，避免每次重繪都打試算表。"""
    hit = cache.get(key)
    if hit is not None and now - hit[0] < ttl:
        return hit[1]
    value = loader()
    cache[key] = (now, value)
    return value


def encode_items(items):
    lines = []
    for it in items or []:
        lines.append("\t".join(_clean(it.get(k)) for k in ("name", "qty", "unit", "price", "total", "remark")))
    return "\n".join(line for line in lines if line.strip())


def decode_items(text):
    out = []
    for line in _clean(text).splitlines():
        parts = (line.split("\t") + [""] * 6)[:6]
        if not any(parts):
            continue
        out.append({"name": parts[0], "qty": parts[1], "unit": parts[2],
                    "price": parts[3], "total": parts[4], "remark": parts[5]})
    return out


def review_items(manual):
    """手動登錄要多勾產生器會擋下的項目。"""
    return REVIEW_CHECKS + (MANUAL_EXTRA_CHECKS if manual else ())


def one_month_before(day):
    """活動開始日的前一個日曆月（不含另外再減 7 天）。"""
    from plan_generator import add_months
    return add_months(day, -1)


def submission_brief(case, detail=None):
    """審核人要看的送審摘要。detail 是「案件內容」表的快照；沒有時只顯示主表欄位。"""
    detail = detail or {}
    start, end = _clean(case["date_start"]), _clean(case["date_end"])
    when = f"{start or '—'}～{end or '—'}" if (start or end) else "—"
    source = " ".join(x for x in (_clean(case["source_kind"]), _clean(case["source_detail"])) if x)
    contact = _clean(detail.get("contact")) or _clean(case["officer"])
    note = _clean(detail.get("note")) or _clean(case["note"])
    fields = [
        ("計畫名稱", _clean(case["plan_name"]) or "—"),
        ("單位", " ".join(x for x in (_clean(case["battalion"]), _clean(case["unit"])) if x) or "—"),
        ("活動日期", when),
        ("經費來源", source or "—"),
        ("總經費", f"{to_int(case['total']):,}"),
        ("爭取經費", f"{to_int(case['applied']):,}"),
        ("聯絡人", contact or "—"),
        ("承辦人", _clean(case["officer"]) or "—"),
        ("經費用途", _clean(case["purpose"]) or "—"),
        ("目前狀態", case.status if hasattr(case, "status") else case_status(case)),
        ("備註", note or "—"),
    ]
    return {
        "fields": fields,
        "items": list(detail.get("items") or []),
        "attachments": list(detail.get("attachments") or []),
        "has_detail": bool(detail.get("stored")),
    }


def load_accounts(rows):
    """rows：Secrets 裡的帳號清單（list of dict）。壞資料略過。"""
    out = {}
    for r in rows or []:
        try:
            login = _clean(r.get("login"))
            role = _clean(r.get("role"))
        except AttributeError:
            continue
        if not login or role not in ROLE_LABELS or not _clean(r.get("password_hash")):
            continue
        out[login] = Account(login=login, role=role, display=_clean(r.get("display")),
                             battalion=_clean(r.get("battalion")), unit=_clean(r.get("unit")),
                             password_hash=_clean(r.get("password_hash")))
    return out


def authenticate(accounts, login, password):
    acct = accounts.get(_clean(login))
    # 帳號不存在也做一次雜湊，避免從回應時間猜出帳號
    stored = acct.password_hash if acct else "00$" + "0" * 64
    ok = verify_password(password or "", stored)
    return acct if (acct and ok) else None


# ---------------------------------------------------------------- 儲存層
class StoreError(Exception):
    pass


class BaseStore:
    """子類別只需實作四個方法。rows 是整張表（含兩列標題），每列是字串 list。"""

    def read_all(self):
        raise NotImplementedError

    def append_row(self, values):
        raise NotImplementedError

    def write_cells(self, row_no, cells):
        """row_no 是 1 起算的列號；cells 是 {欄位位置(0 起算): 值}。"""
        raise NotImplementedError

    def append_log(self, values):
        raise NotImplementedError

    def append_logs(self, rows):
        for r in rows:
            self.append_log(r)

    def write_rows(self, rows):
        for row_no, cells in rows.items():
            self.write_cells(row_no, cells)

    def read_log(self, limit=200):
        return []

    # 其他工作表（例如「帳號」）：整張很小，直接整張讀寫
    def read_tab(self, name):
        """回傳含標題列的所有列；工作表不存在回傳 []。"""
        raise NotImplementedError

    def append_tab_rows(self, name, headers, rows):
        """工作表不存在就建立（寫入標題）；再附加 rows。"""
        raise NotImplementedError

    def update_tab_cells(self, name, row_no, cells):
        raise NotImplementedError


class MemoryStore(BaseStore):
    """測試與示範用，資料不保存。標題與正式表一致。"""

    def __init__(self, header_row=None):
        self.rows = [[""] * N_COLS, list(header_row or standard_header_row())]
        self.log = [list(LOG_HEADERS)]
        self.tabs = {}

    def read_tab(self, name):
        return [list(r) for r in self.tabs.get(name, [])]

    def append_tab_rows(self, name, headers, rows):
        tab = self.tabs.setdefault(name, [list(headers)])
        tab.extend([_clean(v) for v in r] for r in rows)

    def update_tab_cells(self, name, row_no, cells):
        row = self.tabs[name][row_no - 1]
        for idx, val in cells.items():
            while len(row) <= idx:
                row.append("")
            row[idx] = _clean(val)

    def read_all(self):
        return [list(r) for r in self.rows]

    def append_row(self, values):
        self.rows.append([_clean(v) for v in values])
        return len(self.rows)

    def write_cells(self, row_no, cells):
        while len(self.rows) < row_no:
            self.rows.append([""] * N_COLS)
        row = self.rows[row_no - 1]
        for idx, val in cells.items():
            while len(row) <= idx:
                row.append("")
            row[idx] = _clean(val)

    def append_log(self, values):
        self.log.append([_clean(v) for v in values])

    def read_log(self, limit=200):
        return [dict(zip(LOG_HEADERS, r)) for r in self.log[1:][-limit:]]


def sheet_error_text(exc):
    """把 Google 試算表的錯誤翻成看得懂的一句話，附上 Google 回覆的代碼與原因（不含任何案件資料），方便判斷。"""
    resp = getattr(exc, "response", None)
    code = getattr(resp, "status_code", None)
    status = reason = ""
    try:
        err = resp.json().get("error", {})
        status, reason = str(err.get("status", "")), str(err.get("message", ""))[:160]
    except Exception:
        pass
    if code == 429:
        hint = "案件試算表這一分鐘使用太頻繁，Google 暫時拒絕讀取。請等 1 分鐘後重新整理頁面，資料不會遺失。"
    elif code == 403:
        hint = "Google 拒絕存取試算表，可能是試算表的共用權限被改掉（服務帳號要有編輯權限）。"
    elif code == 404:
        hint = "找不到試算表或工作表，可能被刪除、改名，或試算表 ID 設定錯誤。"
    elif code == 400 and "cells" in reason.lower():
        hint = "試算表的儲存格總數已達 Google 上限（1,000 萬格），無法新增工作表或列。請刪除不用的空白列或工作表。"
    elif code is None:
        return f"暫時無法讀取案件試算表（{type(exc).__name__}），請稍後重新整理；一直出現請洽系統維護者。"
    else:
        hint = "暫時無法讀取案件試算表，請稍後重新整理；一直出現請洽系統維護者。"
    detail = "　".join(x for x in (f"代碼 {code}", status, reason) if x)
    return f"{hint}（Google 回覆：{detail}）"


def _retry_sheet(fn, *args, **kwargs):
    """Google 試算表每分鐘有讀寫次數上限，超過會回 429；伺服器偶爾也會回 5xx。等一下再試，最多約 15 秒。"""
    import time
    waits = (1, 2, 4, 8)
    for n in range(len(waits) + 1):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            if code not in (429, 500, 502, 503) or n == len(waits):
                raise
            time.sleep(waits[n])


class SheetStore(BaseStore):
    """Google 試算表。需要服務帳號，且試算表已分享給該帳號（編輯者）。
    工作表物件會記住，不必每次都向 Google 查整本試算表的資訊（那也算一次讀取，容易超過每分鐘上限）。"""

    def __init__(self, spreadsheet_id, worksheet_name, service_account_info):
        try:
            import gspread
        except ImportError as exc:  # pragma: no cover
            raise StoreError("缺少 gspread 套件，請確認 requirements.txt") from exc
        try:
            client = gspread.service_account_from_dict(dict(service_account_info))
            self.book = _retry_sheet(client.open_by_key, spreadsheet_id)
            self.ws = _retry_sheet(self.book.worksheet, worksheet_name)
        except Exception as exc:
            raise StoreError(f"無法連到試算表：{type(exc).__name__}") from exc
        self._log_ws = None
        self._tabs = {}          # 工作表名稱 → 工作表物件
        self._missing = {}       # 工作表名稱 → 最近一次確認不存在的時間
        self._init_cache()

    # ---- 讀取快取：Google 每人每分鐘最多 60 次讀取，同一份資料短時間內不重複讀。
    # 這個物件所有使用者共用；本系統寫入時立刻清掉對應的快取，所以存檔後馬上看得到。
    # 讀取失敗（例如 429 太頻繁）時，先用最近一次讀到的資料，不讓畫面整個停掉。
    READ_TTL = {"main": 30, "log": 60}
    TAB_TTL = 60

    def _init_cache(self):
        import threading
        self._cache = {}
        self._cache_lock = threading.Lock()

    def _cached(self, key, ttl, fn):
        import time
        if not hasattr(self, "_cache"):
            self._init_cache()
        with self._cache_lock:
            hit = self._cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return [list(r) for r in hit[1]]
        try:
            rows = fn()
        except Exception:
            if hit:
                return [list(r) for r in hit[1]]      # 讀取失敗：先用上一份
            raise
        with self._cache_lock:
            self._cache[key] = (time.time(), [list(r) for r in rows])
        return [list(r) for r in rows]

    def _drop(self, *keys):
        if not hasattr(self, "_cache"):
            self._init_cache()
        with self._cache_lock:
            for k in keys:
                self._cache.pop(k, None)

    def read_all(self):
        # 表單預先放了到數萬列的勾選方塊，整張讀會很慢；只讀到「所屬大隊」欄（C）最後有字的那一列
        def fetch():
            last = max(len(_retry_sheet(self.ws.col_values, 3)), HEADER_ROWS)
            return _retry_sheet(self.ws.get, f"A1:{_col_letter(N_COLS - 1)}{last}")
        return self._cached("main", self.READ_TTL["main"], fetch)

    def append_row(self, values):
        self._drop("main")
        res = _retry_sheet(self.ws.append_row, values, value_input_option="USER_ENTERED",
                           insert_data_option="INSERT_ROWS", table_range="A1")
        rng = (res.get("updates") or {}).get("updatedRange", "")
        m = re.search(r"!\D+(\d+)", rng)
        if not m:
            raise StoreError("寫入後無法確認列號")
        return int(m.group(1))

    def write_cells(self, row_no, cells):
        self.write_rows({row_no: cells})

    def write_rows(self, rows):
        """{列號: {欄位位置: 值}} 一次寫完（只算一次寫入）。"""
        from gspread.utils import rowcol_to_a1
        data = [{"range": rowcol_to_a1(r, idx + 1), "values": [[val]]}
                for r, cells in rows.items() for idx, val in cells.items()]
        if data:
            self._drop("main")
            _retry_sheet(self.ws.batch_update, data, value_input_option="USER_ENTERED")
            self._drop("main")

    def _log(self):
        if self._log_ws is None:
            ws = self._tab(LOG_SHEET_NAME, LOG_HEADERS)
            self._log_ws = ws
        return self._log_ws

    def append_log(self, values):
        _retry_sheet(self._log().append_row, values, value_input_option="RAW")
        self._drop("log")

    def append_logs(self, rows):
        if rows:
            _retry_sheet(self._log().append_rows, [list(r) for r in rows], value_input_option="RAW")
            self._drop("log")

    def read_log(self, limit=200):
        rows = self._cached("log", self.READ_TTL["log"], lambda: _retry_sheet(self._log().get_all_values))[1:][-limit:]
        return [dict(zip(LOG_HEADERS, r)) for r in rows]

    def _tab(self, name, headers=None):
        import time
        import gspread
        if name in self._tabs:
            return self._tabs[name]
        # 不存在的工作表 5 分鐘內不再去問（例如還沒刪過案件時的「已刪除案件」）
        if headers is None and time.time() - self._missing.get(name, 0) < 300:
            return None
        try:
            ws = _retry_sheet(self.book.worksheet, name)
        except gspread.WorksheetNotFound:
            if headers is None:
                self._missing[name] = time.time()
                return None
            ws = _retry_sheet(self.book.add_worksheet, name, rows=500, cols=len(headers))
            _retry_sheet(ws.append_row, list(headers), value_input_option="RAW")
            self._missing.pop(name, None)
        self._tabs[name] = ws
        return ws

    def read_tab(self, name):
        ws = self._tab(name)
        if not ws:
            return []
        return self._cached(f"tab:{name}", self.TAB_TTL, lambda: _retry_sheet(ws.get_all_values))

    def append_tab_rows(self, name, headers, rows):
        ws = self._tab(name, headers)
        if rows:
            _retry_sheet(ws.append_rows, [list(r) for r in rows], value_input_option="RAW")
            self._drop(f"tab:{name}")

    def update_tab_cells(self, name, row_no, cells):
        from gspread.utils import rowcol_to_a1
        ws = self._tab(name)
        need = max(cells) + 1 if cells else 0
        if need > getattr(ws, "col_count", need):
            _retry_sheet(ws.add_cols, need - ws.col_count)          # 新欄位（例：核銷附件勾選）自動加欄
            if name == DETAIL_SHEET_NAME:
                cells = dict(cells)
                heads = {idx: DETAIL_HEADERS[idx] for idx in cells if idx < len(DETAIL_HEADERS)}
                _retry_sheet(ws.batch_update, [{"range": rowcol_to_a1(1, i + 1), "values": [[h]]} for i, h in heads.items()],
                             value_input_option="RAW")
        data = [{"range": rowcol_to_a1(row_no, idx + 1), "values": [[val]]} for idx, val in cells.items()]
        _retry_sheet(ws.batch_update, data, value_input_option="RAW")
        self._drop(f"tab:{name}")


def standard_header_row():
    row = [""] * N_COLS
    for _key, (idx, head, _stage) in FIELDS.items():
        row[idx] = head
    return row


# ---------------------------------------------------------------- 案件邏輯
@dataclass
class Case:
    row_no: int
    values: dict = field(default_factory=dict)

    def __getitem__(self, key):
        return self.values.get(key, "")

    @property
    def case_no(self):
        return self["case_no"]

    @property
    def status(self):
        return case_status(self)


def normalize_letter_back(value):
    """核准函是否回寄分隊：舊資料的「是、V、已寄」等都視為已回寄。"""
    v = _clean(value)
    if not v:
        return ""
    if any(k in v for k in ("未", "否", "尚", "沒")):
        return "尚未回寄"
    if "已" in v or v.upper() in ("是", "V", "TRUE", "Y", "YES", "有", "1"):
        return LETTER_BACK_DONE
    return v


def case_status(case):
    """由各階段欄位推出目前進度（不另存，避免與欄位不一致）。"""
    raw_settle = _clean(case["settle_status"])
    if raw_settle:
        if normalize_settle_status(raw_settle) == "已函發":
            return "已結案"
        return f"核銷：{raw_settle}"
    r = _clean(case["settle_first_result"])
    if r == "通過":
        return "核銷複審中"
    if r == SETTLE_SUBMITTED:
        return SETTLE_WAITING
    if r:
        return "核銷退回分隊修正" if "退回" in r else f"核銷初審：{r}"
    raw_approve = _clean(case["approve_status"])
    if raw_approve:
        approve = normalize_approve_status(raw_approve)
        if approve != NOT_GRANTED and normalize_letter_back(case["letter_back"]) == LETTER_BACK_DONE:
            return EXECUTING         # 核准函已回寄（有核准函就是已核准）：交回分隊辦活動、購置
        return approve
    fr = _clean(case["first_result"])
    if fr == SECOND_RETURNED:
        return SECOND_RETURNED_STATUS
    if fr and "退回" in fr:
        return "退回分隊修正"
    if _truthy(case["received"]):
        return "大隊複審中（已收件）" if battalion_led(case) else "業務科複審中（已收件）"
    if fr == "通過":
        return "待大隊收件" if battalion_led(case) else "待業務科收件"
    if fr:
        return "退回分隊修正" if "退回" in fr else fr
    return "待大隊初審"


def _bool_cols():
    return {FIELDS[k][0] for k in BOOL_FIELDS}


def row_has_data(row):
    """這一列是否真的有案件資料。勾選方塊（P、AE 欄）預先填了 FALSE，不算。"""
    skip = _bool_cols()
    return any(_clean(c) for i, c in enumerate(row) if i >= 1 and i not in skip)


def _truthy(v):
    return v is True or _clean(v).upper() in ("TRUE", "V", "是", "1")


def cr_pending(case):
    return pending_for(case)


def pending_for(case):
    """這件案子現在輪到誰：unit / battalion / section / None（已結案）。"""
    st = case_status(case)
    if st == "已結案":
        return None
    if st.startswith("退回") or st in ("核銷退回分隊修正", EXECUTING):
        return ROLE_UNIT
    if st in ("待大隊初審", SETTLE_WAITING, SECOND_RETURNED_STATUS):
        return ROLE_BATTALION
    if battalion_led(case):
        return ROLE_BATTALION
    return ROLE_SECTION


class RegistryError(Exception):
    """給使用者看的錯誤訊息（驗證失敗、沒權限、順序不對）。"""


class CaseRegistry:
    _lock = threading.Lock()

    def __init__(self, store, today=None):
        self.store = store
        self._today = today

    # ---- 讀取
    def check_layout(self):
        """核對標題列；回傳錯誤訊息清單（空表示沒問題）。"""
        rows = self.store.read_all()
        if len(rows) < HEADER_ROWS:
            return ["試算表沒有標題列（需要兩列標題）"]
        head = rows[HEADER_ROWS - 1]
        group = rows[0]   # 備註、審查無缺失、簡寫缺失三欄的標題是第 1、2 列合併，文字在第 1 列
        problems = []
        for key, (idx, expect, _stage) in FIELDS.items():
            cell = head[idx] if idx < len(head) else ""
            if not _norm_header(cell) and idx < len(group):
                cell = group[idx]
            actual = _norm_header(cell)
            if not actual.startswith(_norm_header(expect)):
                where = _col_letter(idx)
                problems.append(f"{where} 欄標題應為「{expect}」，目前是「{actual or '（空白）'}」")
        return problems

    def cases(self):
        rows = self.store.read_all()
        out = []
        for i, row in enumerate(rows[HEADER_ROWS:], start=HEADER_ROWS + 1):
            if not row_has_data(row):
                continue
            vals = {k: (row[idx] if idx < len(row) else "") for k, (idx, _h, _s) in FIELDS.items()}
            out.append(Case(i, vals))
        return out

    def get(self, case_no):
        for c in self.cases():
            if c.case_no == case_no:
                return c
        return None

    # ---- 刪除（管理者限定）：整列先備份到「已刪除案件」工作表，再清空主表該列
    def deleted_records(self):
        rows = self.store.read_tab(DELETED_SHEET_NAME)
        return [dict(zip(rows[0], r)) for r in rows[1:]] if rows else []

    def deleted_case_nos(self):
        return {_clean(r.get("案件編號")) for r in self.deleted_records() if _clean(r.get("案件編號"))}

    def delete_cases(self, account, case_nos, reason):
        """管理者刪除案件（例如測試案件）。回傳實際刪除的案號。
        整列原始資料備份到「已刪除案件」工作表（可人工還原）；案號不會再被新案件使用。"""
        if account is None or not getattr(account, "is_admin", False):
            raise RegistryError("只有管理者（民力運用及訓練科）可以刪除案件")
        reason = _clean(reason)
        if not reason:
            raise RegistryError("請填寫刪除原因")
        wanted = [_clean(n) for n in case_nos if _clean(n)]
        if not wanted:
            raise RegistryError("請選擇要刪除的案件")
        by_no = {c.case_no: c for c in self.cases()}
        missing = [n for n in wanted if n not in by_no]
        if missing:
            raise RegistryError("找不到案件：" + "、".join(missing))
        heads = standard_header_row()
        rows = self.store.read_all()
        skip = _bool_cols()
        stamp = now_text()
        backup, clear, logs = [], {}, []
        for no in wanted:
            case = by_no[no]
            raw = list(rows[case.row_no - 1]) if case.row_no - 1 < len(rows) else []
            raw += [""] * (N_COLS - len(raw))
            backup.append([stamp, account.login, reason, no] + raw[:N_COLS])
            # A 欄不是系統欄位（試算表可能放了公式），不清
            clear[case.row_no] = {i: ("FALSE" if i in skip else "") for i in range(1, N_COLS)}
            logs.append([stamp, no, account.login, ROLE_LABELS[account.role], "刪除案件",
                         f"計畫名稱：{case['plan_name']}；刪除案件：{reason}", "管理者刪除"])
        # 先備份、再清空：備份失敗就不會清掉資料。全部合併成三次寫入，避免超過試算表每分鐘上限
        self.store.append_tab_rows(DELETED_SHEET_NAME, DELETED_HEADERS + [h or f"欄{i + 1}" for i, h in enumerate(heads)], backup)
        if hasattr(self.store, "write_rows"):
            self.store.write_rows(clear)
        else:                                   # 保險：舊版儲存物件沒有一次寫入，就逐列寫
            for row_no, cells in clear.items():
                self.store.write_cells(row_no, cells)
        try:
            if hasattr(self.store, "append_logs"):
                self.store.append_logs(logs)
            else:
                for r in logs:
                    self.store.append_log(r)
        except Exception:
            self.log_failed = True
        done = list(wanted)
        return done

    # ---- 編號
    def next_case_no(self, battalion, year=None, cases=None):
        code = BATTALION_CODES.get(battalion)
        if not code:
            raise RegistryError(f"不認得的大隊：{battalion}")
        yy = f"{year or roc_year(self._today):03d}"
        seq = 0
        used = [c.case_no for c in (cases if cases is not None else self.cases())]
        try:
            used += list(self.deleted_case_nos())     # 已刪除的案號不再使用，避免紙本上的舊案號對到別的案件
        except Exception:
            pass
        for no in used:
            m = CASE_NO_RE.match(no)
            if m and m.group(1) == yy and m.group(2) == code:
                seq = max(seq, int(m.group(3)))
        return f"{yy}-{code}-{seq + 1:04d}"

    # ---- 權限
    def can_edit(self, account, stage, case=None, ignore_lock=False):
        if account is None or account.role not in ROLE_LABELS:
            return False
        admin = bool(getattr(account, "is_admin", False))
        locked = stage_is_locked(case, stage)
        if case is not None and stage in ("second_review", "reply") and not ignore_lock \
                and _clean(case["first_result"]) == SECOND_RETURNED:
            return False        # 複審退回大隊中：等大隊處理完，③④ 暫時不能改
        role_ok = account.role in STAGE_ROLES.get(stage, ())
        if account.role == ROLE_BATTALION and stage in DEPT_STAGES and battalion_led(case):
            role_ok = True      # 大隊主辦的案件：③④⑥與缺失登記由大隊辦理
        if admin and (stage == "first_review" or locked):
            role_ok = True
        if not role_ok:
            return False
        if account.role in (ROLE_UNIT, ROLE_BATTALION) and case is not None:
            if account.battalion and case["battalion"] != account.battalion:
                return False
            if account.role == ROLE_UNIT and account.unit and case["unit"] != account.unit:
                return False
        if locked and not admin and not ignore_lock:
            return False
        if case is not None and not self.can_view(account, case):
            # 清單上看不到其他科室已收的案；管理者仍可用案件編號開啟，但只限初審覆核或修改已鎖定階段
            if not (admin and (stage == "first_review" or locked)):
                return False
        return True

    def can_view(self, account, case):
        """分隊只看自己的；大隊只看自己大隊的；科室：案件還沒有承辦科室時都看得到（可接案），
        接案之後只有承辦科室看得到。"""
        if account.role == ROLE_UNIT:
            return case["unit"] == account.unit and case["battalion"] == account.battalion
        if account.role == ROLE_BATTALION:
            return case["battalion"] == account.battalion
        if account.role == ROLE_TEAM:
            return in_team_stage(case)
        dept = _clean(case["section_dept"])
        return not dept or dept == account.unit

    def visible_cases(self, account, cases=None):
        return [c for c in (cases if cases is not None else self.cases()) if self.can_view(account, c)]

    def is_mine(self, account, case):
        """這件案子現在是否輪到這個帳號處理（用於「輪到我處理」）。"""
        if account.role == ROLE_TEAM:
            return False
        if cr_pending(case) != account.role:
            return False
        if account.role in (ROLE_SECTION, ROLE_BATTALION):
            return self.can_view(account, case)
        return self.can_edit(account, "submit", case)

    def action_cases(self, account, cases=None):
        """輪到這個帳號處理的案件。傳入 cases 就不再讀表。"""
        return [c for c in self.visible_cases(account, cases) if self.is_mine(account, c)]

    def visible_log(self, account, limit=300):
        """這個帳號看得到的異動紀錄：自己看得到的案件，以及自己的、沒有案件編號的事件。
        民力訓練科另外看得到所有沒有案件編號的事件（例如密碼重設）。"""
        seen = {c.case_no for c in self.visible_cases(account)}
        out = []
        for row in self.store.read_log(limit):
            case_no = row.get("案件編號") or ""
            if case_no in seen or (not case_no and (account.is_admin or row.get("帳號") == account.login)):
                out.append(row)
        return out

    def latest_return_reason(self, case_no, limit=500):
        """最近一次退回原因。原因只寫在異動紀錄，不寫進案件主表。"""
        for row in reversed(self.store.read_log(limit)):
            if (row.get("案件編號") or "") != case_no:
                continue
            match = re.search(r"退回原因：([^；]*)", row.get("異動內容") or "")
            if match and _clean(match.group(1)):
                return _clean(match.group(1))
        return ""

    # ---- 登錄
    def validate_submission(self, data):
        errs = []
        for key, label in (("battalion", "所屬大隊"), ("unit", "承辦單位"), ("officer", "承辦人"),
                           ("purpose", "經費用途"), ("plan_name", "計畫名稱"),
                           ("source_detail", "補助款來源細項")):
            if not _clean(data.get(key)):
                errs.append(f"請填寫「{label}」")
        if _clean(data.get("battalion")) and data["battalion"] not in BATTALION_CODES:
            errs.append("所屬大隊不在清單內")
        if _clean(data.get("purpose")) and data["purpose"] not in PURPOSES:
            errs.append("經費用途請選設備費或活動費")
        total, applied = to_int(data.get("total")), to_int(data.get("applied"))
        if applied <= 0:
            errs.append("爭取經費要大於 0")
        if total <= 0:
            errs.append("計畫總經費概算要大於 0")
        elif applied > total:
            errs.append("爭取經費不能大於計畫總經費")
        ds, de = _clean(data.get("date_start")), _clean(data.get("date_end"))
        if data.get("purpose") == "活動費":
            if not ds or not de:
                errs.append("活動費案件要填活動日期（始、末）")
        if ds and de:
            a, b = _parse_date(ds), _parse_date(de)
            if a and b and b < a:
                errs.append("活動日期（末）不能早於（始）")
        return errs

    def submit(self, account, data, source="手動填寫", detail=None):
        if not self.can_edit(account, "submit"):
            raise RegistryError("這個帳號不能登錄案件")
        _require_password_changed(account)
        data = dict(data)
        if detail is None:
            detail = data.pop("_detail", None)
        else:
            data.pop("_detail", None)
        if account.role == ROLE_UNIT:      # 分隊只能登錄自己單位
            data["battalion"] = account.battalion or data.get("battalion")
            data["unit"] = account.unit or data.get("unit")
        elif account.role == ROLE_BATTALION:
            if not account.battalion:
                raise RegistryError("這個大隊帳號沒有所屬大隊，無法登錄")
            data["battalion"] = account.battalion
            home = known_unit_battalion(data.get("unit"))
            if home and home != account.battalion:
                raise RegistryError("承辦單位不屬於您的大隊，不能代其他大隊的分隊登錄")
        errs = self.validate_submission(data)
        lead = _clean(data.get("section_dept"))
        if lead and lead not in SECTION_DEPTS and lead != data.get("battalion"):
            errs.append("主辦單位只能選科室，或案件所屬的大隊")
        if errs:
            raise RegistryError("；".join(errs))
        problems = self.check_layout()
        if problems:
            raise RegistryError("試算表欄位與預期不一致，已停止寫入：" + "；".join(problems[:3]))
        with self._lock:
            cases = self.cases()
            same = [c for c in cases if c["battalion"] == data["battalion"] and c["unit"] == data["unit"]
                    and re.sub(r"\s+", "", c["plan_name"]) == re.sub(r"\s+", "", _clean(data["plan_name"]))]
            if same:
                raise RegistryError(f"已有相同計畫名稱的案件（{same[0].case_no}），請勿重複登錄；"
                                    "若被退回請到「處理案件」修正後重新送審。")
            year = plan_year(data, self._today)
            case_no = self.next_case_no(data["battalion"], year=year, cases=cases)
            vals = {
                "timestamp": now_text(), "battalion": data["battalion"], "unit": data["unit"],
                "officer": data["officer"], "purpose": data["purpose"], "plan_name": data["plan_name"],
                "date_start": date_text(data.get("date_start")), "date_end": date_text(data.get("date_end")),
                "total": to_int(data.get("total")), "applied": to_int(data.get("applied")),
                "source_kind": _clean(data.get("source_kind")), "source_detail": data["source_detail"],
                "section_dept": lead,
                "case_no": case_no,
            }
            rows = self.store.read_all()
            row_no = next((i for i, r in enumerate(rows[HEADER_ROWS:], start=HEADER_ROWS + 1)
                           if not row_has_data(r)), len(rows) + 1)
            # 只寫有值的格子，不動預先放好的勾選方塊
            self.store.write_cells(row_no, {FIELDS[k][0]: v for k, v in vals.items() if _clean(v) != ""})
            written = self.store.read_all()
            mine = written[row_no - 1] if len(written) >= row_no else []
            if (mine[FIELDS["case_no"][0]] if len(mine) > FIELDS["case_no"][0] else "") != case_no:
                raise RegistryError("寫入後核對不到剛登錄的案件，請重新整理確認是否已登錄，不要重複送出。")
            # 同時間兩人登錄時，確認自己的編號沒有被別人佔用
            dupes = [c for c in self.cases() if c.case_no == case_no]
            if len(dupes) > 1:
                case_no = self.next_case_no(data["battalion"], year=year,
                                            cases=[c for c in self.cases() if c.row_no != row_no])
                self.store.write_cells(row_no, {FIELDS["case_no"][0]: case_no})
        self._log(account, case_no, "submit", {k: vals[k] for k in ("plan_name", "applied", "section_dept") if vals[k]}, source)
        if detail:
            self.save_submission_detail(case_no, detail)
        return case_no

    def save_submission_detail(self, case_no, detail):
        """項目明細、附件、聯絡人、備註寫到「案件內容」，不改案件主表欄位。"""
        row = [
            case_no,
            _clean(detail.get("contact")),
            encode_items(detail.get("items")),
            "\n".join(_clean(x) for x in (detail.get("attachments") or []) if _clean(x)),
            _clean(detail.get("note")),
            now_text(),
            _clean(detail.get("headcount")),
            _clean(detail.get("review_checks")),
            detail.get("snapshot") or "",         # 定稿時的完整計畫內容（JSON），核銷時重新產出計畫書與概算表
        ]
        try:
            rows = self.store.read_tab(DETAIL_SHEET_NAME)
            if not rows:
                self.store.append_tab_rows(DETAIL_SHEET_NAME, DETAIL_HEADERS, [row])
                return
            for i, existing in enumerate(rows[1:], start=2):
                if existing and _clean(existing[0]) == case_no:
                    self.store.update_tab_cells(DETAIL_SHEET_NAME, i, {j: row[j] for j in range(len(row))})
                    return
            self.store.append_tab_rows(DETAIL_SHEET_NAME, DETAIL_HEADERS, [row])
        except Exception:
            self.detail_failed = True

    def submission_detail(self, case_no):
        try:
            rows = self.store.read_tab(DETAIL_SHEET_NAME)
        except Exception:
            return None
        for existing in rows[1:]:
            if not existing or _clean(existing[0]) != case_no:
                continue
            pad = list(existing) + [""] * len(DETAIL_HEADERS)
            return {
                "stored": True,
                "contact": _clean(pad[1]),
                "items": decode_items(pad[2]),
                "attachments": [x for x in _clean(pad[3]).splitlines() if x.strip()],
                "note": _clean(pad[4]),
                "headcount": _clean(pad[6]) if len(pad) > 6 else "",
                "review_checks": [x for x in _clean(pad[7]).splitlines() if x.strip()] if len(pad) > 7 else [],
                "snapshot": pad[8] if len(pad) > 8 else "",
                "settle_checks": decode_settle_checks(pad[9]) if len(pad) > 9 else [],
            }
        return None

    def submitted_by_generator(self, case_no):
        for row in reversed(self.store.read_log(500)):
            if (row.get("案件編號") or "") != case_no:
                continue
            if row.get("階段") == STAGE_LABELS["submit"] and "計畫產生器" in (row.get("來源") or ""):
                return True
        return False

    def save_settle_checks(self, case_no, rows):
        """分隊送核銷時的附件自我檢查：[(項目, 是否勾選)] 存在「案件內容」的「核銷附件勾選」欄。"""
        text = encode_settle_checks(rows)
        try:
            all_rows = self.store.read_tab(DETAIL_SHEET_NAME)
            for i, existing in enumerate(all_rows[1:], start=2):
                if existing and _clean(existing[0]) == case_no:
                    self.store.update_tab_cells(DETAIL_SHEET_NAME, i, {5: now_text(), 9: text})
                    return
            blank = [""] * len(DETAIL_HEADERS)
            blank[0], blank[5], blank[9] = case_no, now_text(), text
            self.store.append_tab_rows(DETAIL_SHEET_NAME, DETAIL_HEADERS, [blank])
        except Exception:
            self.detail_failed = True

    def save_review_checks(self, case_no, checked):
        text = "\n".join(_clean(x) for x in (checked or []) if _clean(x))
        try:
            rows = self.store.read_tab(DETAIL_SHEET_NAME)
            if not rows:
                blank = [""] * len(DETAIL_HEADERS)
                blank[0], blank[5], blank[7] = case_no, now_text(), text
                self.store.append_tab_rows(DETAIL_SHEET_NAME, DETAIL_HEADERS, [blank])
                return
            for i, existing in enumerate(rows[1:], start=2):
                if existing and _clean(existing[0]) == case_no:
                    self.store.update_tab_cells(DETAIL_SHEET_NAME, i, {5: now_text(), 7: text})
                    return
            blank = [""] * len(DETAIL_HEADERS)
            blank[0], blank[5], blank[7] = case_no, now_text(), text
            self.store.append_tab_rows(DETAIL_SHEET_NAME, DETAIL_HEADERS, [blank])
        except Exception:
            self.detail_failed = True

    detail_failed = False

    # ---- 各階段更新
    def update_stage(self, account, case_no, stage, changes, return_reason=None):
        case = self.get(case_no)
        if case is None:
            raise RegistryError(f"找不到案件 {case_no}")
        if stage == "submit":
            raise RegistryError("登錄資料請用修改功能")
        changes = dict(changes or {})
        if return_reason is None and "return_reason" in changes:
            return_reason = changes.pop("return_reason")
        else:
            changes.pop("return_reason", None)
        review_checks = changes.pop("review_checks", None)
        if isinstance(review_checks, str):
            review_checks = [x for x in review_checks.splitlines() if x.strip()]
        admin = bool(getattr(account, "is_admin", False))
        if stage_is_locked(case, stage) and not admin:
            raise RegistryError(
                f"「{STAGE_LABELS.get(stage, stage)}」已鎖定，因為後面的階段已經開始。"
                "只有民力訓練科可以修改，且會記入異動紀錄。")
        if not self.can_edit(account, stage, case):
            if stage == "first_review":
                raise RegistryError("大隊初審只能由該案件所屬大隊辦理。民力訓練科代為覆核時會記入異動紀錄。")
            raise RegistryError(f"您的帳號（{ROLE_LABELS[account.role]}）不能編輯「{STAGE_LABELS.get(stage, stage)}」，或這不是您所屬的案件")
        _require_password_changed(account)
        pre = STAGE_PREREQ.get(stage)
        if pre:
            field_key, need = pre
            if need is True:
                have = _truthy(case[field_key])
            elif field_key == "approve_status":
                have = normalize_approve_status(case[field_key])
                if have != NOT_GRANTED and normalize_letter_back(case["letter_back"]) == LETTER_BACK_DONE:
                    have = APPROVED          # 核准函已回寄，視同已核准
            else:
                have = _clean(case[field_key])
            if have != need:
                raise RegistryError(f"「{STAGE_LABELS[stage]}」要等前一階段完成（目前狀態：{case.status}）")
        allowed = {k for k, (_i, _h, s) in FIELDS.items() if s == stage}
        bad = set(changes) - allowed
        if bad:
            raise RegistryError("欄位不屬於這個階段：" + "、".join(sorted(bad)))
        dept_new = _clean(changes.get("section_dept"))
        if dept_new and dept_new not in lead_choices(case):
            raise RegistryError("承辦單位只能選科室，或案件所屬的大隊")
        clean = {}
        for k, v in changes.items():
            if k in BOOL_FIELDS:
                v = "TRUE" if _truthy(v) else "FALSE"
            clean[k] = _clean(v)
        if "approve_status" in clean:
            clean["approve_status"] = _coerce_progress(
                clean["approve_status"], case["approve_status"], APPROVE_STATUS_CHOICES,
                normalize_approve_status, "核准進度")
        if "approve_no" in clean:
            bad = [a for a, v in parse_agency_approvals(clean["approve_no"]).items()
                   if v["letter"] and v["status"] != APPROVED]
            if bad:
                raise RegistryError("「" + "、".join(bad) + "」還沒選「補捐單位已核准」，不能登記核准函已轉交分隊")
        if "letter_back" in clean:
            clean["letter_back"] = normalize_letter_back(clean["letter_back"])
            if clean["letter_back"] == LETTER_BACK_DONE:
                per = parse_agency_approvals(clean.get("approve_no", case["approve_no"]))
                waiting = [a for a, v in per.items() if v["status"] not in (APPROVED, NOT_GRANTED)]
                if waiting:
                    raise RegistryError("還有機關尚未核准（" + "、".join(waiting) + "），核准函要等各機關都有結果再選「已回寄」")
                approve_now = clean.get("approve_status", normalize_approve_status(case["approve_status"]))
                if approve_now == NOT_GRANTED:
                    raise RegistryError("核准進度是「未獲補助」，不能選核准函「已回寄」")
                if approve_now != APPROVED:
                    clean["approve_status"] = APPROVED     # 核准函都回寄了，核准進度一併改成「補捐單位已核准」
        if stage == "first_review" and not clean.get("first_result") \
                and _clean(case["first_result"]) == SECOND_RETURNED:
            clean["first_result"] = SECOND_RETURNED          # 大隊只改其他欄位時，保留「複審退回」
        if stage == "settle_first" and not clean.get("settle_first_result") \
                and _clean(case["settle_first_result"]) == SETTLE_SUBMITTED:
            clean["settle_first_result"] = SETTLE_SUBMITTED      # 大隊只改其他欄位時，不要把「分隊已送核銷」清掉
        if "settle_status" in clean:
            clean["settle_status"] = _coerce_progress(
                clean["settle_status"], case["settle_status"], SETTLE_STATUS_CHOICES,
                normalize_settle_status, "核銷進度")
        reason = ""
        if stage == "first_review" or stage == "settle_first":
            res_key = "first_result" if stage == "first_review" else "settle_first_result"
            by_key = "first_by" if stage == "first_review" else "settle_first_by"
            if clean.get(res_key) not in FIRST_REVIEW_RESULTS + ["", SETTLE_SUBMITTED, SECOND_RETURNED]:
                raise RegistryError("審核結果只能是「通過」或「退回分隊修正」")
            if clean.get(res_key) and not clean.get(by_key):
                clean[by_key] = account.label
            if "退回" in (clean.get(res_key) or "") and clean.get(res_key) != SECOND_RETURNED:
                reason = _clean(return_reason).replace("；", "、").replace(";", "、")
                if not reason:
                    raise RegistryError("退回分隊修正時必須填寫退回原因")
        if stage == "first_review" and clean.get("first_result") == "通過":
            manual = not self.submitted_by_generator(case_no)
            missing = [label for key, label in review_items(manual) if key not in set(review_checks or [])]
            if missing:
                raise RegistryError("尚有未勾選項目，請改選「退回分隊修正」並填寫原因：" + "、".join(missing))
        if stage == "first_review" and review_checks is not None:
            self.save_review_checks(case_no, review_checks)
        if stage == "second_review" and clean.get("received") == "TRUE":
            if not clean.get("received_at"):
                clean["received_at"] = now_text()
            if not clean.get("section_dept") and account.role == ROLE_SECTION and account.unit:
                clean["section_dept"] = account.unit      # 科室收件：承辦單位寫自己（大隊主辦的案件不動）
        before = {k: case[k] for k in clean}
        diff = {k: v for k, v in clean.items() if _clean(before[k]) != v}
        log_changes = {k: f"{_clean(before[k])} → {v}" for k, v in diff.items()}
        if reason:
            log_changes["return_reason"] = reason
        if stage == "first_review" and review_checks is not None:
            labels = dict(review_items(True))
            log_changes["review_checks"] = "、".join(labels.get(k, k) for k in review_checks) or "（未勾）"
        if not log_changes:
            return {}
        if diff:
            problems = self.check_layout()
            if problems:
                raise RegistryError("試算表欄位與預期不一致，已停止寫入：" + "；".join(problems[:3]))
            with self._lock:
                self.store.write_cells(case.row_no, {FIELDS[k][0]: v for k, v in diff.items()})
        source = "管理者覆核" if _admin_override(account, stage, case) else ""
        self._log(account, case_no, stage, log_changes, source)
        return diff or {"return_reason": reason}

    def resubmit(self, account, case_no, data):
        """被退回的案件由分隊修正登錄欄位，並清除初審結果讓大隊重審。"""
        case = self.get(case_no)
        if case is None:
            raise RegistryError(f"找不到案件 {case_no}")
        if not self.can_edit(account, "submit", case):
            raise RegistryError("這不是您的案件")
        _require_password_changed(account)
        if not case_status(case).startswith("退回") and account.role == ROLE_UNIT:
            raise RegistryError("只有初審被退回的案件可以修改登錄內容")
        merged = {k: case[k] for k in FIELDS if FIELDS[k][2] == "submit"}
        merged.update({k: v for k, v in data.items() if k in merged})
        errs = self.validate_submission(merged)
        if errs:
            raise RegistryError("；".join(errs))
        cells, diff = {}, {}
        for k in ("officer", "purpose", "plan_name", "date_start", "date_end", "total", "applied",
                  "source_kind", "source_detail"):
            new = date_text(merged[k]) if k.startswith("date") else (to_int(merged[k]) if k in ("total", "applied") else _clean(merged[k]))
            if _clean(case[k]) != _clean(new):
                cells[FIELDS[k][0]] = new
                diff[k] = f"{_clean(case[k])} → {new}"
        if case_status(case).startswith("退回"):
            for k in ("first_result", "first_by"):
                cells[FIELDS[k][0]] = ""
            diff["first_result"] = f"{_clean(case['first_result'])} → （重送大隊初審）"
            if _truthy(case["received"]):          # 複審退回後再退分隊：重送要重新收件
                cells[FIELDS["received"][0]] = "FALSE"
                cells[FIELDS["received_at"][0]] = ""
                diff["received"] = "已收件 → （重送後重新收件）"
        if not cells:
            return {}
        with self._lock:
            self.store.write_cells(case.row_no, cells)
        self._log(account, case_no, "submit", diff, "分隊修正")
        return diff

    # ---- 複審退回大隊
    def return_to_battalion(self, account, case_no, reason):
        """複審單位（科室）收件後、函文前發現問題，退回大隊初審。大隊看得到原因，再決定通過或退回分隊補件。"""
        case = self.get(case_no)
        if case is None:
            raise RegistryError(f"找不到案件 {case_no}")
        if not self.can_edit(account, "second_review", case):
            raise RegistryError("只有承辦單位可以退回大隊")
        if battalion_led(case):
            raise RegistryError("大隊主辦的案件由大隊自行處理，不必退回大隊")
        if not _truthy(case["received"]):
            raise RegistryError("要先收件，審核後發現問題才能退回大隊")
        if _clean(case["approve_status"]):
            raise RegistryError("已經函文（選了「本局已函文」等進度），不能再退回大隊")
        reason = _clean(reason).replace("；", "、").replace(";", "、")
        if not reason:
            raise RegistryError("請填寫退回原因，大隊才知道問題在哪裡")
        _require_password_changed(account)
        with self._lock:
            self.store.write_cells(case.row_no, {FIELDS["first_result"][0]: SECOND_RETURNED})
        changes = {"first_result": f"{_clean(case['first_result'])} → {SECOND_RETURNED}", "return_reason": reason}
        self._log(account, case_no, "second_review", changes, "複審退回")
        return changes

    # ---- 分隊執行計畫、送核銷
    def submit_settlement(self, account, case_no, note=""):
        """分隊辦完活動（或購置完成）、核銷資料送大隊後，通知大隊做核銷初審。核銷被退回時修正後再送一次。"""
        case = self.get(case_no)
        if case is None:
            raise RegistryError(f"找不到案件 {case_no}")
        if account.role != ROLE_UNIT or not self.can_view(account, case):
            raise RegistryError("只有申請的分隊可以送核銷")
        _require_password_changed(account)
        st_ = case_status(case)
        if st_ not in (EXECUTING, "核銷退回分隊修正"):
            raise RegistryError("補捐單位核准、核准函回寄分隊之後才能送核銷" if st_ != SETTLE_WAITING else "已經送核銷，等大隊核銷初審")
        before = _clean(case["settle_first_result"])
        with self._lock:
            self.store.write_cells(case.row_no, {FIELDS["settle_first_result"][0]: SETTLE_SUBMITTED,
                                                 FIELDS["settle_first_by"][0]: ""})
        changes = {"settle_first_result": f"{before} → {SETTLE_SUBMITTED}"}
        if _clean(note):
            changes["note"] = _clean(note)
        self._log(account, case_no, "settle_first", changes, "分隊送核銷")
        return changes

    # ---- 補捐小組
    def team_records(self):
        """{案件編號: {"status", "note", "by", "time"}}。讀不到工作表時回傳空字典。"""
        out = {}
        try:
            rows = self.store.read_tab(TEAM_SHEET_NAME)
        except Exception:
            return out
        for r in rows[1:]:
            r = list(r) + [""] * (len(TEAM_HEADERS) - len(r))
            no = _clean(r[0])
            if no:
                out[no] = {"status": _clean(r[1]), "note": _clean(r[2]), "by": _clean(r[3]), "time": _clean(r[4])}
        return out

    def set_team_status(self, account, case_no, status, note=""):
        """補捐小組（或民力訓練科）登記處理進度與說明。只記狀態，不改案件主表與流程。"""
        if account is None or not (account.role == ROLE_TEAM or getattr(account, "is_admin", False)):
            raise RegistryError("只有補捐小組可以登記處理進度")
        _require_password_changed(account)
        case = self.get(case_no)
        if case is None:
            raise RegistryError(f"找不到案件 {case_no}")
        if not in_team_stage(case):
            raise RegistryError("這件案子業務科還沒函文給補捐單位，還不能登記補捐小組處理進度")
        status = _clean(status)
        if status not in TEAM_STATUS_CHOICES:
            raise RegistryError("處理進度請從清單選擇（" + "、".join(x for x in TEAM_STATUS_CHOICES if x) + "）")
        note = _clean(note)
        old = self.team_records().get(case_no, {})
        if old.get("status", "") == status and old.get("note", "") == note:
            return False
        row = [case_no, status, note, account.login, now_text()]
        rows = self.store.read_tab(TEAM_SHEET_NAME)
        for i, existing in enumerate(rows[1:], start=2):
            if existing and _clean(existing[0]) == case_no:
                self.store.update_tab_cells(TEAM_SHEET_NAME, i, {j: row[j] for j in range(len(row))})
                break
        else:
            self.store.append_tab_rows(TEAM_SHEET_NAME, TEAM_HEADERS, [row])
        parts = []
        if old.get("status", "") != status:
            parts.append(f"處理進度：{old.get('status', '')} → {status}")
        if old.get("note", "") != note:
            parts.append(f"說明：{old.get('note', '')} → {note}")
        try:
            self.store.append_log([now_text(), case_no, account.login, ROLE_LABELS[account.role],
                                   TEAM_STAGE_LABEL, "；".join(parts), ""])
        except Exception:
            self.log_failed = True
        return True

    # ---- 紀錄
    def log_event(self, account, stage, text, source=""):
        """沒有案件編號的事件（例如登錄失敗）。寫不進去不影響主流程，但會在畫面提醒。"""
        try:
            self.store.append_log([now_text(), "", account.login, ROLE_LABELS[account.role], stage, text, source])
        except Exception:
            self.log_failed = True

    def _log(self, account, case_no, stage, changes, source=""):
        try:
            self.store.append_log([now_text(), case_no, account.login, ROLE_LABELS[account.role],
                                   STAGE_LABELS.get(stage, stage),
                                   "；".join(f"{FIELD_LABELS.get(k, k)}：{v}" for k, v in changes.items()), source])
        except Exception:
            # 紀錄寫入失敗不影響主流程，但不能悄悄吞掉：留在這個物件上讓畫面提醒
            self.log_failed = True

    log_failed = False


def _parse_date(text):
    m = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$", _clean(text))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _col_letter(idx):
    s, n = "", idx + 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


# ---------------------------------------------------------------- 產生器 → 登錄單
def draft_from_plan(ctx, officer=""):
    """把計畫產生器的 PlanContext 轉成登錄單草稿（dict，鍵同 FIELDS）。

    對應規則（尚待與業務科確認的標註在下面）：
      經費用途：設備類 → 設備費；其餘 → 活動費
      補助款來源：有議員 → 議員；只有代表 → 公所；兩者皆有 → 議員、公所
      來源細項：議員姓名＋「議員」、公所名稱，用「、」分開（與現行表單習慣一致）
    """
    from plan_generator import format_councilors, _township_name, lead_unit, agency_name, is_township_source  # 避免循環匯入
    kinds = []
    for s in ctx.sources or [{"kind": "councilor"}]:
        if s["kind"] == "councilor":
            k = "議員"
        elif s["kind"] == "direct" and not is_township_source(s):
            k = "議會" if agency_name(s).endswith("議會") else "縣府"
        else:
            k = "公所"
        if k not in kinds:
            kinds.append(k)
    kind_text = "、".join(kinds)
    names = []
    for s in ctx.sources or []:
        if s["kind"] == "rep":
            names.append(_township_name(s))
        elif s["kind"] == "direct":
            names.append(agency_name(s))
        else:
            names.append(format_councilors(s["names"]))
    if not ctx.sources and ctx.councilors:
        names.append(format_councilors(ctx.councilors))
    detail = "、".join(dict.fromkeys(n for n in names if n))
    return {
        "unit": ctx.unit.strip(),
        "officer": officer,
        "purpose": "設備費" if ctx.plan_type == "equipment" else "活動費",
        "plan_name": ctx.title2,   # 與補捐單申請補助案件名稱一致
        "date_start": ctx.start if ctx.plan_type != "equipment" else "",
        "date_end": ctx.end if ctx.plan_type != "equipment" else "",
        "total": int(round(ctx.total)),
        "applied": int(round(ctx.subsidy)),
        "source_kind": kind_text,
        "source_detail": detail,
        "section_dept": lead_unit(ctx),
        "year": ctx.year,
    }


def plan_detail(ctx, officer=""):
    """產生器裡審核人需要看、但案件主表沒有欄位可放的內容。"""
    from plan_generator import submission_attachments
    items = []
    for it in getattr(ctx, "items", None) or []:
        items.append({
            "name": it.get("name", ""),
            "qty": it.get("qty", ""),
            "unit": it.get("unit", ""),
            "price": it.get("price", ""),
            "total": it.get("total", ""),
            "remark": it.get("remark") or it.get("use") or "",
        })
    return {
        "contact": _clean(getattr(ctx, "contact", "")) or _clean(officer),
        "items": items,
        "attachments": list(submission_attachments(ctx)),
        "note": _clean(getattr(ctx, "background", "")),
        "headcount": _clean(getattr(ctx, "headcount", "")),
        "snapshot": _snapshot(ctx),
    }


def _snapshot(ctx):
    try:
        import settlement
        return settlement.snapshot_from_ctx(ctx)
    except Exception:
        return ""


# ---------------------------------------------------------------- 統計
STAT_STAGES = ("初審階段", "複審階段", "待補捐單位核准", "已核准、分隊執行中", "核銷階段", "已結案", "未獲補助")
STAT_SOURCES = ("議員", "代表", "縣府", "議會", "公所")


def case_year(case):
    """案件所屬年度：取案號開頭（例：116-台-0001 → 116）；沒有案號時看計畫名稱的「○○○年度」。"""
    m = CASE_NO_RE.match(_clean(case.case_no))
    if m:
        return int(m.group(1))
    m = re.search(r"(\d{3})年度", _clean(case["plan_name"]))
    return int(m.group(1)) if m else 0


def stat_stage(case):
    """把細的案件狀態歸成 7 個統計階段。"""
    s = case.status
    if s == "已結案":
        return "已結案"
    if s == NOT_GRANTED:
        return "未獲補助"
    if s.startswith("核銷") or s == SETTLE_WAITING:
        return "核銷階段"
    if s in (APPROVED, EXECUTING):
        return "已核准、分隊執行中"
    if s in (SENT_TO_COUNTY, APPROVE_REVIEWING):
        return "待補捐單位核准"
    if "複審" in s or "收件" in s:
        return "初審階段" if s == SECOND_RETURNED_STATUS else "複審階段"
    return "初審階段"         # 待大隊初審、退回分隊修正


def stat_sources(case):
    """補助來源歸類（一案可有多個來源）：議員、代表（建議款）；縣府、議會、公所（直接補助）。
    「補助款來源」欄寫議員／縣府／議會／公所；公所底下有代表建議的，由來源細項的「代表」字樣分出來。"""
    kind = _clean(case["source_kind"])
    detail = _clean(case["source_detail"])
    found = [k for k in ("議員", "代表", "縣府", "議會", "公所") if k in kind]
    if not found:
        found = [k for k in ("議員", "代表", "縣府", "議會", "公所") if k in detail]
    if "公所" in found and "代表" in detail:
        if "代表" not in found:
            found.insert(found.index("公所"), "代表")
        if "公所" not in detail:
            found.remove("公所")      # 只有代表建議款，沒有公所直接補助
    return found or ["其他"]


def case_stats(cases, year=None):
    """統計：依年度篩選後，算總計、依大隊、依補助來源、依階段的件數與金額（申請、核准、核銷）。"""
    rows = [c for c in cases if year is None or case_year(c) == year]

    def money(c):
        return to_int(c["applied"]), to_int(c["approve_amount"]), to_int(c["settle_amount"])

    def add(bucket, key, c):
        b = bucket.setdefault(key, {"件數": 0, "申請金額": 0, "核准金額": 0, "核銷金額": 0, "已結案": 0})
        a, ap, st = money(c)
        b["件數"] += 1
        b["申請金額"] += a
        b["核准金額"] += ap
        b["核銷金額"] += st
        b["已結案"] += 1 if c.status == "已結案" else 0

    total, by_bn, by_src, by_stage = {}, {}, {}, {}
    for c in rows:
        add(total, "合計", c)
        add(by_bn, _clean(c["battalion"]) or "（未填）", c)
        for s in stat_sources(c):
            add(by_src, s, c)
        add(by_stage, stat_stage(c), c)
    order_bn = [b for b in BATTALIONS if b in by_bn] + [b for b in by_bn if b not in BATTALIONS]
    order_src = [s for s in STAT_SOURCES + ("其他",) if s in by_src]
    return {
        "total": total.get("合計", {"件數": 0, "申請金額": 0, "核准金額": 0, "核銷金額": 0, "已結案": 0}),
        "by_battalion": [(b, by_bn[b]) for b in order_bn],
        "by_source": [(s, by_src[s]) for s in order_src],
        "by_stage": [(s, by_stage.get(s, {"件數": 0, "申請金額": 0, "核准金額": 0, "核銷金額": 0, "已結案": 0}))
                     for s in STAT_STAGES],
    }


def stat_years(cases):
    return sorted({y for y in (case_year(c) for c in cases) if y}, reverse=True)


def next_step(case):
    """案件下一步：(輪到的角色或 None, 輪到的單位名稱, 要辦的事)。給各頁面最下方的提示用。"""
    st = case.status
    if st == "已結案":
        return None, "", "本案已結案（核銷已函發）"
    if st == NOT_GRANTED:
        return None, "", "本案未獲補助（入案研議），流程結束"
    role = pending_for(case)
    if role == ROLE_UNIT:
        name = _clean(case["unit"]) or _clean(case["battalion"])
    elif role == ROLE_BATTALION:
        name = _clean(case["battalion"])
    else:
        name = _clean(case["section_dept"]) or "承辦科室（尚未指定）"
    what = {
        "退回分隊修正": "依退回原因修正後重新送出",
        "核銷退回分隊修正": "依退回原因修正核銷資料後，重新送大隊核銷初審",
        EXECUTING: "依核准函辦理計畫，辦完後送大隊核銷初審",
        "待大隊初審": "② 大隊初審",
        SECOND_RETURNED_STATUS: "② 大隊初審（複審退回：重新審查，或退回分隊補件）",
        SETTLE_WAITING: "⑤ 核銷初審",
        "待業務科收件": "③ 業務科複審（收件）",
        "待大隊收件": "③ 複審（收件）",
        "業務科複審中（已收件）": "③ 複審、函文補捐單位，填④ 補捐單位回覆進度",
        "大隊複審中（已收件）": "③ 複審、函文補捐單位，填④ 補捐單位回覆進度",
        SENT_TO_COUNTY: "④ 補捐單位回覆進度（等補捐單位核准）",
        APPROVE_REVIEWING: "④ 補捐單位回覆進度（補捐單位審核中）",
        APPROVED: "④ 補捐單位回覆進度（核准函回寄分隊後選「已回寄」）",
        "核銷複審中": "⑥ 核銷複審（函發後選「已函發」結案）",
    }.get(st)
    if what is None:
        what = "⑥ 核銷複審（" + st.replace("核銷：", "核銷") + "）" if st.startswith("核銷：") else st
    prog = agency_progress(case) if role == ROLE_SECTION or (role == ROLE_BATTALION and st in (SENT_TO_COUNTY, APPROVE_REVIEWING, APPROVED)) else None
    if prog and prog[1]:
        what = (f"④ 等其餘補捐單位核准，收到核准函就登記並轉交分隊（尚待：{'、'.join(prog[1])}"
                + (f"；已轉交：{'、'.join(prog[0])}" if prog[0] else "") + "）")
    return role, name, what


# ---------------------------------------------------------------- 多個補捐來源：④ 各機關分開填核准進度
# 各補捐單位核准有先後：科室每收到一份核准函就登記並轉交分隊（核准函由分隊保管）；
# 等所有補捐來源都有結果（核准或不核准），而且核准的都已轉交，案件才交回分隊辦理計畫、送核銷。
# 各機關的進度、案號、核准金額、核准函是否轉交寫在「核准案號」欄，一個機關一行：
#   臺東縣政府：補捐單位已核准，案號116001001，核准20,000元，核准函已轉交分隊
# 「補助單位核准進度」欄存整體進度，「核准金額」欄存核准金額合計，「核准函是否回寄」欄全部轉交才記「已回寄」。
_AGENCY_LINE_RE = re.compile(r"^\s*(?P<agency>[^：:]+)[：:]\s*(?P<status>[^，,]*)"
                             r"(?:[，,]\s*案號(?P<no>[^，,]*))?(?:[，,]\s*核准(?P<amount>[\d,]+)元)?"
                             r"(?:[，,]\s*(?P<letter>核准函已轉交分隊))?\s*$")
LETTER_HANDED = "核准函已轉交分隊"
_APPROVE_ORDER = ("", SENT_TO_COUNTY, APPROVE_REVIEWING, APPROVED)


def format_agency_approvals(rows):
    """[{agency, status, no, amount}] → 寫進「核准案號」欄的文字。"""
    lines = []
    for r in rows:
        status = normalize_approve_status(r.get("status")) or "尚未填寫"
        text = f"{_clean(r.get('agency'))}：{status}"
        if _clean(r.get("no")):
            text += f"，案號{_clean(r.get('no'))}"
        if to_int(r.get("amount")):
            text += f"，核准{to_int(r.get('amount')):,}元"
        if r.get("letter"):
            text += f"，{LETTER_HANDED}"
        lines.append(text)
    return "\n".join(lines)


def parse_agency_approvals(text):
    """「核准案號」欄若是各機關分行的格式，讀回 {機關: {status, no, amount}}；不是就回傳空 dict。"""
    out = {}
    lines = [x for x in _clean(text).splitlines() if x.strip()]
    for line in lines:
        m = _AGENCY_LINE_RE.match(line)
        if not m:
            return {}
        status = _clean(m.group("status"))
        out[_clean(m.group("agency"))] = {
            "status": "" if status == "尚未填寫" else normalize_approve_status(status),
            "no": _clean(m.group("no")),
            "amount": to_int((m.group("amount") or "").replace(",", "")),
            "letter": bool(m.group("letter")),
        }
    return out


def agencies_letter_back(rows):
    """各機關都有結果、核准的核准函都已轉交分隊 → 「已回寄」（案件交回分隊）；有轉交但還沒齊 → 「尚未回寄」。"""
    if not rows:
        return ""
    done = all(normalize_approve_status(r.get("status")) in (APPROVED, NOT_GRANTED) for r in rows) and \
        all(r.get("letter") for r in rows if normalize_approve_status(r.get("status")) == APPROVED)
    if done and any(normalize_approve_status(r.get("status")) == APPROVED for r in rows):
        return LETTER_BACK_DONE
    return "尚未回寄" if any(r.get("letter") for r in rows) else ""


def agency_progress(case):
    """多來源案件的核准函進度：(已轉交的機關清單, 還在等的機關清單)；不是多來源回傳 None。"""
    per = parse_agency_approvals(case["approve_no"])
    if len(per) < 2:
        return None
    handed = [a for a, v in per.items() if v["letter"]]
    waiting = [a for a, v in per.items()
               if v["status"] != NOT_GRANTED and not (v["status"] == APPROVED and v["letter"])]
    return handed, waiting


def overall_approve_status(statuses):
    """各機關進度 → 整體進度：全部未獲補助＝未獲補助；其餘取進度最慢的機關（未獲補助的機關不算）。"""
    sts = [normalize_approve_status(s) for s in statuses]
    if not sts:
        return ""
    live = [s for s in sts if s != NOT_GRANTED]
    if not live:
        return NOT_GRANTED
    rank = {s: i for i, s in enumerate(_APPROVE_ORDER)}
    return min(live, key=lambda s: rank.get(s, 0))



# ---------------------------------------------------------------- 核銷附件自我檢查
def encode_settle_checks(rows):
    """[(項目, 勾選)] → 「☑ 收支清單乙份。」一行一項。"""
    return "\n".join(f"{'☑' if ok else '☐'} {_clean(name)}" for name, ok in rows if _clean(name))


def decode_settle_checks(text):
    out = []
    for line in _clean(text).splitlines():
        line = line.strip()
        if not line:
            continue
        ok = line.startswith("☑")
        out.append((line[1:].strip() if line[:1] in "☑☐" else line, ok))
    return out
