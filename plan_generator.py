# -*- coding: utf-8 -*-
"""
補捐助「計畫書／經費概算表 草稿產生器」。

- 以固定範本把同仁填的資料套進計畫書與概算表，不是自由生成文字，格式與用字固定。
- 產出前先套用申請階段的規則檢查（自籌 30%、餐費紀念品 50%、雜支 5%、用字、備註欄、課程表…）。
- 輸出 Word 計畫書（.docx）與 Excel 概算表（.xlsx，合計用公式）。
- 純函式、不依賴 Streamlit，也不儲存任何輸入資料。

目前有三種計畫類型：訓練類（專業訓練活動）、活動類（表揚／研習／文康）、設備類（購置設備）。
經費來源可有多筆：議員（建議縣府補助）、鄉鎮市公所代表（建議公所補助），各自列金額，加總為補助總額。
要新增類型時，在 PLAN_TYPES 加一筆（含畫面欄位名稱），並在 sections() 提供對應的章節範本即可。
活動類的歷史去識別化範例放在 plan_cases.py。
"""

import calendar
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from subsidy_check import (
    MEAL_KINDS, MEAL_SOUVENIR_RATIO, MISC_RATIO, PROCUREMENT_THRESHOLD,
    SELF_FUND_RATIO, SELF_FUND_THRESHOLD, OK, WARN, ERROR, Finding,
)

# app.py 用這個數字判斷記憶體裡的模組是不是舊版。Streamlit Cloud 重新部署時
# 常常只重跑 app.py，sys.modules 仍留著上一版 plan_generator。
MODULE_REVISION = 24

PLAN_TYPES = {
    "training": {
        "label": "訓練類（專業訓練活動）",
        "desc": "義消／分隊辦理的專業訓練、研習活動（救災、救護、宣導、環境教育等），經費來源為議員建議補助款加自籌款。",
        "source_label": "議員建議補助款",
        "kind_word": "訓練",
        "audience_label": "參訓對象",
        "headcount_label": "參訓人數",
        "schedule_label": "課程表",
        "method_label": "訓練方式",
        "schedule_required": True,
        "show_instructors": True,
    },
    "activity": {
        "label": "活動類（表揚／研習／文康）",
        "desc": "績優表揚、縣外研習觀摩、環境教育暨文康等活動類案件，經費來源為議員建議補助款加自籌款。"
                "名稱含「研習」「環境教育」「訓練」的活動仍須列出流程（行程）表。",
        "source_label": "議員建議補助款",
        "kind_word": "活動",
        "audience_label": "參加對象",
        "headcount_label": "參加人數",
        "schedule_label": "活動流程／行程表",
        "method_label": "活動內容",
        "schedule_required": False,
        "show_instructors": False,
    },
    "equipment": {
        "label": "設備類（購置設備）",
        "desc": "義消／分隊購置救災、訓練、辦公設備（資本門）的案件，經費來源為議員或鄉鎮市公所代表建議補助款加自籌款。"
                "須附廠商估價單與縣政府受理議員建議購置設備類案件申請審核表；核銷時另附財產增加單。",
        "source_label": "議員建議補助款",
        "kind_word": "購置",
        "audience_label": "使用單位",
        "headcount_label": "使用人數",
        "schedule_label": "",
        "method_label": "購置說明",
        "schedule_required": False,
        "show_instructors": False,
        "dated": False,
    },
}
# 名稱含這些字的活動類案件，仍須附流程（行程）表，證明活動實質內容。
SCHEDULE_KEYWORDS = ("研習", "環境教育", "訓練")

ITEM_KINDS = ["一般", "餐費", "紀念品", "雜支", "內聘鐘點費", "二代健保補充保費", "設備購置"]
FORBIDDEN_WORDS = ("聯誼", "餐敘", "聯歡", "健身")
NHI_KIND = "二代健保補充保費"
# 縣府核定函（115 年 7 月 24 日府民捐字第 1150164990 號）：油資、過路費、停車費不予補助。
NO_SUBSIDY_WORDS = ("油資", "過路費", "停車費")
# 活動開始日須在「今天 + 1 個日曆月 + 7 天」之後，讓大隊先初審再送局本部。
# （約 37～38 天，依當月天數略有不同；不再用固定 30 天。）

_CN_DIGITS = "零壹貳參肆伍陸柒捌玖"
_YEAR_TOKEN = re.compile(
    r"(?:[0-9０-９]{2,3}|[○〇零一二三四五六七八九十]{2,8})\s*年度"
)
_CN_SECTION = ["壹", "貳", "參", "肆", "伍", "陸", "柒", "捌", "玖", "拾", "拾壹", "拾貳", "拾參", "拾肆"]
_CN_PLAIN = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]


def roc_year(d=None):
    return (d or date.today()).year - 1911


def roc_date(d):
    return f"{d.year - 1911}年{d.month:02d}月{d.day:02d}日"


def to_cn_amount(n):
    """整數金額轉中文大寫（例：32000 → 參萬貳仟）。"""
    n = int(round(n))
    if n == 0:
        return "零"
    units = ["", "拾", "佰", "仟"]
    big = ["", "萬", "億"]
    parts = []
    group_idx = 0
    while n > 0:
        grp = n % 10000
        n //= 10000
        if grp:
            s = ""
            zero = False
            digits = [(grp // 1000) % 10, (grp // 100) % 10, (grp // 10) % 10, grp % 10]
            for i, dgt in enumerate(digits):
                pos = 3 - i
                if dgt == 0:
                    zero = bool(s)
                else:
                    if zero:
                        s += "零"
                        zero = False
                    s += _CN_DIGITS[dgt] + units[pos]
            if grp < 1000 and n > 0:
                s = "零" + s          # 例：10500 → 壹萬零伍佰
            parts.append(s + big[group_idx])
        elif parts:
            parts.append("零")
        group_idx += 1
    out = "".join(reversed(parts))
    while "零零" in out:
        out = out.replace("零零", "零")
    return out.rstrip("零") if len(out) > 1 else out


def money(n):
    return f"{int(round(n)):,}"


def add_months(d, months):
    """日曆月加減，月底不足的日期（如 1/31 加一個月）落到該月最後一天。"""
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def earliest_activity_date(today):
    """開始日期至少要在今天起 1 個月再加 7 天（含當天）。"""
    return add_months(today, 1) + timedelta(days=7)


def submission_deadline(activity_start):
    """活動類案件送到局本部的期限：活動開始日減 1 個日曆月，再減 7 天。"""
    return add_months(activity_start, -1) - timedelta(days=7)


_AGENCY_PREFIX = re.compile(r"^(?:[臺台]東縣)?(?:政府)?消防局")
_BATTALION_PREFIX = re.compile(r"^(?:[臺台]東|成功|關山|大武)(?:消防)?大隊")


def strip_org_words(name, units=()):
    """去掉活動名稱前面多寫的「臺東縣消防局」「○○大隊」「○○分隊」「辦理」「所屬義消分隊」和結尾的「計畫」。
    這些字不能出現在補捐單的申請補助案件名稱裡；單位別由系統統一加在最前面。"""
    text = str(name or "").strip().strip("「」『』\"' ")
    for _ in range(6):
        before = text
        text = _AGENCY_PREFIX.sub("", text)
        text = _BATTALION_PREFIX.sub("", text)
        for u in units:
            if u and text.startswith(u):
                text = text[len(u):]
        for w in ("所屬義消分隊", "所屬", "辦理"):
            text = text.removeprefix(w)
        text = text.strip(" 、，,「」『』")
        if text == before:
            break
    text = text.removesuffix("計畫案").removesuffix("計畫").strip("「」『』 ")
    return text


def settle_deadline(end):
    """核銷送達縣府期限：活動結束後 2 個月內，且不逾年度（12 月 31 日）。回傳 (期限, 是否被年度卡住)。"""
    two = add_months(end, 2)
    year_end = date(end.year, 12, 31)
    return (year_end, True) if two > year_end else (two, False)


def case_name(ctx):
    """補捐單申請補助案件名稱＝計畫名稱：單位別＋年度＋活動或採購類別＋計畫。"""
    return f"{_yixiao_unit(ctx)}{ctx.year}年度{ctx.activity}計畫"


def strip_activity_year(name):
    """去掉活動名稱裡的「115年度」「一一五年度」，避免標題年度重複。"""
    text = str(name or "").strip()
    cleaned = _YEAR_TOKEN.sub("", text)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" 、，,")
    return cleaned


def format_councilors(text):
    """每位議員只留一個「議員」。空白時用「ＯＯ議員」。"""
    raw = str(text or "").strip()
    if not raw:
        return "ＯＯ議員"
    parts = re.split(r"[、,，;；/]+", raw)
    names = []
    for part in parts:
        part = re.sub(r"\s*議員\s*$", "", part).strip()
        if not part:
            continue
        names.append(part + "議員")
    return "、".join(names) if names else "ＯＯ議員"


def format_people(text, title):
    """每位人員只留一個職稱（議員、代表）。空白時用「ＯＯ」加職稱。"""
    raw = str(text or "").strip()
    parts = re.split(r"[、,，;；/]+", raw)
    names = []
    for part in parts:
        part = re.sub(rf"\s*{title}\s*$", "", part).strip()
        if part:
            names.append(part + title)
    return "、".join(names) if names else "ＯＯ" + title


SOURCE_KIND_NAMES = {"councilor": "議員", "rep": "代表", "direct": "直接補助"}
_SOURCE_KIND_ALIASES = {"議員": "councilor", "councilor": "councilor", "代表": "rep", "民代表": "rep", "rep": "rep",
                        "直接補助": "direct", "直接": "direct", "direct": "direct"}
# 直接補助（沒有民代建議、沒有補捐單）的補助機關簡寫
_AGENCY_ALIASES = {"縣府": "臺東縣政府", "縣政府": "臺東縣政府", "台東縣政府": "臺東縣政府",
                   "議會": "臺東縣議會", "縣議會": "臺東縣議會", "台東縣議會": "臺東縣議會"}


def agency_name(src):
    """直接補助的補助機關：臺東縣政府、臺東縣議會或○○公所。"""
    name = _AGENCY_ALIASES.get(src.get("township", ""), src.get("township", ""))
    return name or "ＯＯ機關"


def is_township_source(src):
    """這筆補助是否由公所出錢：代表建議款，或公所直接補助。這類案件由大隊主辦。"""
    if src["kind"] == "rep":
        return True
    return src["kind"] == "direct" and agency_name(src).endswith("公所")


def source_payer(src):
    """出錢的機關：議員建議→縣府；代表建議→該公所；直接補助→該機關。"""
    if src["kind"] == "rep":
        return _township_name(src)
    if src["kind"] == "direct":
        return agency_name(src)
    return "臺東縣政府"


def guide_units(ctx):
    """計畫書「指導單位」：經費來源的各機關都列入，依序為縣政府、縣議會、各鄉鎮市公所、其他機關。
    議員建議款或縣府、議會補助時照歷年格式列「臺東縣政府、臺東縣議會」；有公所出錢再接著列該公所。"""
    county_side = any(not is_township_source(src) for src in ctx.sources) or not ctx.sources
    units = ["臺東縣政府", "臺東縣議會"] if county_side else []
    for src in ctx.sources:
        payer = source_payer(src)
        if payer and payer not in units:
            units.append(payer)

    def rank(name):
        return 0 if "縣政府" in name else 1 if "議會" in name else 2 if "公所" in name else 3
    return sorted(units, key=lambda n: (rank(n), units.index(n)))


def guide_units_text(ctx):
    return "、".join(guide_units(ctx))


def normalize_sources(sources, councilors="", subsidy=0):
    """補助來源清單 [{"kind": councilor|rep, "names", "township", "amount"}]。

    沒有填任何來源時，用 councilors 與 subsidy 組成單一議員來源（舊版輸入仍可用）。
    """
    out = []
    for src in sources or []:
        if not isinstance(src, dict):
            continue
        kind = _SOURCE_KIND_ALIASES.get(_text(src.get("kind")), "councilor")
        names = _text(src.get("names"))
        township = _text(src.get("township"))
        amount = max(0.0, _f(src.get("amount")))
        if not names and not township and amount == 0:
            continue
        out.append({"kind": kind, "names": names, "township": township, "amount": amount})
    if not out:
        out = [{"kind": "councilor", "names": str(councilors or "").strip(), "township": "", "amount": max(0.0, _f(subsidy))}]
    return out


def _township_name(src):
    return src["township"] or "ＯＯ公所"


def source_label_of(src):
    """概算表備註用的來源名稱。"""
    if src["kind"] == "rep":
        return f"{_township_name(src)}代表建議補助款"
    if src["kind"] == "direct":
        return f"{agency_name(src)}補助款"
    return "議員建議補助款"


def _plain_names(text, title):
    """姓名去掉職稱：「王議員小明、李大華議員」→「王小明、李大華」；空白時用「ＯＯＯ」。"""
    out = []
    for part in re.split(r"[、,，;；/\s]+", str(text or "")):
        part = part.strip()
        if not part:
            continue
        part = re.sub(rf"{title}$", "", part)
        if len(part) >= 3 and part[1:1 + len(title)] == title:      # 王議員小明 → 王小明
            part = part[0] + part[1 + len(title):]
        if part:
            out.append(part)
    return "、".join(out) or "ＯＯＯ"


def _titled(names, title):
    """全名寫「議員王小明」；只填姓（王）時寫「王議員」。"""
    out = []
    for n in _plain_names(names, title).split("、"):
        out.append(f"{n}{title}" if len(n) == 1 else f"{title}{n}")
    return "、".join(out)


def councilor_full(names):
    """議員全銜：臺東縣議會議員王小明、議員李大華（只填姓：臺東縣議會王議員）。"""
    return f"臺東縣議會{_titled(names, '議員')}"


def rep_council_name(town):
    """公所名稱 → 該鄉鎮市民代表會全銜：成功鎮公所／臺東縣成功鎮公所 → 臺東縣成功鎮民代表會。"""
    base = re.sub(r"^(臺東縣|台東縣)", "", str(town or "").strip())
    base = re.sub(r"公所$", "", base) or "ＯＯ鄉"
    return f"臺東縣{base}民代表會"


def rep_full(src):
    """代表全銜：臺東縣成功鎮民代表會代表陳秋豆。"""
    return f"{rep_council_name(_township_name(src))}{_titled(src['names'], '代表')}"


def source_phrase(src):
    """計畫書經費段的單筆來源句（含金額）。議員、代表寫全銜（臺東縣議會議員○○○、臺東縣○○鎮民代表會代表○○○）。"""
    amount = f"新臺幣{to_cn_amount(src['amount'])}元整"
    if src["kind"] == "rep":
        town = _township_name(src)
        return f"{rep_full(src)}建議{town}補助{amount}"
    if src["kind"] == "direct":
        return f"{agency_name(src)}補助{amount}"
    return f"{councilor_full(src['names'])}建議縣府補助{amount}"


def source_who(sources):
    """陳報單用的來源名稱：議員姓名加公所名稱，例：王議員、李議員及卑南鄉公所。"""
    people = [format_councilors(s["names"]) for s in sources if s["kind"] == "councilor"]
    towns = []
    for s in sources:
        if s["kind"] in ("rep", "direct") and source_payer(s) not in towns:
            towns.append(source_payer(s))
    left, right = "、".join(people), "、".join(towns)
    return "及".join(x for x in (left, right) if x)


AWARD_KINDS = ("嘉獎", "記功", "記大功")


def normalize_awards(awards):
    """敘獎額度 [{"role", "count", "kind", "times"}]。沒填職務或次數為 0 的列略過。"""
    out = []
    for a in awards or []:
        if not isinstance(a, dict):
            continue
        role = _text(a.get("role"))
        times = int(_f(a.get("times")))
        count = int(_f(a.get("count")))
        kind = _text(a.get("kind")) or "嘉獎"
        if not role or times <= 0 or count <= 0:
            continue
        out.append({"role": role, "count": count, "kind": kind if kind in AWARD_KINDS else "嘉獎", "times": times})
    return out


def parse_date(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        if value != value:  # NaN
            return None
    except Exception:
        pass
    if hasattr(value, "to_pydatetime"):
        try:
            return value.to_pydatetime().date()
        except Exception:
            return None
    text = str(value).strip()
    if not text or text.lower() in ("nat", "nan", "none"):
        return None
    matched = re.match(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if not matched:
        return None
    try:
        return date(int(matched.group(1)), int(matched.group(2)), int(matched.group(3)))
    except ValueError:
        return None


def _time_sort_key(text):
    matched = re.search(r"(\d{1,2})\s*[:：]\s*(\d{2})", str(text or ""))
    if not matched:
        return (99, 99, str(text or ""))
    return (int(matched.group(1)) % 24, int(matched.group(2)), str(text or ""))


def prepare_courses(courses, start=None, end=None):
    """保留有填任何欄位的課程列（含只填時間、內容空白），空日期預設為開始日期，並依日期、時間排序。

    end 目前只供呼叫端做區間檢查，不在這裡剔除列。
    """
    del end  # 區間是否合法由 check_plan 判斷，這裡不丟列
    rows = []
    for course in courses or []:
        if not isinstance(course, dict):
            continue
        content = str(course.get("content") or "").strip()
        time = str(course.get("time") or "").strip()
        teacher = str(course.get("teacher") or "").strip()
        parsed = parse_date(course.get("date"))
        if not content and not time and not teacher and parsed is None:
            continue
        if parsed is None and start is not None:
            parsed = start
        rows.append({"date": parsed, "time": time, "content": content, "teacher": teacher})
    rows.sort(key=lambda row: (row["date"] or date.min, _time_sort_key(row["time"]), row["content"]))
    return rows


def _remark(use, subsidy, self_amt, source_label, source_parts=None):
    """概算表備註：只放用途說明。「○元由議員建議補助款支應、○元由自籌款支應」依現行規定不再顯示，
    各項補助與自籌金額看「補助款分配計算預覽」。"""
    return (use or "").strip()


def _no_subsidy_words(item):
    """品項名稱中出現的「不予補助」字眼（油資、過路費、停車費）。"""
    name = str(item.get("name") or "")
    return [w for w in NO_SUBSIDY_WORDS if w in name]


def _eligible_for_subsidy(item):
    return (
        item.get("kind") != NHI_KIND
        and not _no_subsidy_words(item)
        and _f(item.get("qty")) > 0
        and _f(item.get("price")) > 0
        and _f(item.get("total")) > 0
    )


def _split(items, amount):
    """把 amount 依各項金額比例分給 items（整數元），最後一項吸收餘數。"""
    base = sum(int(round(item["total"])) for item in items)
    if not items or amount <= 0 or base <= 0:
        return
    running = 0
    for item in items[:-1]:
        share = (int(round(item["total"])) * amount) // base
        item["subsidy"] = share
        running += share
    items[-1]["subsidy"] = amount - running


def allocate_subsidy(items, subsidy):
    """依項目金額比例分配補助款（整數元）。最後一個可分配項目吸收餘數，使加總剛好等於補助金額。

    二代健保補充保費、數量或單價不是正數的項目不分配，全數視為自籌。
    餐費、宣導品、紀念品合計最多分到補助金額的 50%（MEAL_SOUVENIR_RATIO）；照比例會超過時，
    這幾項只分到補助金額的一半，超過的部分列為自籌，剩下的補助款依比例分給其他項目。
    其他項目不夠分時，分到該項全額為止，加總會少於補助金額，由 check_plan 回報。
    """
    subsidy_int = max(0, int(round(_f(subsidy))))
    eligible = [item for item in items if _eligible_for_subsidy(item)]
    for item in items:
        item["subsidy"] = 0
    meals = [i for i in eligible if i.get("kind") in MEAL_KINDS]
    others = [i for i in eligible if i.get("kind") not in MEAL_KINDS]
    base = sum(int(round(i["total"])) for i in eligible)
    meal_base = sum(int(round(i["total"])) for i in meals)
    meal_cap = int(subsidy_int * MEAL_SOUVENIR_RATIO)
    if meals and base > 0 and meal_base * subsidy_int > meal_cap * base:
        _split(meals, min(meal_cap, meal_base))
        rest = subsidy_int - sum(i["subsidy"] for i in meals)
        other_base = sum(int(round(i["total"])) for i in others)
        _split(others, min(rest, other_base))
    else:
        _split(eligible, subsidy_int)
    for item in items:
        item["self"] = item["total"] - item["subsidy"]
    return items


MEAL_CAP_NOTE = "（餐費、禮品、宣導品等核銷總金額不得超過補助總額之50%）"


def meal_over_cap(ctx):
    """餐費、宣導品、紀念品編列合計是否超過議員建議補助款的 50%（超過的部分列為自籌）。"""
    if ctx.plan_type == "equipment":
        return False
    used = sum(i["total"] for i in ctx.items if i["kind"] in MEAL_KINDS)
    return used > ctx.subsidy * MEAL_SOUVENIR_RATIO + 0.5


@dataclass
class PlanContext:
    plan_type: str
    unit: str
    year: int
    name: str
    start: date | None
    end: date | None
    place: str
    audience: str
    headcount: int
    method: str
    instructors: str
    co_organizer: str
    supervisor: str
    councilors: str
    subsidy: float
    items: list
    courses: list
    roster: list
    background: str = ""
    purpose: str = ""
    rules: str = ""
    contact: str = ""
    sources: list = field(default_factory=list)
    awards: list = field(default_factory=list)
    meet: str = ""
    org_battalion: str = ""   # 登入帳號所屬大隊，陳報單抬頭用
    org_unit: str = ""       # 登入帳號的分隊；大隊帳號留空
    award_basis: str = ""    # amount / days / custom / none；空白＝有填敘獎額度就是 custom，否則不敘獎
    case_no: str = ""        # 登錄案件管制後取得的案號，會印在計畫書、概算表、陳報單上
    procurement_basis: str = ""
    equipment_quote: bool = False
    equipment_review_form: bool = False
    equipment_disclosure: bool = False   # 公職人員利益衝突迴避法之身分關係揭露表（設備類建議表第 3 點）
    equipment_photos: bool = False       # A4 彩色列印辦公處所照片（內、外、門牌各 1 張）
    contact_name: str = ""     # 補捐單（議員建議表）：申請單位聯絡人＝承辦人
    contact_phone: str = ""    # 補捐單：申請單位聯絡電話（分隊）
    contact_address: str = ""  # 補捐單：申請單位通訊地址（分隊，含郵遞區號）
    lead_unit: str = ""      # 主辦單位：科室（存案件系統用的名稱，例如綜合企劃科）或大隊；空白＝依系統建議

    # ---- 衍生值
    def __post_init__(self):
        self.courses = prepare_courses(self.courses, self.start, self.end)
        given = bool(self.sources)
        self.sources = normalize_sources(self.sources, self.councilors, self.subsidy)
        self.awards = normalize_awards(self.awards)
        if given:
            self.subsidy = sum(s["amount"] for s in self.sources)

    @property
    def name_for_title(self):
        return strip_org_words(strip_activity_year(self.name), self.unit_aliases).strip()

    @property
    def unit_aliases(self):
        """活動名稱前面可能多寫的單位名稱（分隊、義消分隊、消防分隊、大隊）。"""
        names = {_tw(self.unit), _tw(self.org_unit), _yixiao_unit(self), _tw(self.org_battalion)}
        for n in list(names):
            if n.endswith("分隊"):
                base = n.removesuffix("分隊").replace("義消", "").replace("消防", "")
                names |= {base + "分隊", base + "義消分隊", base + "消防分隊"}
        return sorted((n for n in names if n and "○" not in n), key=len, reverse=True)

    @property
    def activity(self):
        n = self.name_for_title
        if not n:
            return ""
        if self.plan_type == "equipment":
            return "購置" + n.removeprefix("購置").removesuffix("計畫")
        return n if n.endswith("活動") else n + "活動"

    @property
    def title1(self):
        return "臺東縣消防局辦理"

    @property
    def title2(self):
        """計畫名稱＝補捐單（議員建議表）「申請補助案件名稱」，兩邊要一字不差：
        只寫單位別、年度、活動或採購類別，例：大豐義消分隊115年度購置山域裝備計畫。
        不寫「臺東縣消防局」「○○大隊」「辦理」。計畫書、概算表、陳報單「」內都用這個名稱。"""
        return case_name(self)

    @property
    def total(self):
        return sum(i["total"] for i in self.items)

    @property
    def self_fund(self):
        return self.total - self.subsidy

    @property
    def date_text(self):
        if not self.start or not self.end:
            return "（尚未選擇日期）" if self.info.get("dated", True) else "（日期未定）"
        if self.start == self.end:
            return roc_date(self.start)
        return f"{roc_date(self.start)}至{roc_date(self.end)}"

    @property
    def days(self):
        if not self.start or not self.end or self.end < self.start:
            return 1
        return (self.end - self.start).days + 1

    @property
    def source_label(self):
        return PLAN_TYPES[self.plan_type]["source_label"]

    @property
    def info(self):
        return PLAN_TYPES[self.plan_type]

    @property
    def needs_schedule(self):
        """這份計畫是否須列出課程（流程、行程）表。"""
        if self.plan_type == "equipment":
            return False
        if self.info["schedule_required"]:
            return True
        return any(word in (self.name or "") for word in SCHEDULE_KEYWORDS)


def normalize_items(rows, subsidy=0, source_label="議員建議補助款", sources=None):
    """把畫面輸入的列轉成概算項目。補助款依金額比例分配，並產生「用途＋經費來源」備註。

    使用者只填數量、單價、用途、類別與補助總額；各列不再另填補助款。
    有多筆補助來源（議員、公所代表）時，每個來源各自依比例分配，備註分別寫明各來源支應多少。
    """
    items = []
    for r in rows or []:
        name = str(r.get("name") or "").strip()
        qty = _f(r.get("qty"))
        price = _f(r.get("price"))
        use = str(r.get("use") or "").strip()
        unit = str(r.get("unit") or "").strip()
        if not name and qty == 0 and price == 0 and not use and not unit:
            continue
        total = qty * price
        items.append({
            "name": name, "kind": r.get("kind") or "一般", "qty": qty, "unit": unit,
            "price": price, "total": total, "use": use, "subsidy": 0, "self": total, "remark": "",
        })
    if sources:
        srcs = normalize_sources(sources, "", subsidy)
        pairs = [(source_label_of(src), src["amount"]) for src in srcs]
    else:
        pairs = [(source_label, _f(subsidy))]
    per_item = [[] for _ in items]
    for label, amount in pairs:
        trial = [dict(item) for item in items]
        allocate_subsidy(trial, amount)
        for n, t in enumerate(trial):
            per_item[n].append((label, t["subsidy"]))
    allocate_subsidy(items, sum(amount for _label, amount in pairs))
    for item, parts in zip(items, per_item):
        if len(pairs) > 1:
            item["subsidy"] = sum(a for _l, a in parts)
            item["self"] = item["total"] - item["subsidy"]
        merged = {}
        for label, amount in parts:
            merged[label] = merged.get(label, 0) + amount
        item["by_source"] = list(merged.items())
        self_amt = item["self"] if item["self"] > 0.5 else 0
        item["remark"] = _remark(item["use"], item["subsidy"], self_amt, source_label,
                                 item["by_source"] if len(pairs) > 1 else None)
    return items


def _text(v):
    """畫面表格空格可能是 None 或 NaN，統一轉成空字串。"""
    if v is None or (isinstance(v, float) and v != v):
        return ""
    return str(v).strip()


def _f(v):
    try:
        if v is None or v != v:
            return 0.0
        return float(v)
    except (TypeError, ValueError):
        return 0.0


# 注意要點、錯誤樣態在網頁上的編號會隨承辦人增刪而變，這裡以標題對照，不寫死編號。
RULE_WORDING = "注意要點「計畫書命名與用字」；錯誤樣態「計畫名稱出現「聯誼」「餐敘」「聯歡」「健身」等字眼」"
RULE_AWARD = "注意要點「計畫書內容：課程表與敘獎」；錯誤樣態「計畫書載明行政獎勵字句」"
RULE_COURSE = "注意要點「計畫書內容：課程表與敘獎」；錯誤樣態「研習、訓練、環境教育活動未附課程表」"
RULE_RATIO = "注意要點「經費比例上限（自籌款、餐費紀念品、雜支）」"
RULE_SELF_FUND = RULE_RATIO + "；錯誤樣態「自籌款未達總經費 30%」"
RULE_MEAL = (RULE_RATIO + "；錯誤樣態「餐費及紀念品超過申請補助金額 50%（或未分來源計算）」。"
             "用補助款核銷的餐費、宣導品、紀念品不得超過議員建議補助款的 50%，超過的部分列為自籌")
RULE_DEADLINE = "注意要點「申請流程與發文單位」；錯誤樣態「活動類案件未於活動 1 個月前送達局本部」"
RULE_NHI = "注意要點「二代健保補充保費與概算表備註欄」；錯誤樣態「二代健保補充保費用補助款支應」"
RULE_REMARK = "注意要點「二代健保補充保費與概算表備註欄」；錯誤樣態「概算表備註欄位不清楚」"
RULE_GIFT = "注意要點「品項名稱適法性（宣導品 vs. 贈品/獎品）」"
RULE_INTERNAL = "注意要點「內聘教官、助教鐘點費」"
RULE_PROCUREMENT = "注意要點「陳報單：採購法規範（總經費逾 15 萬元）」；錯誤樣態「總經費逾 15 萬元，未敘明採購法依據或未加會政風室」"
RULE_EQUIPMENT = "錯誤樣態「設備類案件缺廠商估價單或縣府審核表」（活動類補助款不得用於資本門）"
RULE_PERSONAL_GEAR = "常見問答「活動費用用於採購服裝」；設備工程類捐助款不得支應採購個人服裝及裝備"
RULE_CASE_NAME = "錯誤樣態「建議表填寫錯誤（名稱、統編、用印）」：申請補助案件名稱須與計畫名稱完全一致"
RULE_EQUIPMENT_DOCS = "議員建議補助工程或設備類（資本門）案件建議表申辦注意事項"
RULE_SETTLE_DEADLINE = "議員建議補助活動類案件建議表申辦注意事項第 2 點：核銷逾活動結束後二個月以上或逾年度送達者不予受理"
EQUIP_ABORIGINAL_MIN, EQUIP_ABORIGINAL_MAX = 150000, 1000000
RULE_LEAD = "注意要點「申請流程與發文單位」：款項來源只有公所（含代表建議款）由大隊主辦；含縣府（含議員建議款）或議會補助由本局權責科室主辦"
RULE_EQUIPMENT_KIND = "注意要點「計畫書命名（設備類）」；設備類為購置設備（資本門）"
PERSONAL_GEAR_WORDS = ("服裝", "制服", "個人裝備", "外套", "T恤", "鞋")
# 先拿掉共同防護具與家具，再看剩下的字，避免「救生衣」「安全帽」「衣架」被當成個人服裝。
_CLOTHING_SAFE = ("救生衣", "防火衣", "消防衣", "防護衣", "防焰衣", "潛水衣", "雨衣", "救災衣",
                  "防護鞋", "安全鞋", "安全帽", "頭盔", "鋼帽", "衣架", "衣櫃", "衣帽架")
PROCUREMENT_EXAMPLE = (
    "本案經費概算計新台幣20萬元整，因行程規劃需至不同地點（○○縣、○○市）用餐及住宿，"
    "本案適用政府採購法施行細則第13條規定：「所需採購項目各屬不同標的、不同施工或供應地區、"
    "不同需求條件或不同行業廠商之專業項目所分別辦理者」，擬採「分別採購」方式辦理，"
    "且各類項目金額均未達15萬元，依政府採購法第23條、中央機關未達公告金額採購招標辦法第5條規定，"
    "逕向各相關廠商辦理採購。"
)


def personal_clothing_words(name):
    """個人服裝用字。救生衣、防火衣、安全帽、衣架等先扣除，避免誤判。"""
    text = str(name or "")
    for phrase in sorted(_CLOTHING_SAFE, key=len, reverse=True):
        text = text.replace(phrase, "")
    found = []
    for word in ("制服", "外套", "便服", "便衣", "襯衫", "長褲", "短褲", "褲子", "皮鞋", "球鞋", "布鞋", "便鞋"):
        if word in text:
            found.append(word)
    for ch in ("衣", "褲", "鞋", "帽"):
        if ch in text:
            found.append(ch)
    return found


def fuel_is_lumped(item):
    """油資、過路費、停車費寫進其他品項或雜支，而不是獨立一列。"""
    if not _no_subsidy_words(item):
        return False
    name = str(item.get("name") or "").strip()
    if str(item.get("kind") or "") == "雜支":
        return True
    return name not in ("油資", "過路費", "停車費")
RULE_NO_SUBSIDY = "縣府核定函：「油資、過路費、停車費」不予補助"
RULE_MEAL_QTY = ("編列原則「名冊人數需與便當、物品數量合理對應」；工作人員名冊若為 30 人，便當不應無故暴增至 100 多份，"
                 "需於備註欄清楚註明數量來源與用途")
ALL_CLEAR_MESSAGE = "計畫符合現行補捐助規定，可以開始匯出"


def _issue(level, title, detail, *, rule, where, comparison, suggestion):
    return Finding(level, title, detail, rule=rule, where=where, comparison=comparison, suggestion=suggestion)


def _budget_where(names):
    labels = [name or "（未命名）" for name in names]
    if not labels:
        return "經費概算表"
    return "經費概算表" + "".join(f"「{name}」" for name in labels)


def compliance_banner(findings):
    """回傳 (pass / warn / error, 標題訊息)。全部通過時用固定文句。"""
    n_err = sum(1 for item in findings if item.level == ERROR)
    n_warn = sum(1 for item in findings if item.level == WARN)
    if n_err:
        return "error", f"有 {n_err} 項不符規定，請依下列說明逐項修正後再送審（仍可先下載草稿）。"
    if n_warn:
        return "warn", f"沒有不符規定的項目，另有 {n_warn} 項提醒，請另外確認。"
    return "pass", ALL_CLEAR_MESSAGE


def format_compliance_item(finding):
    """把單一檢查結果排成：規則、位置、現況與規定、修正建議。"""
    lines = [f"**{finding.title}**"]
    rule = getattr(finding, "rule", "") or ""
    where = getattr(finding, "where", "") or ""
    comparison = getattr(finding, "comparison", "") or ""
    suggestion = getattr(finding, "suggestion", "") or ""
    if rule:
        lines.append(f"規則：{rule}")
    if where:
        lines.append(f"位置：{where}")
    if comparison:
        lines.append(f"現況與規定：{comparison}")
    if suggestion:
        lines.append(f"修正建議：{suggestion}")
    elif finding.detail:
        lines.append(finding.detail)
    return "\n\n".join(lines)


# ---------------------------------------------------------------- 規則檢查（申請階段）
def check_plan(ctx, today=None):
    today = today or date.today()
    f = []

    # 1. 用字
    text_all = " ".join([ctx.name, ctx.unit, ctx.background, ctx.purpose, ctx.method, ctx.rules] +
                        [i["name"] for i in ctx.items])
    bad = [w for w in FORBIDDEN_WORDS if w in text_all]
    if bad:
        field_hits = []
        for label, value in (
            ("活動名稱", ctx.name), ("申請單位", ctx.unit), ("緣由", ctx.background),
            ("目的", ctx.purpose), (ctx.info["method_label"], ctx.method), ("規定事項", ctx.rules),
        ):
            if any(word in (value or "") for word in bad):
                field_hits.append(label)
        item_hits = [i["name"] or "（未命名）" for i in ctx.items if any(word in (i["name"] or "") for word in bad)]
        where = "、".join(field_hits)
        if item_hits:
            where = (where + "、" if where else "") + _budget_where(item_hits)
        f.append(_issue(
            ERROR, "名稱或內容出現不得使用的字眼",
            f"請移除：{'、'.join(bad)}。計畫須以社會公益、教育、訓練、研習為主。",
            rule=RULE_WORDING,
            where=where or "活動名稱或計畫內容",
            comparison=f"出現不得使用的字眼：{'、'.join(bad)}",
            suggestion="請移除這些字眼，並改以社會公益、教育、訓練或研習來敘述。",
        ))
    else:
        f.append(Finding(OK, "名稱與內容沒有「聯誼、餐敘、聯歡、健身」等字眼", ""))
    award_fields = []
    if "獎勵" in (ctx.background or ""):
        award_fields.append("緣由")
    if "獎勵" in (ctx.purpose or ""):
        award_fields.append("目的")
    if "獎勵" in (ctx.rules or "") or "敘獎" in (ctx.rules or ""):
        award_fields.append("規定事項")
    if award_fields:
        f.append(_issue(
            ERROR, "計畫書內不得出現行政獎勵／敘獎字句",
            "敘獎事項只在陳報單敘明並加會人事室。",
            rule=RULE_AWARD,
            where="、".join(award_fields),
            comparison="內容出現「獎勵」或「敘獎」",
            suggestion="請從計畫書刪除敘獎字句，改在陳報單敘明並加會人事室。",
        ))

    # 2. 必填
    audience_label = ctx.info["audience_label"]
    miss = [n for n, v in [("申請單位", ctx.unit), ("活動名稱", ctx.name), ("地點", ctx.place), (audience_label, ctx.audience)] if not str(v).strip()]
    if miss:
        f.append(_issue(
            ERROR, "尚有必填欄位未填", "、".join(miss),
            rule=f"計畫書必填欄位（申請單位、活動名稱、地點、{audience_label}）",
            where="、".join(miss),
            comparison="尚未填寫：" + "、".join(miss),
            suggestion="請補上這些欄位後再檢查。",
        ))

    # 2b. 活動名稱若已含年度，標題會自動拿掉，避免「115年度一一五年度…」
    raw_name = ctx.name.strip()
    no_year = strip_activity_year(raw_name).strip()
    if raw_name and no_year != raw_name:
        if not no_year:
            f.append(_issue(
                ERROR, "活動名稱只寫了年度",
                "請改填活動名稱本身，不必再寫「115年度」或「一一五年度」，標題會自動加上年度。",
                rule="注意要點「計畫書命名與用字」",
                where="活動名稱",
                comparison=f"目前只寫了「{raw_name}」",
                suggestion="請改填活動名稱本身，不必再寫年度，標題會自動加上。",
            ))
        else:
            f.append(_issue(
                WARN, "活動名稱含有年度，已自動省略",
                f"標題使用「{ctx.title2}」，避免年度重複。",
                rule="注意要點「計畫書命名與用字」",
                where="活動名稱",
                comparison=f"原名稱「{raw_name}」含年度，標題改用「{ctx.title2}」",
                suggestion="可維持現況（系統已省略年度）；若要自行修正，請把活動名稱裡的年度拿掉。",
            ))

    # 2c. 活動名稱不可含機關、大隊、分隊、「辦理」：補捐單申請補助案件名稱只寫單位別、年度、類別
    bare = no_year.strip("「」『』 ").removesuffix("計畫案").removesuffix("計畫").strip("「」『』 ")
    if raw_name and ctx.name_for_title and ctx.name_for_title != bare:
        f.append(_issue(
            WARN, "活動名稱含有機關或單位名稱，已自動省略",
            f"計畫名稱與補捐單「申請補助案件名稱」要完全一致，只寫單位別、年度、活動或採購類別。系統已改用「{ctx.title2}」。",
            rule=RULE_CASE_NAME,
            where="活動名稱",
            comparison=f"原名稱「{raw_name}」；計畫名稱改用「{ctx.title2}」",
            suggestion="活動名稱只填活動或採購內容本身，例如「購置山域裝備」，不要寫臺東縣消防局、○○大隊、○○分隊或「辦理」。",
        ))

    # 3. 日期（須預留 1 個月 + 7 天給大隊初審，再送局本部）。設備類沒有活動日期，不檢查。
    if not ctx.info.get("dated", True):
        pass
    elif ctx.start is None or ctx.end is None:
        missing_dates = []
        if ctx.start is None:
            missing_dates.append("開始日期")
        if ctx.end is None:
            missing_dates.append("結束日期")
        f.append(_issue(
            ERROR, "尚未選擇開始或結束日期", "請選擇活動日期。",
            rule=RULE_DEADLINE,
            where="活動日期",
            comparison="尚未選擇：" + "、".join(missing_dates),
            suggestion="請選擇開始與結束日期；開始日須在今天起 1 個月又 1 週以後。",
        ))
    elif ctx.end < ctx.start:
        f.append(_issue(
            ERROR, "結束日期早於開始日期", "請修正日期區間，結束日期不可早於開始日期。",
            rule="活動日期區間",
            where="活動日期",
            comparison=f"結束日期 {ctx.end.isoformat()} 早於開始日期 {ctx.start.isoformat()}",
            suggestion="請把結束日期改到開始日期當天或之後。",
        ))
    else:
        lead = (ctx.start - today).days
        earliest = earliest_activity_date(today)
        deadline = submission_deadline(ctx.start)
        if ctx.start < today:
            f.append(_issue(
                ERROR, "活動開始日期已過",
                f"開始日期 {roc_date(ctx.start)} 早於今天 {abs(lead)} 天，請改期後再送審。",
                rule=RULE_DEADLINE,
                where="活動日期",
                comparison=f"開始日期 {ctx.start.isoformat()}，今日 {today.isoformat()} 已過 {abs(lead)} 天",
                suggestion=f"請把開始日期改到 {earliest.isoformat()}（含）以後再送審。",
            ))
        elif ctx.start == today:
            f.append(_issue(
                ERROR, "活動開始日期就是今天", "已來不及完成大隊初審並送達局本部，請改期。",
                rule=RULE_DEADLINE,
                where="活動日期",
                comparison=f"開始日期 {ctx.start.isoformat()} 就是今日 {today.isoformat()}",
                suggestion=f"請把開始日期改到 {earliest.isoformat()}（含）以後。",
            ))
        elif deadline < today:
            late = (today - deadline).days
            f.append(_issue(
                WARN, "已超過送件期限，不足 1 個月又 1 週",
                f"送件期限是活動日減 1 個月再減 7 天（{roc_date(deadline)}），"
                f"今天已晚 {late} 天。開始日期至少要在今天起 1 個月再加 7 天"
                f"（{roc_date(earliest)}）以後，才來得及大隊初審並送達局本部。"
                f"縣府另要求活動舉辦日 5 日前送達縣府。",
                rule=RULE_DEADLINE,
                where="活動日期",
                comparison=f"屆時送局期限 {deadline.isoformat()}，今日 {today.isoformat()} 已逾 {late} 天",
                suggestion=f"請把開始日期改到 {earliest.isoformat()}（含）以後，才來得及大隊初審並送達局本部。",
            ))
        else:
            f.append(Finding(OK, "活動日期已預留 1 個月又 1 週",
                             f"距離活動還有 {lead} 天。送件期限（活動日減 1 個月再減 7 天）為 {roc_date(deadline)}，"
                             f"今天尚未超過。最早可辦理日為 {roc_date(earliest)}。"))

    # 4. 概算表
    if not ctx.items:
        f.append(_issue(
            ERROR, "概算表沒有任何項目", "請至少輸入一個經費項目。",
            rule="經費概算表",
            where="經費概算表",
            comparison="沒有任何經費項目",
            suggestion="請至少輸入一個經費項目（數量、單價、用途說明與類別）。",
        ))
        return f
    total, sub = ctx.total, ctx.subsidy
    bad_amount_items = [i for i in ctx.items if i["qty"] <= 0 or i["price"] <= 0]
    bad_amount = [i["name"] or "（未命名）" for i in bad_amount_items]
    if bad_amount:
        bits = []
        for item in bad_amount_items:
            bits.append(f"「{item['name'] or '（未命名）'}」數量 {item['qty']:g}、單價 {item['price']:g}")
        f.append(_issue(
            ERROR, "數量或單價不是正數",
            "、".join(bad_amount) + "。數量與單價都要大於 0，零或負數不能當成有效經費。",
            rule="經費概算表（數量與單價須為正數）",
            where=_budget_where(bad_amount),
            comparison="；".join(bits) + "（規定都要大於 0）",
            suggestion="請把數量與單價都改成大於 0，或刪除該列。",
        ))
    allocated = sum(i["subsidy"] for i in ctx.items)
    # 餐費等最多分到補助款一半、其他項目又不夠分時，由第 6 項回報較清楚的原因，這裡不重複報錯。
    _meal_short = (ctx.plan_type != "equipment" and meal_over_cap(ctx) and allocated + 0.5 < sub
                   and any(i["kind"] in MEAL_KINDS for i in ctx.items))
    if abs(allocated - sub) > 0.5 and _meal_short:
        pass
    elif abs(allocated - sub) > 0.5:
        if any(i["kind"] == NHI_KIND for i in ctx.items) and not any(_eligible_for_subsidy(i) for i in ctx.items):
            f.append(_issue(
                ERROR, "補助款無法分配",
                "二代健保補充保費不得使用補助款，請再填其他可分配的項目，或把補助金額改為 0。",
                rule=RULE_NHI,
                where="議員建議補助款",
                comparison=f"補助金額 {money(sub)} 元，可分配項目合計 0 元",
                suggestion="請再填其他可分配的項目，或把補助金額改為 0。二代健保補充保費全數自籌。",
            ))
        else:
            f.append(_issue(
                ERROR, "補助款無法依比例分配",
                f"已分配 {money(allocated)} 元，補助金額 {money(sub)} 元。請確認各項數量、單價都是正數。",
                rule="補助款依各項金額比例分配",
                where="議員建議補助款",
                comparison=f"已分配 {money(allocated)} 元，補助金額 {money(sub)} 元",
                suggestion="請確認各項數量、單價都是正數，使分配合計等於補助金額。",
            ))
    else:
        f.append(Finding(OK, "補助款已依各項金額比例分配", f"加總 {money(sub)} 元，與議員建議補助款相同。"))
    eligible_base = sum(i["total"] for i in ctx.items if _eligible_for_subsidy(i))
    if sub > eligible_base + 0.5:
        extra = "二代健保補充保費不分配補助款、全數自籌。" if any(i["kind"] == NHI_KIND for i in ctx.items) else ""
        f.append(_issue(
            ERROR, "補助金額超過可分配項目的合計",
            f"可分配項目合計 {money(eligible_base)} 元，補助金額 {money(sub)} 元。{extra}",
            rule="補助款依各項金額比例分配",
            where="議員建議補助款",
            comparison=f"可分配項目合計 {money(eligible_base)} 元，補助金額 {money(sub)} 元",
            suggestion="請調降補助金額，或增加可分配項目，使補助金額不高於可分配合計。",
        ))
    over_items = [i for i in ctx.items if i["subsidy"] > i["total"] + 0.5]
    over = [i["name"] or "（未命名）" for i in over_items]
    if over:
        bits = [
            f"「{item['name'] or '（未命名）'}」補助款支應 {money(item['subsidy'])} 元，該項合計 {money(item['total'])} 元"
            for item in over_items
        ]
        f.append(_issue(
            ERROR, "有項目的補助款支應大於該項合計", "、".join(over),
            rule="補助款依各項金額比例分配",
            where=_budget_where(over),
            comparison="；".join(bits),
            suggestion="請調降補助金額，或提高該項數量、單價，使補助款支應不高於該項合計。",
        ))
    if sub > total + 0.5:
        f.append(_issue(
            ERROR, "補助金額大於總經費",
            f"補助 {money(sub)} 元，總經費 {money(total)} 元。請調降補助金額或增加項目，自籌款不會以負數表示。",
            rule="補助金額不得大於總經費",
            where="議員建議補助款",
            comparison=f"補助 {money(sub)} 元，總經費 {money(total)} 元，已超過 {money(sub - total)} 元",
            suggestion="請調降補助金額或增加項目。自籌款不會以負數表示。",
        ))
    elif ctx.plan_type == "equipment":
        f.append(Finding(OK, "設備類不適用「自籌款 30%」規定", "大隊初審檢核表的自籌款、餐費、雜支比例只適用活動類。"))
    elif sub > SELF_FUND_THRESHOLD:
        # 5. 自籌 30%（補助已超過總經費時不再計算，避免自籌出現負數）
        self_amt = total - sub
        ratio = self_amt / total if total else 0
        if ratio + 1e-9 < SELF_FUND_RATIO:
            need = total * SELF_FUND_RATIO - self_amt
            f.append(_issue(
                ERROR, "補助超過 2 萬元，自籌款未達總經費 30%",
                f"自籌 {money(self_amt)} 元，占 {ratio:.1%}，至少還差 {money(need)} 元。",
                rule=RULE_SELF_FUND,
                where="自籌款",
                comparison=f"自籌 {money(self_amt)} 元，占 {ratio:.1%}，規定至少 {SELF_FUND_RATIO:.0%}",
                suggestion=f"請再增加自籌至少 {money(need)} 元，或調降補助金額。",
            ))
        else:
            f.append(Finding(OK, "自籌款占總經費 30% 以上", f"自籌 {money(self_amt)} 元，占 {ratio:.1%}。"))
    else:
        f.append(Finding(OK, "補助未超過 2 萬元，不適用 30% 自籌規定", ""))

    # 6. 餐費＋宣導品＋紀念品：用補助款核銷的部分 ≤ 議員建議補助金額 50%
    #    規定精神是補助款不能大部分拿去吃喝、送禮。編列可以超過，超過的部分列為自籌
    #    （allocate_subsidy 已讓這幾項最多分到補助款一半）。多個來源時每個來源分別這樣分配。
    meal_items = [i for i in ctx.items if i["kind"] in MEAL_KINDS]
    used = sum(i["total"] for i in meal_items)
    if ctx.plan_type != "equipment" and meal_items:
        meal_where = _budget_where([i["name"] for i in meal_items])
        cap = sub * MEAL_SOUVENIR_RATIO
        paid = sum(i["subsidy"] for i in meal_items)
        other_base = sum(i["total"] for i in ctx.items if i["kind"] not in MEAL_KINDS and _eligible_for_subsidy(i))
        if paid > cap + 0.5:
            f.append(_issue(
                ERROR, "補助款支應的餐費、宣導品及紀念品超過補助金額 50%",
                f"補助款支應 {money(paid)} 元，上限 {money(cap)} 元（議員建議補助款 {money(sub)} 元的 50%）。",
                rule=RULE_MEAL, where=meal_where,
                comparison=f"補助款支應 {money(paid)} 元，上限 {money(cap)} 元",
                suggestion="請調降餐費、宣導品、紀念品，或增加其他項目的經費。",
            ))
        elif sub > 0 and used > cap + 0.5 and other_base + cap + 0.5 < sub:
            f.append(_issue(
                ERROR, "補助款分不完：餐費等最多只能用補助款的一半，其他項目不夠分",
                f"補助金額 {money(sub)} 元，餐費、宣導品、紀念品最多分 {money(cap)} 元，"
                f"其他項目合計只有 {money(other_base)} 元，還差 {money(sub - cap - other_base)} 元沒有項目可分。",
                rule=RULE_MEAL, where="議員建議補助款",
                comparison=f"其他項目 {money(other_base)} 元 ＋ 餐費等上限 {money(cap)} 元 ＜ 補助金額 {money(sub)} 元",
                suggestion=f"請增加其他項目的經費至少 {money(sub - cap - other_base)} 元，或調降補助金額。",
            ))
        elif used > cap + 0.5:
            f.append(_issue(
                WARN, "餐費、宣導品及紀念品超過補助金額 50%，超過部分列為自籌",
                f"編列 {money(used)} 元，補助款最多核銷 {money(cap)} 元（議員建議補助款 {money(sub)} 元的 50%），"
                f"超過的 {money(used - cap)} 元不能用補助款核銷，須列為自籌，概算表備註會以紅字註明。",
                rule=RULE_MEAL, where=meal_where,
                comparison=f"編列 {money(used)} 元，補助款核銷上限 {money(cap)} 元，超過 {money(used - cap)} 元須列自籌",
                suggestion="不用修改也可以送出。核銷時，這幾項用補助款報支的金額不能超過上限，其餘以自籌款支付。",
            ))
        else:
            f.append(Finding(OK, "餐費、宣導品及紀念品未超過補助金額 50%", f"編列 {money(used)} 元／上限 {money(cap)} 元。"))

    # 7. 雜支 5%
    misc_items = [i for i in ctx.items if i["kind"] == "雜支"]
    misc = sum(i["total"] for i in misc_items)
    if misc > 0:
        misc_cap = total * MISC_RATIO
        if misc > misc_cap + 0.5:
            f.append(_issue(
                ERROR, "雜支超過總經費 5%",
                f"雜支 {money(misc)} 元，上限 {money(misc_cap)} 元。",
                rule=RULE_RATIO,
                where=_budget_where([i["name"] for i in misc_items]),
                comparison=f"雜支 {money(misc)} 元，上限 {money(misc_cap)} 元（總經費的 5%），已超過 {money(misc - misc_cap)} 元",
                suggestion="請把雜支降到上限以內，或改列其他適當科目。",
            ))
        else:
            f.append(Finding(OK, "雜支未超過總經費 5%", ""))

    # 8. 特殊類別（二代健保不參與分配，補助款應為 0）
    nhi_items = [i for i in ctx.items if i["kind"] == NHI_KIND]
    if any(i["subsidy"] > 0.5 for i in nhi_items):
        paid = [i for i in nhi_items if i["subsidy"] > 0.5]
        f.append(_issue(
            ERROR, "二代健保補充保費不得使用補助款支應",
            "請改由自籌款或分隊經費吸收。",
            rule=RULE_NHI,
            where=_budget_where([i["name"] for i in paid]),
            comparison="；".join(
                f"「{item['name'] or '（未命名）'}」補助款支應 {money(item['subsidy'])} 元，規定為 0 元"
                for item in paid
            ),
            suggestion="請改由自籌款或分隊經費吸收，這類項目不分配補助款。",
        ))
    elif nhi_items:
        f.append(Finding(OK, "二代健保補充保費全數由自籌款支應", "這類項目不分配補助款。"))
    equip = [i for i in ctx.items if i["kind"] == "設備購置"]
    if ctx.plan_type == "equipment":
        clothing = []
        gear_hit = set()
        for item in ctx.items:
            hits = personal_clothing_words(item.get("name"))
            if hits:
                clothing.append(item.get("name") or "（未命名）")
                gear_hit.update(hits)
        if clothing:
            f.append(_issue(
                ERROR, "設備類不得採購個人服裝",
                "、".join(clothing) + "：制服、外套、衣褲鞋帽等個人服裝不能用設備類補助。救生衣、防火衣、消防衣、安全帽、安全鞋等共同防護裝備不在此限。",
                rule=RULE_PERSONAL_GEAR,
                where=_budget_where(clothing),
                comparison="品項名稱含：" + "、".join(sorted(gear_hit)),
                suggestion="請刪除個人服裝，或改為共同使用的防護裝備。",
            ))
        if not getattr(ctx, "equipment_quote", False) or not getattr(ctx, "equipment_review_form", False):
            f.append(_issue(
                ERROR, "設備類定稿前要確認估價單與縣府審核表",
                "請勾選已備妥廠商估價單，以及縣政府設備類申請審核表。",
                rule=RULE_EQUIPMENT,
                where="應檢附文件",
                comparison="估價單或縣府審核表尚未確認",
                suggestion="備妥兩份文件並在畫面上勾選後才能定稿。",
            ))
        docs_miss = [n for n, ok in (("公職人員利益衝突迴避法之身分關係揭露表", ctx.equipment_disclosure),
                                     ("辦公處所照片（內、外、門牌各 1 張）", ctx.equipment_photos)) if not ok]
        if docs_miss:
            f.append(_issue(
                ERROR, "設備類定稿前要確認揭露表與辦公處所照片",
                "議員建議補助設備類案件建議表第 3 點：設備類案件要檢附身分關係揭露表，以及 A4 紙張彩色列印辦公處所（內、外、門牌）照片各 1 張。",
                rule=RULE_EQUIPMENT_DOCS,
                where="應檢附文件",
                comparison="尚未確認：" + "、".join(docs_miss),
                suggestion="備妥後在畫面上勾選才能定稿。",
            ))
        if EQUIP_ABORIGINAL_MIN <= ctx.total <= EQUIP_ABORIGINAL_MAX:
            f.append(_issue(
                WARN, "設備採購 15 萬元以上，注意原住民族工作權保障法",
                "設備類建議表第 5 點：設備之採購以共同供應契約所列項目辦理；金額在新台幣 15 萬元以上 100 萬元以下者，"
                "應注意原住民族工作權保障法相關規定。",
                rule=RULE_EQUIPMENT_DOCS,
                where="經費概算",
                comparison=f"總經費 {money(ctx.total)} 元",
                suggestion="採購時請確認共同供應契約與原住民族工作權保障法的規定，看過確認即可。",
            ))
        not_equip = [i["name"] or "（未命名）" for i in ctx.items if i["kind"] in MEAL_KINDS]
        if not_equip:
            f.append(_issue(
                WARN, "設備類概算表出現餐費或紀念品",
                "、".join(not_equip) + "：設備類案件是購置設備（資本門），餐費、紀念品應走活動類。",
                rule=RULE_EQUIPMENT_KIND,
                where=_budget_where(not_equip),
                comparison="設備類概算表含餐費或紀念品類別",
                suggestion="請移除餐費、紀念品，或改走活動類案件。",
            ))
    if equip and ctx.plan_type != "equipment":
        f.append(_issue(
            ERROR, "活動類補助款不得用於資本門（購置設備）",
            "設備購置請改走設備類案件（須附廠商估價單與縣府審核表）。",
            rule=RULE_EQUIPMENT,
            where=_budget_where([i["name"] for i in equip]),
            comparison="活動類概算表含設備購置，規定不得以活動類補助款支應資本門",
            suggestion="請從本概算表移除設備購置，改走設備類案件並附廠商估價單與縣府審核表。",
        ))
    internal = [i for i in ctx.items if i["kind"] == "內聘鐘點費"]
    if internal:
        f.append(_issue(
            WARN, "有內聘教官／助教鐘點費",
            "僅限具法源依據且須核發專業證照的實質訓練課程；須由實際授課教官親自簽領，且領取者該案不得重複申請行政敘獎。",
            rule=RULE_INTERNAL,
            where=_budget_where([i["name"] for i in internal]),
            comparison="已編列內聘教官／助教鐘點費",
            suggestion="僅限具法源依據且須核發專業證照的訓練；其餘課程請刪除該項。",
        ))
    if total > PROCUREMENT_THRESHOLD:
        basis = str(getattr(ctx, "procurement_basis", "") or "").strip()
        if not basis:
            f.append(_issue(
                ERROR, "總經費超過 15 萬元，尚未填寫採購法依據",
                "請填寫採購法依據。填了之後會寫進陳報單，並自動把政風室加入敬會。",
                rule=RULE_PROCUREMENT,
                where="採購法依據",
                comparison=f"總經費 {money(total)} 元，超過 {money(PROCUREMENT_THRESHOLD)} 元，依據空白",
                suggestion="請填寫採購法依據（可沿用畫面帶入的分別採購例句）後再定稿。",
            ))
        else:
            f.append(Finding(OK, "總經費超過 15 萬元，已填寫採購法依據", "敬會會自動加上政風室。"))

    # 9. 品項名稱：避免「贈品」
    gifts = [i["name"] or "（未命名）" for i in ctx.items if "贈品" in (i["name"] or "")]
    if gifts:
        f.append(_issue(
            ERROR, "品項名稱使用「贈品」",
            "不能定稿。請依性質改列「宣導品」；若是有獎徵答再改列「獎品」。項目：" + "、".join(gifts) + "。",
            rule=RULE_GIFT,
            where=_budget_where(gifts),
            comparison="品項名稱含「贈品」：" + "、".join(gifts),
            suggestion="請改列「宣導品」；若是有獎徵答再改列「獎品」。",
        ))

    # 9b. 油資、過路費、停車費不予補助（品項名稱含這些字的項目全數列為自籌）
    fuel_items = [i for i in ctx.items if _no_subsidy_words(i)]
    lumped = [i for i in fuel_items if fuel_is_lumped(i)]
    alone = [i for i in fuel_items if not fuel_is_lumped(i)]
    if lumped:
        names = [i["name"] or "（未命名）" for i in lumped]
        f.append(_issue(
            ERROR, "油資、過路費或停車費不可併在其他費用或雜支",
            "、".join(names) + "。請拆成獨立品項（油資、過路費、停車費各自一列，全數自籌），其餘費用的名稱不要再寫這些字。",
            rule=RULE_NO_SUBSIDY,
            where=_budget_where(names),
            comparison="這些品項把不予補助的費用併進其他費用或雜支",
            suggestion="拆成獨立的油資、過路費、停車費，並從遊覽車租金等名稱拿掉「含油資」。",
        ))
    if alone:
        names = [i["name"] for i in alone]
        f.append(_issue(
            WARN, "有油資、過路費或停車費品項，縣府不予補助",
            "、".join(names) + "：已全數列為自籌款，不分配補助款。",
            rule=RULE_NO_SUBSIDY,
            where=_budget_where(names),
            comparison="品項名稱含：" + "、".join(sorted({w for i in alone for w in _no_subsidy_words(i)})),
            suggestion="這些費用須由自籌款支應。",
        ))

    # 10. 備註欄
    no_use =[i["name"] or "（未命名）" for i in ctx.items if not i["use"]]
    if no_use:
        f.append(_issue(
            ERROR, "概算表有項目沒填「用途說明」",
            "、".join(no_use) + "。每個品項的備註都要寫明用途與經費來源（經費來源系統會自動補上）。",
            rule=RULE_REMARK,
            where=_budget_where(no_use) + "用途說明",
            comparison="尚未填寫用途說明：" + "、".join(no_use),
            suggestion="請為每個品項寫明用途；經費來源系統會自動補上。",
        ))
    else:
        f.append(Finding(OK, "每個品項都有用途說明，經費來源已自動寫入備註", ""))

    # 11. 課程表（有填時間或日期但內容空白的列仍保留，列數與畫面一致）
    courses = list(ctx.courses)
    sched = ctx.info["schedule_label"]
    if not courses and not ctx.needs_schedule:
        pass  # 活動類（如表揚）不要求流程表
    elif not courses:
        f.append(_issue(
            ERROR, f"沒有{sched}", f"辦理研習、訓練、環境教育活動時，計畫書內應列出詳細{sched}。",
            rule=RULE_COURSE,
            where=sched,
            comparison="沒有任何課程列",
            suggestion="請列出日期、時間與內容。",
        ))
    else:
        f.append(Finding(OK, f"已列出{sched}", f"共 {len(courses)} 列。"))
        empty = [str(i) for i, course in enumerate(courses, 1) if not str(course.get("content") or "").strip()]
        if empty:
            f.append(_issue(
                WARN, f"{sched}有列未填{'課程' if ctx.plan_type == 'training' else '活動'}內容",
                "第 " + "、".join(empty) + " 列仍會列入 Word 與 Excel，請補上內容，或刪除用不到的列。",
                rule=RULE_COURSE,
                where=f"{sched}第 " + "、".join(empty) + " 列",
                comparison="這些列有日期或時間，但課程內容是空白",
                suggestion="請補上課程內容，或刪除用不到的列。",
            ))
        if ctx.start and ctx.end and ctx.end >= ctx.start:
            outside = []
            outside_iso = []
            for i, course in enumerate(courses, 1):
                course_date = course.get("date")
                if course_date and (course_date < ctx.start or course_date > ctx.end):
                    outside.append(f"第{i}列（{roc_date(course_date)}）")
                    outside_iso.append(f"第{i}列 {course_date.isoformat()}")
            if outside:
                f.append(_issue(
                    ERROR, "課程日期不在活動期間",
                    "、".join(outside) + f"。須介於 {roc_date(ctx.start)} 至 {roc_date(ctx.end)}。",
                    rule=RULE_COURSE,
                    where="課程表",
                    comparison="、".join(outside_iso) + f" 不在 {ctx.start.isoformat()} 至 {ctx.end.isoformat()}",
                    suggestion="請把課程日期改到活動開始日至結束日之間。",
                ))

    # 11. 人數與餐點、耗材數量
    f += _quantity_findings(ctx)

    # 13. 活動類、訓練類核銷期限：活動結束後 2 個月內，且不能跨過年度
    if ctx.plan_type != "equipment" and ctx.end is not None and any(not is_township_source(s_) for s_ in ctx.sources):
        deadline, by_year = settle_deadline(ctx.end)
        if by_year:
            f.append(_issue(
                WARN, "核銷期限受年度限制，比 2 個月短",
                f"活動結束日 {roc_date(ctx.end)}，核銷資料最晚要在 {roc_date(deadline)} 前送達縣府（逾年度不予受理）。",
                rule=RULE_SETTLE_DEADLINE,
                where="活動日期",
                comparison=f"活動結束 {roc_date(ctx.end)}；結束後 2 個月會跨過年底",
                suggestion="活動結束後請立即備齊單據辦理核銷，或把活動日期提前。",
            ))
        else:
            f.append(Finding(OK, f"核銷期限：{roc_date(deadline)} 前送達縣府",
                             "活動結束後 2 個月內、且不逾年度送達縣府；逾期縣府不予受理。"))

    # 12. 主辦單位與補助來源一致（只有公所補捐由大隊主辦；含縣府補助由局本部權責科室主辦）
    for title, detail in lead_findings(ctx):
        f.append(_issue(
            ERROR, title, detail,
            rule=RULE_LEAD,
            where="選擇主辦單位",
            comparison=f"補助來源：{'只有公所' if only_township(ctx) else '含縣府或議會'}；主辦單位：{lead_display(lead_unit(ctx)) or '（未選）'}",
            suggestion="請在「選擇主辦單位」步驟改選正確的主辦單位。",
        ))
    return f


# ---------------------------------------------------------------- 餐費列（便當、便餐）與用途說明下拉
MEAL_NAMES = ("便當", "便餐")
GIFT_NAMES = ("宣導品", "紀念品")      # 宣導品、紀念品與餐費合計受補助金額 50% 上限限制
MEAL_DEFAULT_UNIT = {"便當": "份", "便餐": "桌"}


def meal_use_options(start, end):
    """餐費「用途說明」下拉選單：計畫期間每一天的中餐、晚餐、中餐及晚餐。沒有日期時只給餐別。"""
    opts = []
    if start and end and end >= start and (end - start).days < 14:
        d = start
        while d <= end:
            r = roc_date(d)
            opts += [f"{r}中餐", f"{r}晚餐", f"{r}中餐及晚餐"]
            d += timedelta(days=1)
    return opts or ["中餐", "晚餐", "中餐及晚餐"]


def shift_roc_dates(text, delta):
    """把文字裡的「115年12月12日」整串往後（前）移 delta 天；輸出格式與 roc_date 相同（月日補零）。"""
    def one(m):
        try:
            d = date(int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3))) + delta
        except ValueError:
            return m.group(0)
        return roc_date(d)

    return re.sub(r"(\d{2,3})年(\d{1,2})月(\d{1,2})日", one, str(text or ""))


def merge_meal_use(use, note):
    """餐費備註 = 用途說明（日期＋餐別）＋數量說明（超過人數時寫明來源）。"""
    use, note = str(use or "").strip(), str(note or "").strip()
    return f"{use}；{note}" if use and note else (use or note)


def normalize_meal_rows(rows, start=None, end=None):
    """餐費列的項目只能是「便當」「便餐」，用途說明只能是下拉選項。
    舊資料或自由輸入的文字會改成最接近的選項，原文移到「數量說明」，不會遺失。非餐費列原樣保留。"""
    opts = meal_use_options(start, end)
    day = roc_date(start) if start else ""
    out = []
    for r in rows:
        r = dict(r)
        r["數量說明"] = str(r.get("數量說明") or "").strip()
        r["內容"] = str(r.get("內容") or "").strip()
        qty = r.get("數量")
        blank = not str(r.get("項目") or "").strip() and not (isinstance(qty, (int, float)) and qty)
        if str(r.get("類別") or "") == "紀念品" and not blank:
            orig = str(r.get("項目") or "").strip()
            if orig not in GIFT_NAMES:
                r["項目"] = "宣導品" if "宣導" in orig else "紀念品"
                r["內容"] = r["內容"] or orig
            if not str(r.get("單位") or "").strip():
                r["單位"] = "個"
            out.append(r)
            continue
        if str(r.get("類別") or "") != "餐費" or blank:
            out.append(r)
            continue
        orig = str(r.get("項目") or "").strip()
        unit = str(r.get("單位") or "").strip()
        use = str(r.get("用途說明") or "").strip()
        if orig not in MEAL_NAMES:
            r["項目"] = "便餐" if (unit in ("桌", "席") or "便餐" in orig or "桌" in orig) else "便當"
        if not unit:
            r["單位"] = MEAL_DEFAULT_UNIT[r["項目"]]
        if use not in opts:
            n, label = _meals_in(f"{orig} {use}")
            kind = "中餐及晚餐" if n >= 2 else ("晚餐" if "晚" in label else "中餐")
            if use:
                r["數量說明"] = f"{r['數量說明']}；{use}" if r["數量說明"] and use not in r["數量說明"] else (r["數量說明"] or use)
            r["用途說明"] = f"{day}{kind}" if day else kind
        out.append(r)
    return out


GIFT_DEFAULT_UNIT = {"宣導品": "份", "紀念品": "個"}


def default_unit(name):
    """餐費、宣導品、紀念品選了項目之後預設的單位。"""
    return MEAL_DEFAULT_UNIT.get(name) or GIFT_DEFAULT_UNIT.get(name) or ""


def auto_qty_note(name, qty, unit, people):
    """依項目、數量、單位產生「數量說明」。

    只在數量剛好等於人數時寫「每人1份」；其他情形只寫「共幾份」，超過人數的原因要由承辦人自己寫，
    這裡不代寫。文字刻意不含「○人」，避免被人數合理性檢查當成已說明來源。"""
    try:
        qty = int(qty or 0)
    except (TypeError, ValueError):
        return ""
    unit = str(unit or "").strip()
    if qty <= 0 or not unit:
        return ""
    if unit in ("桌", "席"):
        return f"每桌以十人計，共{qty}{unit}"
    if name in ("便當", "便餐", "宣導品", "紀念品") and people and qty == people:
        return f"每人1{unit}，共{qty}{unit}"
    return f"共{qty}{unit}"


def autofill_rows(rows, prev, people):
    """餐費、宣導品／紀念品列：改了項目就帶入對應單位，並自動產生數量說明。

    prev 是上一次的快照 {(類別, 第幾列): (項目, 數量, 自動說明)}。承辦人自己改過的數量說明不會被蓋掉；
    清空後除非項目或數量變了，否則不再補回。回傳 (列, 是否有變動, 新快照)。"""
    out, snap, changed, pos = [], {}, False, {}
    for r in rows:
        r = dict(r)
        cat = str(r.get("類別") or "")
        if cat not in ("餐費", "紀念品"):
            out.append(r)
            continue
        i = pos[cat] = pos.get(cat, -1) + 1
        item = str(r.get("項目") or "").strip()
        qty = r.get("數量")
        qty = int(qty) if isinstance(qty, (int, float)) and qty == qty else 0
        p = prev.get((cat, i)) if prev else None
        unit = str(r.get("單位") or "").strip()
        if item and (not unit or (p and p[0] != item)):
            if default_unit(item) and unit != default_unit(item):
                unit = default_unit(item)
        note = str(r.get("數量說明") or "").strip()
        auto = auto_qty_note(item, qty, unit, people) if item else ""
        if not note:
            new_note = auto if (p is None or p[0] != item or p[1] != qty or not p[2]) else ""
        elif p and note == p[2]:
            new_note = auto
        else:
            new_note = note
        if unit != str(r.get("單位") or "").strip() or new_note != note:
            changed = True
        r["單位"], r["數量說明"] = unit, new_note
        snap[(cat, i)] = (item, qty, auto)
        out.append(r)
    return out, changed, snap


def meal_gift_summary(ctx):
    """餐費＋宣導品／紀念品：用補助款核銷的上限（議員建議補助款的 50%）與目前編列，給畫面上方的提示用。

    上限只看補助金額，增加餐費不會讓上限變大；超過的部分列為自籌（excess）。"""
    items = [i for i in ctx.items if i["kind"] in MEAL_KINDS]
    meal_total = sum(i["total"] for i in items if i["kind"] == "餐費")
    gift_total = sum(i["total"] for i in items if i["kind"] == "紀念品")
    used = meal_total + gift_total
    cap = ctx.subsidy * MEAL_SOUVENIR_RATIO
    return {"total": ctx.total, "cap": cap, "meal_total": meal_total, "gift_total": gift_total, "used": used,
            "remaining": cap - used, "headroom": max(cap - used, 0), "excess": max(used - cap, 0),
            "subsidy": ctx.subsidy,
            "paid": sum(i["subsidy"] for i in items)}


# ---------------------------------------------------------------- 人數與餐點、耗材數量
def _meals_in(text):
    """辨識品名或用途說明裡的餐別：午晚餐＝午餐＋晚餐。回傳 (餐數, 說明)。至少算 1 餐。"""
    t = str(text or "")
    meals = []
    if re.search(r"早餐|早點|早飯", t):
        meals.append("早餐")
    if re.search(r"午餐|中餐|午飯|午[、及與和]?晚", t):
        meals.append("午餐")
    if re.search(r"晚餐|晚飯|午[、及與和]?晚", t):
        meals.append("晚餐")
    return max(1, len(meals)), ("＋".join(meals) if meals else "1 餐")


def _has_qty_note(use):
    """用途說明有沒有寫明數量來源：至少要有「○人」這類人數說明。"""
    return bool(re.search(r"\d+\s*[人名位]", str(use or "")))


_MEAL_NAME = re.compile(r"便當|餐盒|午餐|中餐|晚餐|早餐|餐")
_DRINK_NAME = re.compile(r"礦泉水|飲用水|瓶裝水|茶|飲料|果汁|咖啡|運動飲")
_GOODS_NAME = re.compile(r"毛巾|帽|袋|資料夾|筆記|文具|識別證|名牌|貼紙|手冊|背心|雨衣")
_MEAL_UNITS = ("份", "個", "人", "盒", "客", "組")
_TABLE_UNITS = ("桌", "席")          # 桌餐：每桌以 10 人計，桌數多 10% 以內視為餘裕
_PEOPLE_PER_TABLE = 10
_TABLE_SLACK = 1.1
_DRINK_UNITS = ("瓶", "罐", "杯")
_GOODS_UNITS = ("個", "條", "件", "本", "支", "份", "組", "頂", "張", "套", "雙")


def _ceil(x):
    return int(-(-x // 1))


def _quantity_findings(ctx):
    """名冊（或參加）人數需與便當、桌餐、飲品、個人耗材數量合理對應。

    餐點：每人每天餐數 × 人數 × 天數為基準。超過基準就提醒；超過基準 10% 以上而且用途說明沒有寫明
    人數來源，就是不符規定。用途說明有寫「○人」這類來源，視為已說明。
    """
    if ctx.plan_type == "equipment":
        return []
    roster_n = len([r for r in ctx.roster if str(r.get("name") or "").strip()])
    head_n = int(ctx.headcount or 0)
    people = max(roster_n, head_n)       # 名冊可能只填了一部分，取名冊與參加人數較大者
    if people <= 0:
        return []
    basis = f"名冊 {roster_n} 人" if roster_n >= head_n else f"參加人數 {people} 人"
    days = ctx.days
    out, lines = [], []
    for i in ctx.items:
        name, use, unit, qty = i["name"], i["use"], i["unit"], i["qty"]
        text = f"{name} {use}"
        meal = False
        slack = 1.0
        if (i["kind"] == "餐費" or _MEAL_NAME.search(name)) and (unit in _MEAL_UNITS or unit in _TABLE_UNITS):
            meal = True
            per, label = _meals_in(text)
            row_days = 1 if re.search(r"\d+年\d+月\d+日", use) else days     # 下拉選單選了某一天，就只算那一天
            if unit in _TABLE_UNITS:
                exact = _ceil(people * row_days * per / _PEOPLE_PER_TABLE)
                how = f"{basis}、{row_days} 天、每人每天 {label}、每{unit}以 {_PEOPLE_PER_TABLE} 人計"
                slack = _TABLE_SLACK
            else:
                exact = people * row_days * per
                how = f"{basis}、{row_days} 天、每人每天 {label}"
                slack = 1.1
        elif _DRINK_NAME.search(name) and unit in _DRINK_UNITS:
            exact = people * days * 3
            how = f"{basis}、{days} 天、每人每天最多約 3 {unit}"
        elif _GOODS_NAME.search(name) and unit in _GOODS_UNITS:
            exact = _ceil(people * 1.2)
            how = f"{basis}、每人 1 {unit}（含約 20% 備品）"
        else:
            continue
        limit = max(exact, _ceil(exact * slack - 1e-9))
        lines.append(f"「{name}」{int(qty)} {unit}（基準 {exact}）：{how}")
        if qty <= exact:
            continue
        where = _budget_where([name])
        noted = _has_qty_note(use)
        if noted:
            out.append(Finding(OK, f"「{name}」數量超過人數基準，已於用途說明註明來源",
                               f"{int(qty)} {unit}，{how}，基準 {exact}；用途說明：{use}"))
            continue
        if qty <= limit and unit in _TABLE_UNITS:
            out.append(Finding(OK, f"「{name}」桌數在 10% 餘裕內",
                               f"{int(qty)} {unit}，{how}，基準 {exact}，上限 {limit}（多 10% 作為餘裕）。"))
            continue
        if qty <= limit:
            out.append(_issue(
                WARN, f"「{name}」數量比人數基準多",
                f"{int(qty)} {unit}，{how}，基準 {exact}，多 {int(qty - exact)}。",
                rule=RULE_MEAL_QTY, where=where,
                comparison=f"數量 {int(qty)} {unit}，依 {how} 基準 {exact}",
                suggestion="如果是多備或有其他人員（教官、工作人員、來賓），請在「用途說明」寫明數量來源，"
                           "例如：學員 30 人＋工作人員 3 人，午餐。"))
            continue
        out.append(_issue(
            ERROR if meal else WARN, f"「{name}」數量與人數不相符",
            f"{int(qty)} {unit}，{how}，基準 {exact}，上限約 {limit}。",
            rule=RULE_MEAL_QTY, where=where,
            comparison=f"數量 {int(qty)} {unit}，依 {how} 基準 {exact}（上限約 {limit}）",
            suggestion="請調降數量，或在「用途說明」清楚註明數量來源與用途，"
                       "例如：學員 30 人＋工作人員 10 人＋來賓 5 人，午餐及晚餐。"))
    if lines and not any(f.level != OK for f in out):
        out.append(Finding(OK, "餐點與耗材數量與人數相符", "；".join(lines)))
    return out


# ---------------------------------------------------------------- 文字範本
def default_background(ctx):
    if ctx.plan_type == "equipment":
        return (f"{ctx.unit.strip()}因業務及勤務需要，現有相關設備數量或性能不足，為提升整體救災及訓練效能，"
                f"爰辦理本設備購置案。")
    return (f"{ctx.unit}為提升所屬人員{_training(ctx).removesuffix('訓練')}相關專業技能，強化消防人員與義消人員共同出勤執行各項救災勤務時之"
            f"合作默契，提升救災效率及安全性，爰辦理本訓練。")


def _training(ctx):
    n = ctx.name_for_title
    for tail in ("活動", "訓練"):
        if n.endswith(tail):
            n = n[: -len(tail)]
    return (n or "本項") + "訓練"


def _end(text):
    t = text.strip()
    return t if t.endswith(("。", "！", "？")) else t + "。"


def default_purpose(ctx):
    if ctx.plan_type == "equipment":
        what = ctx.activity.removeprefix("購置") or "相關設備"
        return f"為充實{ctx.unit.strip()}所需之{what}，提升勤務及救災效能，保障民眾生命財產安全，特訂定本計畫。"
    if ctx.plan_type == "activity":
        return f"為辦理{ctx.activity or '本活動'}，特訂定本計畫。"
    return (f"藉由{_training(ctx)}，使參訓人員熟悉相關裝備器材之使用及操作方法，提升專業技能與實務能力，"
            f"強化整體救災戰力，保障民眾生命財產安全，特訂定本計畫。")


def default_method(ctx):
    return ("採集中訓練方式辦理，由授課教官講解相關技術及裝備操作要領，並由每位學員實際操作各項訓練技能，"
            "教官逐一指導動作及操作技巧。")


def default_rules(ctx):
    return ("一、參訓人員請準時於集合地點報到點名。\n"
            "二、參訓人員一律穿著救助服或整齊服裝到訓。\n"
            "三、訓練所需裝備器具，由本單位及各授課教官預先檢修及協助備妥。")


def has_schedule_attachment(ctx):
    """是否產出「課程（流程、行程）表」附件。訓練類一律有；活動類有填才有。"""
    if ctx.plan_type == "equipment":
        return False
    return ctx.plan_type == "training" or bool(ctx.courses)


def attachment_labels(ctx):
    """回傳 (流程表附件, 概算表附件, 名冊附件)；沒有流程表時為 None，後面的附件順位前移。"""
    n = 1
    sched = None
    if has_schedule_attachment(ctx):
        sched = "附件" + _CN_PLAIN[n - 1]
        n += 1
    budget = "附件" + _CN_PLAIN[n - 1]
    roster = "附件" + _CN_PLAIN[n]
    return sched, budget, roster


MULTI_SOURCE_NOTE = "本案同時向多個機關申請補（捐）助，已列明全部經費及各機關補（捐）助金額；各項補助款依經費概算表各項金額比例支應，同一項目不重複申請補助。"


def paying_sources(ctx):
    return [s_ for s_ in ctx.sources if s_["amount"] > 0]


def is_multi_source(ctx):
    """有兩筆以上補助來源（議員、代表、直接補助都算）。"""
    return len(paying_sources(ctx)) >= 2


def fund_paras(ctx):
    """計畫書經費段。多個補助來源時逐筆列明來源與金額、自籌款，並敘明不重複申請（議員建議表申辦注意事項）。"""
    if not is_multi_source(ctx):
        return [fund_text(ctx)]
    budget_label = attachment_labels(ctx)[1]
    srcs = paying_sources(ctx)
    lines = [f"本案{ctx.info['kind_word']}經費共計新臺幣{to_cn_amount(ctx.total)}元整（如{budget_label}），"
             f"補助經費來源計{len(srcs)}筆，明細如下："]
    for n, src in enumerate(srcs):
        lines.append(f"（{_CN_PLAIN[n]}）{source_phrase(src)}。")
    if ctx.self_fund > 0.5:
        lines.append(f"（{_CN_PLAIN[len(srcs)]}）其餘新臺幣{to_cn_amount(ctx.self_fund)}元整由{ctx.unit}自行籌措。")
    lines.append(MULTI_SOURCE_NOTE)
    return lines


def fund_text(ctx):
    budget_label = attachment_labels(ctx)[1]
    clauses = "、".join(source_phrase(src) for src in ctx.sources)
    rest = f"，其餘不足部分由{ctx.unit}自行籌措" if ctx.self_fund > 0.5 or ctx.total <= 0 else ""
    return (f"本案{ctx.info['kind_word']}經費共計新臺幣{to_cn_amount(ctx.total)}元整（如{budget_label}），擬由{clauses}{rest}。")


def _activity_sections(ctx):
    """活動類（表揚／研習／文康）章節。依歷年案件格式；敘獎事項不入計畫書。"""
    pu = _end(ctx.purpose) if ctx.purpose.strip() else default_purpose(ctx)
    org = [
        f"一、指導單位：{guide_units_text(ctx)}。",
        "二、主辦單位：臺東縣消防局。",
        f"三、承辦單位：{ctx.unit.strip()}。",
    ]
    if ctx.co_organizer.strip():
        org.append(f"四、協辦單位：{ctx.co_organizer.strip()}。")
    out = [
        ("目的", [pu]),
        ("辦理單位", org),
        ("活動日期及地點", [f"一、時間：{ctx.date_text}。", f"二、地點：{ctx.place.strip()}。"]),
        ("參加對象", [f"{ctx.audience.strip()}" + (f"，共計{ctx.headcount}人。" if ctx.headcount else "。")]),
    ]
    if ctx.method.strip():
        out.append(("活動內容", [line.strip() for line in ctx.method.strip().split("\n") if line.strip()]))
    if has_schedule_attachment(ctx):
        out.append(("活動流程", [f"詳如{attachment_labels(ctx)[0]}。"]))
    out.append(("活動經費", fund_paras(ctx)))
    if ctx.rules.strip():
        out.append(("注意事項", [line.strip() for line in ctx.rules.strip().split("\n") if line.strip()]))
    if ctx.supervisor.strip():
        out.append(("督導考核", [_end(ctx.supervisor)]))
    out.append(("其他", ["本計畫如有未盡事宜得隨時補充修正之。"]))
    return out


def _equipment_sections(ctx):
    """設備類（購置設備）章節。格式比照歷年購置案；金額與備註在附件概算表。"""
    bg = _end(ctx.background) if ctx.background.strip() else default_background(ctx)
    pu = _end(ctx.purpose) if ctx.purpose.strip() else default_purpose(ctx)
    org = [
        f"一、指導單位：{guide_units_text(ctx)}。",
        "二、主辦單位：臺東縣消防局。",
        f"三、承辦單位：{ctx.unit.strip()}。",
    ]
    if ctx.co_organizer.strip():
        org.append(f"四、協辦單位：{ctx.co_organizer.strip()}。")
    lines = []
    for n, it in enumerate(ctx.items, 1):
        no = _CN_PLAIN[n - 1] if n <= len(_CN_PLAIN) else str(n)
        use = f"：{it['use'].strip().rstrip('。')}" if it.get("use") else ""
        lines.append(f"{no}、{it['name']}{money(it['qty'])}{it['unit']}{use}。")
    lines.append(f"詳如{attachment_labels(ctx)[1]}。")
    out = [
        ("緣由", [bg]),
        ("目的", [pu]),
        ("辦理單位", org),
        ("設置地點", [f"{ctx.place.strip()}。"]),
        ("使用單位", [f"{ctx.audience.strip()}" + (f"，共計{ctx.headcount}人。" if ctx.headcount else "。")]),
        ("購置項目", lines),
    ]
    if ctx.end:
        out.append(("預計完成日期", [f"{roc_date(ctx.end)}前完成購置及驗收。"]))
    out.append(("購置經費", fund_paras(ctx)))
    out.append(("驗收及管理", ["設備購置完成後依規定辦理驗收，並列入財產管理，由" + ctx.unit.strip() + "指定專人保管維護。"]))
    if ctx.supervisor.strip():
        out.append(("督導考核", [_end(ctx.supervisor)]))
    out.append(("其他", ["本計畫如有未盡事宜得隨時補充修正之。"]))
    return out


def sections(ctx):
    """回傳計畫書章節 [(標題, [段落…])]。"""
    if ctx.plan_type == "equipment":
        return _equipment_sections(ctx)
    if ctx.plan_type == "activity":
        return _activity_sections(ctx)
    bg =_end(ctx.background) if ctx.background.strip() else default_background(ctx)
    pu = _end(ctx.purpose) if ctx.purpose.strip() else default_purpose(ctx)
    me = _end(ctx.method) if ctx.method.strip() else default_method(ctx)
    ru = ctx.rules.strip() or default_rules(ctx)

    org = [
        f"一、指導單位：{guide_units_text(ctx)}。",
        "二、主辦單位：臺東縣消防局。",
        f"三、承辦單位：{ctx.unit.strip()}。",
    ]
    if ctx.co_organizer.strip():
        org.append(f"四、協辦單位：{ctx.co_organizer.strip()}。")

    out = [
        ("緣由", [bg]),
        ("目的", [pu]),
        ("辦理單位", org),
        ("訓練日期及地點", [f"一、時間：{ctx.date_text}。", f"二、地點：{ctx.place.strip()}。"]),
        ("訓練方式", [me]),
        ("訓練對象", [f"{ctx.audience.strip()}" + (f"，共計{ctx.headcount}人。" if ctx.headcount else "。")]),
    ]
    if ctx.instructors.strip():
        out.append(("訓練師資", [_end(ctx.instructors)]))
    out += [
        ("訓練課程", ["詳如附件一。"]),
        ("訓練經費", fund_paras(ctx)),
        ("規定事項", ru.split("\n")),
    ]
    if ctx.supervisor.strip():
        out.append(("督導考核", [_end(ctx.supervisor)]))
    out.append(("其他", ["本計畫如有未盡事宜得隨時補充修正之。"]))
    return out


def budget_title(ctx):
    return f"臺東縣消防局辦理「{ctx.title2}」經費概算表"


def budget_note(ctx):
    if ctx.self_fund < -0.5:
        self_text = "—（補助金額超過總經費，請修正）"
    else:
        self_text = f"{money(ctx.self_fund)}元整"
    label = ctx.source_label if all(s_["kind"] == "councilor" for s_ in ctx.sources) else "補助款"
    return (f"說明：{label}：{money(ctx.subsidy)}元整　自籌款：{self_text}　"
            f"經費總計：新臺幣{money(ctx.total)}元整")


def markdown_preview(ctx):
    lines = [f"### {ctx.title1}", f"### 「{ctx.title2}」", ""]
    for i, (h, paras) in enumerate(sections(ctx)):
        lines.append(f"**{_CN_SECTION[i]}、{h}**")
        lines.append("")
        for p in paras:
            lines.append(p + "  ")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- 陳報單（送計畫時附上）
# 申請陳報單比照關山分隊：抬頭緊接「陳報單」、列印當日、字號留白、
# 案由、陳報內容三段（緣由、經費、敘獎；不編號、不另列檢陳）、敬會、簽核欄。
# 核銷陳報單不在這裡產生。
_COMPOUND_SURNAMES = ("歐陽", "司馬", "諸葛", "上官", "夏侯", "皇甫", "慕容", "東方", "南宮", "公孫", "尉遲",
                      "長孫", "司徒", "澹台", "令狐", "鍾離", "宇文")
SUBMISSION_DOC_NO = "消○○字第　　　號"
_AWARD_LEAD = "為激勵案內辛勞人員，籌劃本案各項相關行政事宜，俟全案完備結案後，依本局消防專業人員獎懲標準表，擬予以"
_TIME_SPAN = re.compile(
    r"(\d{1,2})\s*[:：]\s*(\d{2})\s*[－\-—–~～至到]+\s*(\d{1,2})\s*[:：]\s*(\d{2})")
_TIME_SPAN_CN = re.compile(
    r"(\d{1,2})\s*時(?:\s*(\d{1,2})\s*分)?\s*[至到－\-—–~～]+\s*(\d{1,2})\s*時(?:\s*(\d{1,2})\s*分)?")


def _tw(text):
    """顯示用：台東寫成臺東（資料欄位為與現行表單一致用「台」）。"""
    return str(text or "").strip().replace("台東", "臺東")


def org_title(ctx):
    """陳報單抬頭：臺東縣消防局＋大隊＋分隊。大隊帳號只有大隊；沒帶入單位時留空白給人填。"""
    bn, un = _tw(ctx.org_battalion), _tw(ctx.org_unit)
    if bn and un:
        return f"臺東縣消防局{bn}{un}"
    if bn:
        return f"臺東縣消防局{bn}"
    return "臺東縣消防局○○大隊○○分隊"


def plan_full_name(ctx):
    return ctx.title2


def _source_names(ctx):
    """來源說明，例：議員建議補助款、卑南鄉公所代表建議補助款。"""
    labels = []
    for src in ctx.sources:
        label = source_label_of(src)
        if label not in labels:
            labels.append(label)
    return "及".join(labels)


def _equipment_reason(ctx):
    """設備類主旨要簡述需求原因或目的。優先用緣由欄，沒填就用範本。"""
    reason = ctx.background.strip().rstrip("。")
    if reason:
        return reason.removeprefix("為")
    return f"充實{ctx.unit.strip()}救災及訓練所需設備，提升勤務效能"


def submission_print_date(today=None):
    """陳報單列印日期，月份、日期補零：中華民國115年09月08日。"""
    d = today or date.today()
    return f"中華民國{d.year - 1911}年{d.month:02d}月{d.day:02d}日"


def wan_yuan(n):
    """陳報單金額用阿拉伯數字的萬元寫法：20000 → 2萬元，97423 → 9萬7,423元。"""
    n = int(round(float(n or 0)))
    if n < 0:
        return "負" + wan_yuan(-n)
    wan, rest = divmod(n, 10000)
    if wan and rest:
        return f"{wan}萬{rest:,}元"
    if wan:
        return f"{wan}萬元"
    return f"{n:,}元"


def _filing_unit(ctx):
    """案由的送件單位。分隊帳號用分隊名，只有大隊時用大隊名。"""
    unit = _tw(ctx.org_unit)
    battalion = _tw(ctx.org_battalion)
    if unit:
        return unit
    if battalion:
        return battalion
    return "○○分隊"


def _yixiao_unit(ctx):
    """經費句的受補助單位。已寫義消就沿用，否則把分隊改成義消分隊。"""
    unit = _tw(ctx.unit)
    if not unit:
        return "○○義消分隊"
    if any(k in unit for k in ("義消", "防宣", "婦宣", "宣導")):
        return unit
    if unit.endswith("分隊"):
        return unit[:-2] + "義消分隊"
    return unit


def _fire_org_name(name, suffix):
    """簽核欄單位：關山分隊 → 關山消防分隊。已有「消防」則不重複。"""
    name = _tw(name)
    if not name:
        return f"○○消防{suffix}"
    if "消防" in name:
        return name
    for tail in ("分隊", "小隊", "大隊"):
        if name.endswith(tail):
            return name[:-len(tail)] + "消防" + tail
    return name + "消防" + suffix


def submission_signoff_units(ctx):
    """簽核欄左為分隊、右為大隊。"""
    return _fire_org_name(ctx.org_unit, "分隊"), _fire_org_name(ctx.org_battalion, "大隊")


def _plan_core(ctx):
    """「115年度山域搶救專業訓練活動」：年度＋活動名稱，不含「計畫」。"""
    return f"{ctx.year}年度{ctx.activity}" if ctx.activity else f"{ctx.year}年度"


def submission_subject(ctx):
    """主旨（比照 115 年大豐分隊陳報單）。
    活動、訓練類：有關本局辦理○○分隊所屬義消分隊「115年度○○活動」計畫案，陳請核示。
    設備類：有關本局辦理「115年度○○消防分隊購置○○」案，陳請核示。"""
    return f"有關本局辦理「{ctx.title2}」案，陳請核示。"


def _source_name(src):
    if src["kind"] == "councilor":
        return format_councilors(src["names"])
    return source_payer(src)


def _councilor_call(names):
    """陳報單用的議員稱呼：姓＋議員＋名，例：陳志峰 → 陳議員志峰；多位用「、」。"""
    raw = str(names or "").strip()
    if not raw:
        return "ＯＯ議員"
    out = []
    for part in re.split(r"[、,，;；/]+", raw):
        part = re.sub(r"\s*議員\s*$", "", part).strip()
        if not part:
            continue
        if re.fullmatch(r"[一-鿿]{2,4}", part):
            n = 2 if (len(part) >= 3 and part[:2] in _COMPOUND_SURNAMES) else 1
            out.append(f"{part[:n]}議員{part[n:]}")
        else:
            out.append(part + "議員")
    return "、".join(out) or "ＯＯ議員"


def _subsidy_pay_clause(src, unit, plan):
    """一筆補助來源：議員寫「由本縣○議員」，公所寫「由○○公所」。"""
    amount = wan_yuan(src["amount"])
    if src["kind"] == "rep":
        town = _township_name(src) or "○○公所"
        payer = f"由{town}"
    elif src["kind"] == "direct":
        payer = f"由{agency_name(src)}"
    else:
        payer = f"由本縣{_councilor_call(src['names'])}"
    return f"{payer}補助本局辦理{unit}{plan}，計新臺幣{amount}"


def _fund_sentence(ctx):
    """經費段：阿拉伯數字萬元。議員接在總經費後面；公所、自籌各成一句。"""
    unit = _yixiao_unit(ctx)
    plan = f"「{ctx.title2}」"
    councilors = [s for s in ctx.sources if s["kind"] == "councilor"]
    reps = [s for s in ctx.sources if s["kind"] != "councilor"]   # 代表建議與直接補助各成一句
    head = f"本案總經費計新臺幣{wan_yuan(ctx.total)}"
    if councilors:
        head += "，" + "，".join(_subsidy_pay_clause(s, "", plan) for s in councilors)
    sentences = [head]
    sentences.extend(_subsidy_pay_clause(s, "", plan) for s in reps)
    self_fund = max(ctx.self_fund, 0)
    if self_fund >= 0.5:
        sentences.append(f"其餘新臺幣{wan_yuan(self_fund)}由{unit}自籌")
    if len(sentences) == 1:
        text = sentences[0] + "；建請鈞長同意辦理。"
    else:
        text = "。".join(sentences) + "。建請鈞長同意辦理。"
    basis = str(getattr(ctx, "procurement_basis", "") or "").strip()
    if basis:
        text += "\n" + basis
    return text


def submission_attachments(ctx):
    """第三點檢陳資料（含份數）。計畫書本身已含概算表，不另列。設備類另附審核表與估價單。"""
    kind = "設備" if ctx.plan_type == "equipment" else "活動"
    if ctx.plan_type == "training":
        out = [f"{ctx.title2}（含課程表及經費概算表）1份"]
    elif ctx.plan_type == "equipment":
        out = [f"{ctx.title2}1份"]
    else:
        out = [f"{ctx.title2}（含{'流程表及' if ctx.courses else ''}經費概算表）1份"]
    if ctx.plan_type != "equipment" and (ctx.plan_type == "training" or ctx.roster):
        out.append("人員名冊1份")
    if any(s["kind"] == "councilor" for s in ctx.sources):
        out.append(f"臺東縣議員建議補助{kind}類案件建議表1份")
    towns = []
    for s in ctx.sources:
        if s["kind"] == "rep" and _township_name(s) not in towns:
            towns.append(_township_name(s))
    for town in towns:
        out.append(f"{town.removesuffix('公所')}代表建議補助{kind}類案件建議表1份")
    if ctx.plan_type == "equipment":
        out += ["審核表1份", "估價單2份"]
    if ctx.plan_type == "training":
        out.append("訓練安全計畫與檢核表1份")
    return out


# ---- 主辦單位：依業務權責分工。只有公所補捐的案件，不論類別都由大隊主辦（初審、複審、發文）。
# 同一計畫買不同類別的器材時，以金額較高的類別決定主辦科室。
LEAD_SECTIONS = ("民力運用及訓練科", "災害搶救科", "緊急救護科", "預防調查科", "資通作業科", "綜合企劃科")
LEAD_BATTALIONS = ("台東大隊", "成功大隊", "關山大隊", "大武大隊")
LEAD_UNITS = LEAD_SECTIONS + LEAD_BATTALIONS
# 陳報單上用全銜；案件系統與帳號用的名稱不變
LEAD_FULL_NAMES = {"綜合企劃科": "綜合企劃暨安全衛生科"}
GENERAL_AFFAIRS = "綜合企劃暨安全衛生科"
# 依序比對，先比到的算數（例如「無人機搜救」算資通作業科、「火災搶救宣導」算災害搶救科）
# 各科室承辦類別（業務權責分工）
LEAD_DUTIES = (
    ("民力運用及訓練科", "民力研習、環境教育活動、體能訓練器材購置"),
    ("災害搶救科", "救災專業訓練（火災搶救、山域、水域、繩索、車禍救助、特搜）、救災器材設備購置"),
    ("緊急救護科", "救護專業訓練、救護器材設備購置"),
    ("預防調查科", "宣導專業訓練、宣導器材購置"),
    ("資通作業科", "資通訊專業訓練、無線電及無人機器材購置"),
    ("綜合企劃科", "廳舍設備購置（冷氣、熱水器、電腦等）及工程類案件"),
)
LEAD_KEYWORDS = (
    ("緊急救護科", ("救護", "急救", "CPR", "AED", "擔架", "頸圈", "夾板", "長背板", "創傷", "傷患")),
    ("資通作業科", ("無線電", "對講機", "無人機", "空拍", "通訊", "資通", "網路")),
    ("災害搶救科", ("搶救", "救援", "救助", "車禍", "車救", "特搜", "搜救", "山域", "水域", "繩索", "吊帶",
                  "安全帶", "救生", "潛水", "破壞", "滅火", "火警", "消防衣", "呼吸器", "瞄子", "水帶", "頭盔",
                  "防火手套", "救災")),
    ("預防調查科", ("宣導", "防火", "預防", "住警器", "警報器", "火災調查", "防災教育")),
    ("民力運用及訓練科", ("民力", "研習", "環境教育", "體能", "健身", "重訓", "跑步機")),
    ("綜合企劃科", ("冷氣", "空調", "熱水器", "電腦", "筆電", "印表機", "事務機", "廳舍", "整建", "修繕", "整修",
                  "冰箱", "洗衣機", "烘衣機", "飲水機", "除濕機", "電視", "辦公", "桌", "椅", "床", "寢具", "櫃")),
)


def lead_display(lead):
    return LEAD_FULL_NAMES.get(lead, lead)


def is_battalion_lead(lead):
    return lead in LEAD_BATTALIONS


def only_township(ctx):
    """補助來源只有公所（代表建議款或公所直接補助）。"""
    return bool(ctx.sources) and all(is_township_source(s) for s in ctx.sources)


def applicant_battalion(ctx):
    """申請單位所屬大隊：先用登入帳號，沒有就由分隊名稱判斷。"""
    if ctx.org_battalion in LEAD_BATTALIONS:
        return ctx.org_battalion
    name = _tw(ctx.org_unit or ctx.unit).replace("義消", "").replace(" ", "").replace("　", "")
    for b in LEAD_BATTALIONS:
        if name == b or name.startswith(b.removesuffix("大隊")) and name.endswith("大隊"):
            return b
    try:
        import case_accounts
        for b, units in case_accounts.ORG.items():
            if name in units:
                return b
    except Exception:
        pass
    return ""


def lead_of_text(text):
    text = _tw(text)
    for dept, words in LEAD_KEYWORDS:
        if any(w in text for w in words):
            return dept
    return ""


def lead_suggestion(ctx):
    """系統建議的主辦單位，回傳 (單位, 理由)。分隊可在畫面改選。"""
    if only_township(ctx):
        b = applicant_battalion(ctx)
        return b, (f"本案只有公所補捐，不論類別都由{b}主辦（初審、複審、發文）。" if b
                   else "本案只有公所補捐，應由所屬大隊主辦，但無法判斷所屬大隊，請自行選擇。")
    theme = lead_of_text(ctx.name) or lead_of_text(ctx.purpose)   # 先看名稱，名稱看不出來才看目的
    if ctx.plan_type != "equipment":
        dept = theme or "民力運用及訓練科"
        why = (f"依活動名稱判斷屬{lead_display(dept)}業務。" if theme
               else "活動名稱看不出專業類別，先建議民力運用及訓練科，請依業務權責確認。")
        return dept, why
    sums = {}
    for item in ctx.items:
        dept = lead_of_text(item.get("name", "")) or theme or GENERAL_AFFAIRS_KEY
        sums[dept] = sums.get(dept, 0) + float(item.get("total") or 0)
    if not sums:
        dept = theme or GENERAL_AFFAIRS_KEY
        return dept, f"依計畫名稱判斷屬{lead_display(dept)}業務。"
    dept = max(sums, key=lambda k: sums[k])
    parts = "、".join(f"{lead_display(k)} {v:,.0f} 元" for k, v in sorted(sums.items(), key=lambda kv: -kv[1]))
    why = f"依器材類別金額：{parts}。同一補助案以金額較高的類別主辦。" if len(sums) > 1 else \
        f"器材屬{lead_display(dept)}業務。"
    return dept, why


GENERAL_AFFAIRS_KEY = "綜合企劃科"


def lead_unit(ctx):
    """實際採用的主辦單位：畫面有選就用選的，否則用系統建議。"""
    return ctx.lead_unit if ctx.lead_unit in LEAD_UNITS else lead_suggestion(ctx)[0]


def lead_findings(ctx):
    """主辦單位與補助來源不一致時的提醒（紅字，要改了才能定稿）。"""
    lead = lead_unit(ctx)
    if not ctx.sources:
        return []
    if not lead:
        return [("請選擇主辦單位", "陳報單第一個敬會單位就是主辦單位，請在「選擇主辦單位」步驟選擇。")]
    if only_township(ctx) and not is_battalion_lead(lead):
        return [("只有公所補捐，應由大隊主辦",
                 f"目前選的是{lead_display(lead)}。只有公所補捐的案件，不論類別都由所屬大隊主辦，請改選大隊。")]
    if only_township(ctx) and lead != applicant_battalion(ctx) and applicant_battalion(ctx):
        return [("主辦大隊不是申請單位所屬大隊",
                 f"申請單位屬{applicant_battalion(ctx)}，目前選的是{lead}。")]
    if not only_township(ctx) and is_battalion_lead(lead):
        return [("含縣府補助，應由局本部權責科室主辦",
                 f"目前選的是{lead}。款項來源有縣府（含議員建議款）或議會的案件，由本局權責科室審查及發文，請改選科室。")]
    return []


def issuing_note(ctx):
    """發文單位提醒：僅公所補助由大隊主辦發文；含縣府補助由局本部權責科室發文。"""
    lead = lead_unit(ctx)
    if is_battalion_lead(lead):
        return f"本案只有公所補助，由{lead}主辦（初審、複審、發文）。"
    if lead:
        return f"本案由{lead_display(lead)}主辦（審查及發文）。"
    if only_township(ctx):
        return "本案只有公所補助，依規定由大隊發文。"
    return "本案含縣府或議會補助，依規定由本局權責科室發文。"


# ---- 獎懲：人數、次數仍依「消防專業人員平時考核獎懲標準」，只改陳報單的起句。
AWARD_BASES = {"amount": "依爭取補助款金額", "days": "依活動辦理天數", "custom": "自行輸入", "none": "不敘獎"}


def award_by_amount(subsidy):
    """依爭取建議補助款總額度敘獎。未達兩萬元沒有獎勵額度，回傳空字串。"""
    s = float(subsidy or 0)
    if s >= 300000:
        label, who = "達三十萬元以上", "單位主管及承辦人記功1次；協辦人員(至多2名)嘉獎2次"
    elif s >= 100000:
        label, who = "達十萬元至三十萬元以下", "單位主管及承辦人嘉獎2次；協辦人員(至多2名)嘉獎2次"
    elif s >= 50000:
        label, who = "達五萬元至十萬元以下", "單位主管及承辦人嘉獎1次；協辦人員(至多2名)嘉獎1次"
    elif s >= 20000:
        label, who = "達兩萬元以上，未達五萬元", "承辦人嘉獎1次；協辦人員(至多2名)嘉獎1次"
    else:
        return ""
    return f"{_AWARD_LEAD}爭取建議補助款總額度{label}者{who}。"


def award_by_days(start, end):
    """依活動辦理時程及支援勤務天數敘獎。沒有日期回傳空字串。"""
    if not start or not end or end < start:
        return ""
    days = (end - start).days + 1
    if days >= 3:
        label, who = "達三日以上", "承辦人嘉獎2次；單位主管嘉獎2次；協辦人員嘉獎1次"
    elif days == 2:
        label, who = "在二日內", "承辦人嘉獎2次；單位主管嘉獎1次；協辦人員嘉獎1次"
    else:
        label, who = "在一日內", "承辦人嘉獎2次；單位主管嘉獎1次；協辦人員嘉獎1次"
    return f"{_AWARD_LEAD}活動辦理時程及支援勤務{label}者{who}。"


def award_lines(ctx):
    """自行輸入的敘獎額度明細。沒有填就回傳空清單。"""
    out = []
    for n, a in enumerate(ctx.awards[: len(_CN_PLAIN)]):
        out.append(f"（{_CN_PLAIN[n]}）{a['role']}（{a['count']}名）{a['kind']}{a['times']}次。")
    return out


def award_text(ctx):
    """敘獎段。未達標準或選擇不敘獎時回傳空字串，陳報單就省略這一段。"""
    basis = ctx.award_basis or ("custom" if ctx.awards else "none")
    if basis == "amount":
        return award_by_amount(ctx.subsidy)
    if basis == "days":
        return award_by_days(ctx.start, ctx.end) if ctx.plan_type != "equipment" else ""
    if basis == "custom" and ctx.awards:
        who = "、".join(f"{a['role']}{a['count']}名{a['kind']}{a['times']}次" for a in ctx.awards)
        return f"{_AWARD_LEAD}{who}。"
    return ""


def default_meet(ctx):
    """敬會單位的預設值（可在畫面修改）。第一個是主辦單位（負責審查及發文），
    綜合企劃暨安全衛生科與會計室不論設備類或活動類都固定加會：
    主辦單位（科室或○○大隊）、（訓練類加民力運用及訓練科：職安業務主辦科室）、綜合企劃暨安全衛生科、
    （有獎懲加人事室）、（超過 15 萬元加政風室）、會計室。"""
    lead = lead_unit(ctx)
    units = [lead_display(lead) or SAFETY_SECTION]
    if needs_safety_checklist(ctx) and SAFETY_SECTION not in units:
        units.append(SAFETY_SECTION)          # 訓練安全計畫與檢核表由民力運用及訓練科主管
    if GENERAL_AFFAIRS not in units:
        units.append(GENERAL_AFFAIRS)
    if award_breakdown(ctx):
        units.append("人事室")
    if ctx.total > PROCUREMENT_THRESHOLD:
        units.append("政風室")
    units.append("會計室")
    return "、".join(units)


def meet_text(ctx):
    text = ctx.meet.strip() or default_meet(ctx)
    if ctx.total > PROCUREMENT_THRESHOLD and "政風室" not in text:
        text = (text + "、政風室") if text else "政風室"
    return text


def _clock_label(hour, minute):
    hour, minute = int(hour), int(minute)
    if minute == 0:
        return f"{hour}時"
    return f"{hour}時{minute:02d}分"


def course_time_span(ctx):
    """課程表最早開始到最晚結束。沒有起迄時間就回傳空字串。"""
    spans = []
    for course in ctx.courses or []:
        text = str(course.get("time") or "")
        matched = list(_TIME_SPAN.finditer(text))
        if matched:
            for m in matched:
                spans.append(((int(m.group(1)), int(m.group(2))), (int(m.group(3)), int(m.group(4)))))
            continue
        for m in _TIME_SPAN_CN.finditer(text):
            spans.append(((int(m.group(1)), int(m.group(2) or 0)), (int(m.group(3)), int(m.group(4) or 0))))
    if not spans:
        return ""
    start = min(s[0] for s in spans)
    end = max(s[1] for s in spans)
    return _clock_label(*start) + "至" + _clock_label(*end)


def _submission_when(ctx):
    """爰訂於後面的日期與時間。沒有活動日期就空白。"""
    if not ctx.start or not ctx.end:
        return ""
    date_part = ctx.date_text
    if date_part.startswith("（"):
        date_part = ""
    return date_part + course_time_span(ctx)


def _reason_paragraph(ctx):
    """緣由。有日期就接到「爰訂於…辦理『計畫名稱』」。"""
    plan = f"「{ctx.title2}」"
    if ctx.background.strip():
        reason = ctx.background.strip().rstrip("。！？")
    elif ctx.plan_type == "equipment":
        reason = f"為{_equipment_reason(ctx)}"
    else:
        place = ctx.place.strip()
        where = f"於{place}" if place else ""
        reason = f"為辦理{ctx.unit.strip()}{ctx.activity or '本案'}{where}"
    when = _submission_when(ctx)
    if when:
        return f"{reason}，爰訂於{when}辦理{plan}。"
    return f"{reason}，辦理{plan}。"


def _yuan_zheng(n):
    """陳報單金額：新台幣20,160元整。"""
    return f"新台幣{int(round(float(n or 0))):,}元整"


def _person_call(names, title):
    """姓＋職稱＋名：黃治維 → 黃議員治維；陳孟伸 → 陳代表孟伸；多位用「、」。"""
    raw = str(names or "").strip()
    out = []
    for part in re.split(r"[、,，;；/]+", raw):
        part = re.sub(rf"\s*{title}\s*$", "", part).strip()
        if not part:
            continue
        if re.fullmatch(r"[一-鿿]{2,4}", part):
            n = 2 if (len(part) >= 3 and part[:2] in _COMPOUND_SURNAMES) else 1
            out.append(f"{part[:n]}{title}{part[n:]}")
        else:
            out.append(part + title)
    return "、".join(out) or f"ＯＯ{title}"


def _source_clause(src):
    """一筆補助來源（陳報單）：臺東縣議會議員黃治維建議縣府補助經費新台幣20,000元整；
    臺東縣臺東市民代表會代表陳孟伸建議臺東市公所補助新台幣30,000元整。"""
    if src["kind"] == "rep":
        town = _township_name(src)
        return f"{rep_full(src)}建議{town}補助{_yuan_zheng(src['amount'])}"
    if src["kind"] == "direct":
        return f"{agency_name(src)}補助經費{_yuan_zheng(src['amount'])}"
    return f"{councilor_full(src['names'])}建議縣府補助經費{_yuan_zheng(src['amount'])}"


def _filer_self(ctx):
    return "本分隊" if _tw(ctx.org_unit) or not _tw(ctx.org_battalion) else "本大隊"


def _submission_reason(ctx):
    """一、緣由。活動：本分隊為…，於（日期）（地點）辦理○○活動。設備：為…，擬購置○○，爰提報本需求案。"""
    text = (ctx.background.strip() or str(getattr(ctx, "purpose", "") or "").strip())
    text = re.sub(r"[，,]?\s*(特訂定本計畫|特訂定本計劃|特擬定本計畫|爰訂定本計畫)[。.]?$", "", text).rstrip("。．. ")
    if ctx.plan_type == "equipment":
        reason = text or f"為{_equipment_reason(ctx)}"
        if not reason.startswith("為"):
            reason = "為" + reason
        return f"{reason}，擬{ctx.activity}，爰提報本需求案。"
    lead = _filer_self(ctx)
    if text:
        reason = lead + (text if text.startswith("為") else "為" + text)
    else:
        reason = f"{lead}為辦理{ctx.activity}"
    when = ctx.date_text if ctx.start and ctx.end else ""
    place = ctx.place.strip()
    return f"{reason}，於{when}{place}辦理{ctx.activity}。" if (when or place) else f"{reason}，辦理{ctx.activity}。"


def _submission_fund(ctx):
    """二、經費。活動：辦理本案所需經費計約新台幣○元整，擬由…，餘不足經費自籌（詳經費概算表）。
    設備：辦理本案所需（品項數量），經費合計約新台幣○元整，擬由…（詳建議表）。"""
    clauses = "及".join(_source_clause(s) for s in ctx.sources if s["amount"] > 0)
    if ctx.plan_type == "equipment":
        things = "、".join(f"{i['name']}{_qty_text(i['qty'])}{i['unit']}" for i in ctx.items)
        head = f"辦理本案所需{things}，經費合計約{_yuan_zheng(ctx.total)}" if things else f"辦理本案所需經費合計約{_yuan_zheng(ctx.total)}"
        tail = "（詳建議表）"
    else:
        head = f"辦理本案所需經費計約{_yuan_zheng(ctx.total)}"
        tail = "（詳經費概算表）"
    basis = str(getattr(ctx, "procurement_basis", "") or "").strip()
    if is_multi_source(ctx):
        srcs = paying_sources(ctx)
        subs = [f"（{_CN_PLAIN[n]}）{_source_clause(src)}。" for n, src in enumerate(srcs)]
        if ctx.self_fund >= 0.5:
            subs.append(f"（{_CN_PLAIN[len(srcs)]}）餘不足經費{_yuan_zheng(ctx.self_fund)}自籌。")
        text = f"{head}，本案同時向多個機關申請補（捐）助，經費來源計{len(srcs)}筆如下{tail}，同一項目不重複申請補助："
        if basis:
            subs.append(basis)
        return text, subs
    text = head
    if clauses:
        text += f"，擬由{clauses}"
    if ctx.self_fund >= 0.5:
        text += "，餘不足經費自籌"
    text += tail + "。"
    if basis:
        text += basis
    return text, []


def _qty_text(q):
    q = float(q or 0)
    return str(int(q)) if q.is_integer() else f"{q:g}"


def submission_attachment_names(ctx):
    """三、檢陳的資料名稱（不含份數，最後統一寫「等資料各1份」）。"""
    kind = "工程或設備" if ctx.plan_type == "equipment" else "活動"
    names = [f"臺東縣消防局辦理「{ctx.title2}」", "經費概算表"]
    towns = []
    for s in ctx.sources:
        if s["kind"] == "rep" and _township_name(s) not in towns:
            towns.append(_township_name(s))
    if ctx.plan_type == "equipment":
        names += [f"{t}計畫申請表(含計畫書及經費概算表)" for t in towns]
        names += ["估價單", "設備類案件申請審核表", "公職人員利益衝突迴避法之身分關係揭露表", "辦公處所（內、外、門牌）照片"]
    else:
        if ctx.courses:
            names.append("課程表" if ctx.plan_type == "training" else "流程表")
        if ctx.plan_type == "training" or ctx.roster:
            names.append("人員名冊")
    if any(s["kind"] == "councilor" for s in ctx.sources):
        names.append(f"臺東縣議員建議補助{kind}類案件建議表")
    for t in towns:
        names.append(f"{ctx.year}年{t.removesuffix('公所')}代表建議補助活動、工程或設備類案件建議表")
    if ctx.plan_type == "training":
        names.append("臺東縣消防局訓練安全計畫與檢核表")
    return names


def _submission_attach_sentence(ctx):
    names = submission_attachment_names(ctx)
    joined = names[0] if len(names) == 1 else "、".join(names[:-1]) + "及" + names[-1]
    return f"檢陳{joined}等資料各1份。"


def award_breakdown(ctx):
    """獎懲明細 [(職務, 人數, 獎別, 次數)]，依單位主管、承辦人員、協辦人員排列。沒有就回傳空清單。"""
    basis = ctx.award_basis or ("custom" if ctx.awards else "none")
    if basis == "amount":
        s = float(ctx.subsidy or 0)
        if s >= 300000:
            return [("單位主管", 1, "記功", 1), ("承辦人員", 1, "記功", 1), ("協辦人員", 2, "嘉獎", 2)]
        if s >= 100000:
            return [("單位主管", 1, "嘉獎", 2), ("承辦人員", 1, "嘉獎", 2), ("協辦人員", 2, "嘉獎", 2)]
        if s >= 50000:
            return [("單位主管", 1, "嘉獎", 1), ("承辦人員", 1, "嘉獎", 1), ("協辦人員", 2, "嘉獎", 1)]
        if s >= 20000:
            return [("承辦人員", 1, "嘉獎", 1), ("協辦人員", 2, "嘉獎", 1)]
        return []
    if basis == "days":
        if ctx.plan_type == "equipment" or not ctx.start or not ctx.end or ctx.end < ctx.start:
            return []
        lead = 2 if (ctx.end - ctx.start).days + 1 >= 3 else 1
        return [("單位主管", 1, "嘉獎", lead), ("承辦人員", 1, "嘉獎", 2), ("協辦人員", 2, "嘉獎", 1)]
    if basis == "custom" and ctx.awards:
        return [(a["role"], a["count"], a["kind"], a["times"]) for a in ctx.awards]
    return []


SUBMISSION_AWARD_LEAD = "本案辦理完竣相關出力人員依本局「消防專業人員獎懲標準表」規定辦理獎懲作業。"


def submission_close(ctx):
    if any(s["kind"] == "councilor" for s in ctx.sources):
        return "陳核後移請業務單位依規定程序辦理後續建議表用印暨發文報府彙核等相關事宜。"
    return "陳核後移請業務單位依規定程序辦理後續建議表用印暨發文等相關事宜。"


def submission_sections(ctx):
    """陳報內容各點 [(編號, 本文, [子項])]：緣由、經費、檢陳資料、獎懲（有才列）、陳核後辦理。"""
    parts = [(_submission_reason(ctx), []), _submission_fund(ctx), (_submission_attach_sentence(ctx), [])]
    award = award_breakdown(ctx)
    if award:
        subs = [f"（{_CN_PLAIN[n]}）{role}{count}名：{kind}{times}次。" for n, (role, count, kind, times) in
                enumerate(award[: len(_CN_PLAIN)])]
        parts.append((SUBMISSION_AWARD_LEAD, subs))
    parts.append((submission_close(ctx), []))
    return [(f"{_CN_PLAIN[n]}、", text, subs) for n, (text, subs) in enumerate(parts)]


def submission_body(ctx):
    """陳報內容逐行文字（含編號與獎懲子項）。"""
    out = []
    for no, text, subs in submission_sections(ctx):
        out.append(no + text)
        out.extend(subs)
    return out


def submission_signoff_labels(ctx):
    """簽核欄：承辦人、分隊長、大隊長。大隊自己送件時中間改為單位主管。"""
    return ["承辦人", "分隊長" if _tw(ctx.org_unit) or not _tw(ctx.org_battalion) else "單位主管", "大隊長"]


def submission_markdown(ctx):
    lines = ([f"案件編號：{ctx.case_no}", ""] if ctx.case_no else [])
    lines += [f"**{org_title(ctx)}陳報單**　　{submission_print_date()}　{SUBMISSION_DOC_NO}", "",
              f"**主旨**：{submission_subject(ctx)}", "", "**陳報內容**：", ""]
    lines += [line + "  " for line in submission_body(ctx)]
    lines += ["", f"敬會　{meet_text(ctx).replace('、', '　　')}", "", "敬陳　局長", "",
              "　　".join(submission_signoff_labels(ctx))]
    return "\n".join(lines)


# ---------------------------------------------------------------- Word
def _kai_default(doc, size=14):
    """整份文件預設字型改成標楷體（含空白欄位、段落標記與之後手動輸入的文字），並拿掉佈景主題字型。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt
    styles = doc.styles.element
    targets = []
    defaults = styles.find(qn("w:docDefaults"))
    if defaults is not None:
        rpr_default = defaults.find(qn("w:rPrDefault"))
        if rpr_default is not None and rpr_default.find(qn("w:rPr")) is not None:
            targets.append(rpr_default.find(qn("w:rPr")))
    for style in doc.styles:
        if style.type == 1 or getattr(style, "font", None) is not None:   # 段落與字元樣式
            try:
                targets.append(style.element.get_or_add_rPr())
            except AttributeError:
                pass
    for rpr in targets:
        if rpr.find(qn("w:rFonts")) is None:
            rpr.insert(0, OxmlElement("w:rFonts"))
    for rfonts in styles.iter(qn("w:rFonts")):
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            rfonts.attrib.pop(qn(attr), None)
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rfonts.set(qn(attr), "標楷體")
    doc.styles["Normal"].font.size = Pt(size)


def _set_font(run, size=14, bold=False, name="標楷體"):
    from docx.oxml.ns import qn
    run.font.name = name
    run.font.size = __import__("docx").shared.Pt(size)
    run.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        from docx.oxml import OxmlElement
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), name)
    rfonts.set(qn("w:cs"), name)


def _para(doc, text, size=14, bold=False, align=None, indent=None, space_after=6):
    from docx.shared import Pt, Cm
    p = doc.add_paragraph()
    r = p.add_run(text)
    _set_font(r, size, bold)
    if align:
        p.alignment = align
    if indent is not None:
        p.paragraph_format.left_indent = Cm(indent)
    p.paragraph_format.space_after = Pt(space_after)
    return p


def _table(doc, header, rows, widths=None, size=12):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        r = c.paragraphs[0].add_run(h)
        _set_font(r, size, True)
        c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            r = cells[i].paragraphs[0].add_run(str(v))
            _set_font(r, size)
    if widths:
        from docx.shared import Cm
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    return t


def _case_no_header(doc, ctx):
    """每一頁右上角印案件編號（登錄後才有）。"""
    if not ctx.case_no:
        return
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    for section in doc.sections:
        p = section.header.paragraphs[0]
        p.text = ""
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _set_font(p.add_run(f"案件編號：{ctx.case_no}"), 11, True)


def build_docx(ctx):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm

    doc = Document()
    _kai_default(doc)
    _case_no_header(doc, ctx)
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(2.0)

    _para(doc, ctx.title1, 18, True, WD_ALIGN_PARAGRAPH.CENTER, space_after=0)
    _para(doc, f"「{ctx.title2}」", 18, True, WD_ALIGN_PARAGRAPH.CENTER, space_after=12)

    for i, (h, paras) in enumerate(sections(ctx)):
        _para(doc, f"{_CN_SECTION[i]}、{h}：", 14, True, space_after=2)
        for p in paras:
            _para(doc, p, 14, indent=1.0, space_after=4)

    sched_label, budget_label, roster_label = attachment_labels(ctx)
    course_label = ctx.name_for_title
    if sched_label:
        doc.add_page_break()
        _para(doc, sched_label, 12)
        if ctx.plan_type == "activity":
            _para(doc, f"{ctx.year}年{ctx.unit.strip()}{ctx.activity}流程表", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
            header, widths = ["日期", "時間", "活動內容", "負責人員／講師"], [3.4, 3.2, 6.4, 3.6]
            note = ("備註：一、活動地點：" + ctx.place.strip() + "。二、各項活動流程得視現場環境、天候及實際辦理情形適時調整。")
        else:
            _para(doc, f"{ctx.year}年{ctx.unit.strip()}{course_label}訓練課程表", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
            header, widths = ["日期", "時間", "課程內容", "教官／講師"], [3.4, 3.2, 6.4, 3.6]
            note = ("備註：一、訓練地點：" + ctx.place.strip() + "。二、各項訓練課程得視現場環境、天候及實際訓練情形適時調整。")
        _table(doc, header,
               [[roc_date(c["date"]) if c.get("date") else "", c.get("time", ""), c.get("content", ""), c.get("teacher", "")]
                for c in ctx.courses],
               widths)
        _para(doc, note, 12)

    doc.add_page_break()
    _para(doc, budget_label, 12)
    _para(doc, budget_title(ctx), 16, True, WD_ALIGN_PARAGRAPH.CENTER)
    rows = [[n + 1, it["name"], money(it["qty"]), it["unit"], money(it["price"]), money(it["total"]), it["remark"]]
            for n, it in enumerate(ctx.items)]
    rows.append(["", "合計", "", "", "", money(ctx.total), "單位：元"])
    t = _table(doc, ["項次", "項目", "數量", "單位", "單價", "合計", "備註（用途及經費來源）"], rows,
               [1.2, 3.0, 1.4, 1.2, 1.8, 2.0, 6.0], 11)
    if meal_over_cap(ctx):
        from docx.shared import RGBColor
        for n, it in enumerate(ctx.items, 1):
            if it["kind"] in MEAL_KINDS:
                run = t.rows[n].cells[6].paragraphs[0].add_run(MEAL_CAP_NOTE)
                _set_font(run, 11)
                run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    _para(doc, budget_note(ctx), 12)

    roster = [r for r in ctx.roster if str(r.get("name") or "").strip()]
    if roster:
        doc.add_page_break()
        _para(doc, roster_label, 12)
        roster_word = "參加人員名冊" if ctx.plan_type == "activity" else "參訓名冊"
        _para(doc, f"{ctx.year}年{ctx.unit.strip()}{course_label}{roster_word}", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
        _table(doc, ["編號", "單位", "職稱", "姓名"],
               [[n + 1, r.get("unit", ""), r.get("title", ""), r.get("name", "")] for n, r in enumerate(roster)],
               [1.5, 5.0, 4.0, 4.0])

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _fill_cell(cell, lines, size=14, bold=False, align=None):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    cell.text = ""
    first = True
    for line in lines:
        p = cell.paragraphs[0] if first else cell.add_paragraph()
        first = False
        if align:
            p.alignment = align
        _set_font(p.add_run(line), size, bold)


def _no_table_borders(table):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tbl = table._tbl
    tbl_pr = tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        el.set(qn("w:sz"), "0")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "auto")
        borders.append(el)
    tbl_pr.append(borders)


def _cell_span(cell, n):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    pr = cell._tc.get_or_add_tcPr()
    for old in pr.findall(qn("w:gridSpan")):
        pr.remove(old)
    if n > 1:
        e = OxmlElement("w:gridSpan")
        e.set(qn("w:val"), str(n))
        pr.append(e)


def _cell_valign(cell, where="center"):
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT as V
    cell.vertical_alignment = {"center": V.CENTER, "top": V.TOP}[where]


def _row_height(row, cm):
    from docx.enum.table import WD_ROW_HEIGHT_RULE
    from docx.shared import Cm
    row.height = Cm(cm)
    row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST


RED_ON, RED_OFF = "\ue000", "\ue001"     # 紅字記號：中間的字寫成紅色（核銷附件提醒核對計畫名稱）


def _red_pieces(text):
    """「甲\ue000乙\ue001丙」→ [(甲, False), (乙, True), (丙, False)]。"""
    out, rest = [], str(text)
    while RED_ON in rest:
        pre, rest = rest.split(RED_ON, 1)
        mid, rest = rest.split(RED_OFF, 1) if RED_OFF in rest else (rest, "")
        if pre:
            out.append((pre, False))
        out.append((mid, True))
    if rest or not out:
        out.append((rest, False))
    return out


def _cell_lines(cell, lines, size=14, bold=False, align=None, hanging_cm=0.0, exact_pt=22):
    """把文字一行一段寫進儲存格。hanging_cm 是凸排（「一、」後面的字對齊）。"""
    from docx.shared import Cm, Pt
    from docx.enum.text import WD_LINE_SPACING
    cell.text = ""
    first = True
    for line in lines:
        para = cell.paragraphs[0] if first else cell.add_paragraph()
        first = False
        if isinstance(line, tuple):
            text, indent = line
        else:
            text, indent = line, hanging_cm
        for piece, red in _red_pieces(text):
            run = para.add_run(piece)
            _set_font(run, size, bold)
            if red:
                from docx.shared import RGBColor
                run.font.color.rgb = RGBColor(0xFF, 0, 0)
        pf = para.paragraph_format
        if align is not None:
            para.alignment = align
        if indent:
            pf.left_indent = Cm(indent)
            pf.first_line_indent = Cm(-indent)
        pf.space_before = pf.space_after = Pt(0)
        if exact_pt:
            pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            pf.line_spacing = Pt(exact_pt)


def build_submission_docx(ctx, heading=None, subject=None, sections=None, meet_units=None, print_date=None,
                          doc_no=None, signoff=None):
    """申請陳報單 Word，比照 115 年大豐分隊陳報單：A4、一張 7 欄表格；
    抬頭＋日期＋字號、主旨、陳報內容（一～五點，含敬會）、敬陳局長、承辦人／分隊長／大隊長簽核欄。
    核銷陳報單用同一版面，傳入 heading、subject、sections、meet_units 等覆蓋內容。"""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A
    from docx.shared import Cm

    doc = Document()
    _kai_default(doc)
    _case_no_header(doc, ctx)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(1.3)

    widths = [0.94, 1.5, 3.25, 2.25, 3.5, 2.0, 3.54]
    t = doc.add_table(rows=6, cols=7)
    t.style = "Table Grid"
    t.autofit = False
    from docx.oxml.ns import qn
    for g, w in zip(t._tbl.tblGrid.iter(qn("w:gridCol")), widths):
        g.set(qn("w:w"), str(int(w * 567)))
    for row in t.rows:
        for c, w in zip(row.cells, widths):
            c.width = Cm(w)

    # 抬頭（跨兩列）＋日期、字號
    title = t.cell(0, 0).merge(t.cell(1, 4))
    _cell_lines(title, [heading or f"{org_title(ctx)}陳報單"], 18, True, A.CENTER, exact_pt=0)
    _cell_valign(title)
    date_cell = t.cell(0, 5).merge(t.cell(0, 6))
    no_cell = t.cell(1, 5).merge(t.cell(1, 6))
    _cell_lines(date_cell, [print_date or submission_print_date()], 12, False, A.DISTRIBUTE, exact_pt=0)
    _cell_lines(no_cell, [doc_no or SUBMISSION_DOC_NO], 12, False, A.DISTRIBUTE, exact_pt=0)
    _cell_valign(date_cell)
    _cell_valign(no_cell)

    # 主旨
    _cell_lines(t.cell(2, 0), ["主旨"], 14, False, A.CENTER, exact_pt=0)
    _cell_valign(t.cell(2, 0))
    subj = t.cell(2, 1).merge(t.cell(2, 6))
    _cell_lines(subj, [subject or submission_subject(ctx)], 14, False, A.JUSTIFY, exact_pt=22)
    _cell_valign(subj)
    _row_height(t.rows[2], 1.54)

    # 陳報內容
    _cell_lines(t.cell(3, 0), ["陳", "報", "內", "容"], 14, False, A.CENTER, exact_pt=0)
    _cell_valign(t.cell(3, 0))
    body = t.cell(3, 1).merge(t.cell(3, 6))
    lines = []
    for no, text, subs in (sections if sections is not None else submission_sections(ctx)):
        lines.append((no + text, 0.99))
        lines.extend((sub, 0) for sub in subs)
    lines.append(("", 0))
    units = list(meet_units) if meet_units else meet_text(ctx).split("、")
    gap = "　　" if len(units) <= 3 else "　"
    lines.append(("敬會" + gap + gap.join(units), 0))
    _cell_lines(body, lines, 14, False, A.JUSTIFY, exact_pt=22)
    _row_height(t.rows[3], 18.44)

    # 敬陳 局長
    respect = t.cell(4, 0).merge(t.cell(4, 6))
    _cell_lines(respect, [("敬陳", 0), ("　　局長", 0)], 14, False, A.LEFT, exact_pt=0)
    _cell_valign(respect)
    _row_height(t.rows[4], 2.22)

    # 簽核欄：承辦人（跨兩欄）、空白、分隊長、空白、大隊長、空白
    labels = list(signoff) if signoff else submission_signoff_labels(ctx)
    first = t.cell(5, 0).merge(t.cell(5, 1))
    for cell, text in ((first, labels[0]), (t.cell(5, 3), labels[1]), (t.cell(5, 5), labels[2])):
        _cell_lines(cell, [text], 14, False, A.CENTER, exact_pt=0)
        _cell_valign(cell)
    _row_height(t.rows[5], 1.48)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- Excel
def build_xlsx(ctx):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, Side
    wb = Workbook()
    ws = wb.active
    ws.title = "經費概算表"
    if ctx.case_no:
        ws.oddHeader.right.text = f"案件編號：{ctx.case_no}"
    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    ws.merge_cells("A1:G1")
    ws["A1"] = budget_title(ctx)
    ws["A1"].font = Font(name="標楷體", size=14, bold=True)
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 36
    head = ["項次", "項目", "數量", "單位", "單價", "合計", "備註（用途及經費來源）"]
    for c, h in enumerate(head, 1):
        cell = ws.cell(row=2, column=c, value=h)
        cell.font = Font(name="標楷體", bold=True)
        cell.alignment = Alignment(horizontal="center")
        cell.border = border
    r = 3
    over_cap = meal_over_cap(ctx)
    for n, it in enumerate(ctx.items, 1):
        remark = it["remark"]
        if over_cap and it["kind"] in MEAL_KINDS:
            from openpyxl.cell.rich_text import CellRichText, TextBlock
            from openpyxl.cell.text import InlineFont
            remark = CellRichText(*( [remark] if remark else []),
                                  TextBlock(InlineFont(rFont="標楷體", color="C00000"), MEAL_CAP_NOTE))
        vals = [n, it["name"], it["qty"], it["unit"], it["price"], f"=C{r}*E{r}", remark]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.font = Font(name="標楷體")
            cell.border = border
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            if c in (3, 5, 6):
                cell.number_format = "#,##0"
        r += 1
    ws.cell(row=r, column=2, value="合計").font = Font(name="標楷體", bold=True)
    ws.cell(row=r, column=6, value=f"=SUM(F3:F{r - 1})").number_format = "#,##0"
    ws.cell(row=r, column=7, value="單位：元")
    for c in range(1, 8):
        ws.cell(row=r, column=c).border = border
    ws.merge_cells(start_row=r + 1, start_column=1, end_row=r + 1, end_column=7)
    ws.cell(row=r + 1, column=1, value=budget_note(ctx)).font = Font(name="標楷體")
    for col, w in zip("ABCDEFG", [6, 22, 8, 8, 10, 12, 52]):
        ws.column_dimensions[col].width = w

    if has_schedule_attachment(ctx):
        activity = ctx.plan_type == "activity"
        ws2 = wb.create_sheet("活動流程表" if activity else "課程表")
        head2 = ["日期", "時間", "活動內容", "負責人員／講師"] if activity else ["日期", "時間", "課程內容", "教官／講師"]
        for c, h in enumerate(head2, 1):
            ws2.cell(row=1, column=c, value=h).font = Font(name="標楷體", bold=True)
        for n, cr in enumerate(ctx.courses, 2):
            ws2.cell(row=n, column=1, value=roc_date(cr["date"]) if cr.get("date") else "")
            ws2.cell(row=n, column=2, value=cr.get("time", ""))
            ws2.cell(row=n, column=3, value=cr.get("content", ""))
            ws2.cell(row=n, column=4, value=cr.get("teacher", ""))
            for col in range(1, 5):
                ws2.cell(row=n, column=col).font = Font(name="標楷體")
        for col, w in zip("ABCD", [16, 18, 40, 18]):
            ws2.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def example_inputs(today=None):
    """載入範例用的完整資料。必填欄位都有值，且開始日落在 1 個月又 1 週之後。"""
    today = today or date.today()
    start = today + timedelta(days=45)
    return {
        "unit": "達仁義消分隊",
        "name": "繩索救助訓練",
        "year": roc_year(today),
        "start": start,
        "end": start,
        "place": "達仁分隊訓練廣場",
        "audience": "本大隊所屬達仁義消人員（含教官團）",
        "headcount": 30,
        "co_organizer": "",
        "councilors": "王議員",
        "instructors": "由本分隊具備陸域救助訓練教官或助教資格之人員組成",
        "supervisor": "本大隊大隊長、副大隊長隨時督導考核",
        "subsidy": 20000,
        "items": [
            {"name": "便當", "kind": "餐費", "qty": 60, "unit": "份", "price": 100, "use": "供訓練人員中餐及晚餐"},
            {"name": "棚架", "kind": "一般", "qty": 2, "unit": "式", "price": 3500, "use": "供訓練人員休息使用"},
            {"name": "礦泉水", "kind": "一般", "qty": 10, "unit": "箱", "price": 150, "use": "供訓練人員飲用"},
            {"name": "救助吊帶", "kind": "一般", "qty": 5, "unit": "條", "price": 2200, "use": "供繩索救援確保訓練人員安全"},
        ],
        "courses": [
            {"date": start, "time": "08:10－09:00", "content": "學員簽到", "teacher": "分隊幹部"},
            {"date": start, "time": "09:10－12:00", "content": "繩索救助基礎操作", "teacher": "訓練教官"},
            {"date": start, "time": "13:30－16:30", "content": "確保系統實務演練", "teacher": "訓練教官"},
        ],
    }


def context_from_inputs(data, plan_type="training"):
    """把 example_inputs／case_inputs 的資料轉成 PlanContext。"""
    srcs = normalize_sources(data.get("sources"), data["councilors"], data["subsidy"])
    subsidy = sum(src["amount"] for src in srcs)
    return PlanContext(
        plan_type=plan_type,
        unit=data["unit"],
        year=data["year"],
        name=data["name"],
        start=data["start"],
        end=data["end"],
        place=data["place"],
        audience=data["audience"],
        headcount=data["headcount"],
        method=data.get("method", ""),
        instructors=data["instructors"],
        co_organizer=data["co_organizer"],
        supervisor=data["supervisor"],
        councilors=data["councilors"],
        subsidy=subsidy,
        sources=srcs if data.get("sources") else [],
        awards=data.get("awards", []),
        meet=data.get("meet", ""),
        items=normalize_items(data["items"], subsidy=subsidy, sources=srcs),
        courses=data["courses"],
        roster=[],
        background=data.get("background", ""),
        purpose=data.get("purpose", ""),
        rules=data.get("rules", ""),
        procurement_basis=data.get("procurement_basis", ""),
        equipment_quote=bool(data.get("equipment_quote", plan_type == "equipment" and data.get("key"))),
        equipment_review_form=bool(data.get("equipment_review_form", plan_type == "equipment" and data.get("key"))),
        equipment_disclosure=bool(data.get("equipment_disclosure", plan_type == "equipment" and data.get("key"))),
        equipment_photos=bool(data.get("equipment_photos", plan_type == "equipment" and data.get("key"))),
    )


def item_examples(plan_type):
    """歷史案例裡出現過的概算項目（依品名去重），供畫面一鍵加入整列範例。設備類只給設備購置項目。"""
    plan_cases = _load_plan_cases()
    today = date.today()
    seen, out = set(), []
    for key in plan_cases.CASE_KEYS:
        data = plan_cases.build_case(key, today)
        for it in data["items"]:
            is_equip = it["kind"] == "設備購置"
            if (plan_type == "equipment") != is_equip or it["name"] in seen:
                continue
            seen.add(it["name"])
            out.append(dict(it))
    return out


def example_context(today=None):
    return context_from_inputs(example_inputs(today))


def _load_plan_cases():
    """載入歷史案例模組。長時間執行的程序可能留著舊版，檔案有更新就重新載入。"""
    import importlib
    import os
    import plan_cases

    stamp = os.path.getmtime(plan_cases.__file__)
    if getattr(plan_cases, "_loaded_stamp", None) != stamp:
        plan_cases = importlib.reload(plan_cases)
        plan_cases._loaded_stamp = stamp
    return plan_cases


def case_list(plan_type):
    """某計畫類型可載入的歷史案例 [(key, label, summary)]。目前只有活動類有案例。"""
    plan_cases = _load_plan_cases()
    today = date.today()
    out = []
    for key in plan_cases.CASE_KEYS:
        data = plan_cases.build_case(key, today)
        if data["plan_type"] == plan_type:
            out.append((key, data["label"], data["summary"]))
    return out


def case_inputs(key, today=None):
    """歷史案例的完整輸入資料（去識別化）。開始日落在 1 個月又 1 週之後，年度為今年。"""
    plan_cases = _load_plan_cases()
    today = today or date.today()
    data = plan_cases.build_case(key, today + timedelta(days=45))
    data["year"] = roc_year(today)
    return data


def case_context(key, today=None):
    data = case_inputs(key, today)
    return context_from_inputs(data, data["plan_type"])


# ---- 補捐單（臺東縣議員建議補助案件建議表）範例 ----
AGENCY_FULL_NAME = "臺東縣消防局"
AGENCY_TAX_ID = "93501824"
SEAL_NOTE = "本欄留白：陳報單批核完畢後，由承辦科室（承辦大隊）至發文處用印"


def suggestion_form_title(ctx):
    """活動類、訓練類用活動類建議表；設備類用工程或設備類（資本門）建議表。"""
    if ctx.plan_type == "equipment":
        return "臺東縣議員建議補助工程或設備類(資本門)案件建議表"
    return "臺東縣議員建議補助活動類案件建議表"


def suggestion_form_sources(ctx):
    """一位議員一張補捐單（同一計畫有幾位議員就有幾張，案件名稱都一樣）。只有公所補捐時沒有這張表。"""
    return [s_ for s_ in ctx.sources if s_["kind"] == "councilor"]   # 直接補助沒有補捐單


def suggestion_form_rows(ctx):
    """補捐單各欄要填什麼：(欄位, 填寫內容, 說明)。"""
    return [
        ("申請單位名稱／全銜", AGENCY_FULL_NAME, "只能填「臺東縣消防局」，不可填大隊、分隊名稱。"),
        ("申請單位扣繳統一編號", AGENCY_TAX_ID, "固定 93501824。"),
        ("申請補助案件名稱", ctx.title2,
         "必須與計畫名稱完全一致，只寫單位別、年度、活動或採購類別；不可寫「臺東縣消防局○○大隊○○分隊辦理」。"),
        ("議員建議補助經費", "", "向議員索取建議表時，議員會填妥金額，不必填寫。"),
        ("申請單位聯絡人姓名", ctx.contact_name.strip(), "填承辦人。"),
        ("申請單位聯絡電話", ctx.contact_phone.strip(), "填分隊電話。"),
        ("申請單位通訊地址", ctx.contact_address.strip(), "填分隊地址（含郵遞區號）。"),
        ("申請單位關防及其負責人印章", "", "必須空白。陳報單批核完畢後，由承辦科室（承辦大隊）至發文處用印。"),
    ]


def suggestion_form_markdown(ctx):
    srcs = suggestion_form_sources(ctx)
    if not srcs:
        return ("本案沒有議員建議補助，沒有議員建議表（補捐單）。代表建議款請依各公所申請表格式填寫，案件名稱一樣要與計畫名稱一致；"
                "縣府、公所或議會直接補助沒有補捐單。")
    lines = [f"**{suggestion_form_title(ctx)}**（共 {len(srcs)} 張：" +
             "、".join(_councilor_call(s_["names"]) for s_ in srcs) + "，每位議員一張）", "",
             "| 欄位 | 填寫內容 | 說明 |", "| --- | --- | --- |"]
    for k, v, why in suggestion_form_rows(ctx):
        lines.append(f"| {k} | {v or '（空白）'} | {why} |")
    return "\n".join(lines)


def _red_run(para, text, size=11):
    from docx.shared import RGBColor
    run = para.add_run(text)
    _set_font(run, size, False)
    run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    return run


def build_suggestion_form_docx(ctx):
    """補捐單範例 Word：每位議員一頁，欄位位置比照縣府建議表。分隊要填的欄位已帶入，
    議員建議補助經費、議員簽章、申請單位關防留白，紅字是填寫說明（列印送件前請刪除或改用議員提供的正本）。"""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A
    from docx.enum.text import WD_BREAK
    from docx.shared import Cm
    from docx.oxml.ns import qn

    srcs = suggestion_form_sources(ctx)
    if not srcs:
        return None
    doc = Document()
    _kai_default(doc)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin = sec.bottom_margin = Cm(1.5)
    rows = {k: v for k, v, _ in suggestion_form_rows(ctx)}
    widths = [3.6, 5.6, 3.2, 4.6]

    for n, src in enumerate(srcs):
        if n:
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        head = doc.add_paragraph()
        _red_run(head, f"【範例】第 {n + 1} 張／共 {len(srcs)} 張（{_councilor_call(src['names'])}）　請用議員提供的建議表正本填寫，本頁僅供對照。", 10)
        _para(doc, suggestion_form_title(ctx), 18, True, A.CENTER, space_after=2)
        note = doc.add_paragraph()
        r = note.add_run("※以下申請單位之連絡人、通訊地址及電話等各欄位務必填寫清楚完整，以便聯繫。　　　　案號：")
        _set_font(r, 10)

        t = doc.add_table(rows=7, cols=4)
        t.style = "Table Grid"
        t.autofit = False
        for g, w in zip(t._tbl.tblGrid.iter(qn("w:gridCol")), widths):
            g.set(qn("w:w"), str(int(w * 567)))
        for row in t.rows:
            for c, w in zip(row.cells, widths):
                c.width = Cm(w)

        def label(cell, text):
            _cell_lines(cell, [text], 12, False, A.DISTRIBUTE, exact_pt=0)
            _cell_valign(cell)

        def value(cell, text, size=14):
            _cell_lines(cell, [text], size, False, A.LEFT, exact_pt=0)
            _cell_valign(cell)

        label(t.cell(0, 0), "申請單位名稱／全銜")
        value(t.cell(0, 1), rows["申請單位名稱／全銜"])
        label(t.cell(0, 2), "申請單位扣繳統一編號")
        value(t.cell(0, 3), rows["申請單位扣繳統一編號"], 16)
        label(t.cell(1, 0), "申請補助案件名稱")
        value(t.cell(1, 1).merge(t.cell(1, 3)), rows["申請補助案件名稱"])
        label(t.cell(2, 0), "議員建議補助經費")
        money_cell = t.cell(2, 1).merge(t.cell(2, 3))
        value(money_cell, "新　台　幣　　　　　　　　　　　　　　　　元")
        _red_run(money_cell.add_paragraph(), "（議員填寫，分隊不必填）", 10)
        label(t.cell(3, 0), "申請單位聯絡人姓名")
        value(t.cell(3, 1), rows["申請單位聯絡人姓名"] or "")
        label(t.cell(3, 2), "申請單位聯絡電話")
        value(t.cell(3, 3), rows["申請單位聯絡電話"] or "")
        label(t.cell(4, 0), "申請單位通訊地址")
        value(t.cell(4, 1).merge(t.cell(4, 3)), rows["申請單位通訊地址"] or "")
        notes = t.cell(5, 0).merge(t.cell(5, 3))
        value(notes, "申辦注意事項（申請單位請務必詳閱）：以議員提供之建議表正本所印內容為準。", 11)
        label(t.cell(6, 0), "申請單位關防及其負責人印章")
        seal = t.cell(6, 1).merge(t.cell(6, 3))
        _cell_lines(seal, [""], 12, False, A.CENTER, exact_pt=0)
        _red_run(seal.add_paragraph(), SEAL_NOTE, 11)
        _cell_valign(seal)
        for i, h in ((0, 1.4), (1, 1.6), (2, 1.4), (3, 1.4), (4, 1.4), (5, 1.6), (6, 5.0)):
            _row_height(t.rows[i], h)

        foot = doc.add_paragraph()
        r = foot.add_run(f"{_councilor_call(src['names'])}　簽章：＿＿＿＿＿＿　　{ctx.year}年度　　月　　日")
        _set_font(r, 14)
        foot.paragraph_format.space_before = __import__("docx").shared.Pt(8)

        tip = doc.add_paragraph()
        _red_run(tip, "填寫說明：", 11).bold = True
        for k, _v, why in suggestion_form_rows(ctx):
            p_ = doc.add_paragraph()
            _red_run(p_, f"● {k}：{why}", 10)
            p_.paragraph_format.space_after = __import__("docx").shared.Pt(0)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---- 職安：訓練類計畫申請時提醒到「訓練安全管理平台」填報（檢核表由平台產出），陳報單加會民力運用及訓練科
SAFETY_SECTION = "民力運用及訓練科"
SAFETY_PLATFORM_URL = ("https://script.google.com/a/macros/eoc.ttfd.gov.tw/s/AKfycbzK0YPuOjrIbT0zF2SG2lOy2qKiEpdJQSeNQIoMR0bzpQoc2vJkMLhmJILJLQPCiie-ig/exec")


def needs_safety_checklist(ctx):
    """訓練類計畫要附「訓練安全計畫與檢核表」。"""
    return ctx.plan_type == "training"
