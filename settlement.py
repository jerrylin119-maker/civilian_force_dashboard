"""核銷資料產生：分隊辦完活動（或購置完成）後，送核銷要附的文件。

1. 核銷陳報單（比照 115 年大豐分隊核銷陳報單）
2. 計畫書、4. 經費概算表：用定稿登錄時保存的計畫內容重新產出，與申請時一致
5. 實際總收入支出明細表（公所要求，有公所補助才產）
6. 收支清單（縣府要求，有縣府補助才產；同一案受兩個以上機關補助要列明各機關分攤）
3. 核准公文、7. 成果照片由申請單位自行檢附。
"""
import dataclasses
import io
import json
from datetime import date

import plan_generator as pg

MODULE_REVISION = 18
SNAPSHOT_LIMIT = 45000          # Google 試算表一格最多 5 萬字，留一點餘裕
SELF_FUND = "自籌"
GENERAL_AFFAIRS = "綜合企劃暨安全衛生科"


# ---------------------------------------------------------------- 計畫內容快照
def _encode(obj):
    if isinstance(obj, date):
        return {"__date__": obj.isoformat()}
    if isinstance(obj, tuple):
        return [_encode(x) for x in obj]
    if isinstance(obj, list):
        return [_encode(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _encode(v) for k, v in obj.items()}
    return obj


def _decode(obj):
    if isinstance(obj, dict):
        if set(obj) == {"__date__"}:
            return date.fromisoformat(obj["__date__"])
        return {k: _decode(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decode(x) for x in obj]
    return obj


def snapshot_from_ctx(ctx):
    """定稿時的完整計畫內容（JSON）。太大存不下時回傳空字串。"""
    data = {f.name: _encode(getattr(ctx, f.name)) for f in dataclasses.fields(ctx)}
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return text if len(text) <= SNAPSHOT_LIMIT else ""


def ctx_from_snapshot(text):
    if not text:
        return None
    try:
        data = _decode(json.loads(text))
    except Exception:
        return None
    names = {f.name for f in dataclasses.fields(pg.PlanContext)}
    try:
        return pg.PlanContext(**{k: v for k, v in data.items() if k in names})
    except TypeError:
        return None


# ---------------------------------------------------------------- 核銷資料
RED_ON, RED_OFF = pg.RED_ON, pg.RED_OFF     # 紅字記號（核對計畫名稱用）


def red_rich(text, font):
    """Excel 儲存格文字：紅字記號中間的字變紅色；沒有記號就照原樣。"""
    if RED_ON not in str(text):
        return text
    import copy
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    base = InlineFont(rFont=font.name, sz=font.sz, b=font.b)
    red = copy.copy(base)
    red.color = "FFFF0000"
    parts = []
    rest = str(text)
    while RED_ON in rest:
        pre, rest = rest.split(RED_ON, 1)
        mid, rest = rest.split(RED_OFF, 1) if RED_OFF in rest else (rest, "")
        if pre:
            parts.append(TextBlock(base, pre))
        parts.append(TextBlock(red, mid))
    if rest:
        parts.append(TextBlock(base, rest))
    return CellRichText(parts)


@dataclasses.dataclass
class Settlement:
    plan_name: str                 # 計畫名稱（「」內，與申請時相同）
    plan_type: str                 # activity / training / equipment
    org_title: str                 # 臺東縣消防局○○大隊○○分隊
    signoff: list                  # 承辦人、分隊長、大隊長
    lead: str                      # 主辦單位全銜（敬會第一個）
    funders: str                   # 經費來源說明（議員、代表建議）
    approvals: list                # [{agency, date, doc_no, amount, ref}]
    items: list                    # [{name, budget, actual, alloc: {機關: 金額}}]
    report_date: date = None
    doc_no: str = pg.SUBMISSION_DOC_NO
    contact_phone: str = ""
    remarks: dict = dataclasses.field(default_factory=dict)   # 機關 → 收據備註（例：楊議員秋珍建議補助）
    apply_date: object = None      # 申請時陳報單的日期（核銷陳報單第一點「依據」）
    apply_doc_no: str = ""         # 申請時陳報單的字號
    advances: list = dataclasses.field(default_factory=list)   # 代墊款：[{agency, reason, amount, method, payee}]
    mark_name: bool = False        # 計畫名稱用紅字標示（提醒依核准函名稱核對）
    unit_name: str = ""            # 代墊款申請表的「單位」（例：泰源救災義消分隊）

    @property
    def agencies(self):
        return order_agencies(a["agency"] for a in self.approvals if a["agency"])

    @property
    def budget_total(self):
        return sum(_num(i["budget"]) for i in self.items)

    @property
    def actual_total(self):
        return sum(_num(i["actual"]) for i in self.items)

    def income_actual(self, agency):
        return sum(_num(i["alloc"].get(agency)) for i in self.items)

    @property
    def self_fund_actual(self):
        return self.income_actual(SELF_FUND)

    @property
    def pn(self):
        """附件裡的計畫名稱；mark_name 時前後加紅字記號，寫檔時轉成紅色字。"""
        return f"{RED_ON}{self.plan_name}{RED_OFF}" if self.mark_name else self.plan_name

    @property
    def fiscal_year(self):
        """年度（民國）：計畫名稱的「○○○年度」，沒有才用陳報日期的年份。收據、分攤表、收支清單的年份都用這個。"""
        import re
        m = re.search(r"(\d{3})年度", self.plan_name or "")
        return int(m.group(1)) if m else self.report_date.year - 1911

    @property
    def approved_total(self):
        return sum(_num(a["amount"]) for a in self.approvals)


def _num(v):
    try:
        return int(round(float(str(v).replace(",", "") or 0)))
    except (TypeError, ValueError):
        return 0


def payer_groups(ctx):
    """依出錢的機關合併補助來源：議員建議→臺東縣政府；代表建議→該公所；直接補助→該機關。"""
    out = {}
    for s in ctx.sources:
        payer = pg.source_payer(s)
        out[payer] = out.get(payer, 0) + _num(s["amount"])
    return out


def _join_people(people):
    """簡議員維國、張議員國洲、陳議員志峰及黃議員治維"""
    return people[0] if len(people) == 1 else "、".join(people[:-1]) + "及" + people[-1]


def receipt_remarks(ctx):
    """各補助機關的收據備註（印在第一聯備註欄）：
    議員（代表）建議的合成一句「簡議員維國、張議員國洲及黃議員治維建議補助」；
    直接補助寫「臺東縣政府補助」「○○鄉公所補助」「臺東縣議會補助」等。"""
    people, direct, order = {}, {}, []
    for s in ctx.sources:
        payer = pg.source_payer(s)
        if payer not in order:
            order.append(payer)
        if s["kind"] in ("councilor", "rep"):
            title = "議員" if s["kind"] == "councilor" else "代表"
            bucket = people.setdefault(payer, [])
            bucket.extend(w for w in pg._person_call(s["names"], title).split("、") if w and w not in bucket)
        else:
            direct[payer] = True
    out = {}
    for payer in order:
        lines = []
        if people.get(payer):
            lines.append(f"{_join_people(people[payer])}建議補助")
        if direct.get(payer):
            lines.append(f"{payer}補助")
        if lines:
            out[payer] = "\n".join(lines)
    return out


def funders_text(ctx):
    """「臺東縣政府（本縣簡議員維國建議）及臺東市公所（陳代表孟伸建議）」"""
    groups = {}
    for s in ctx.sources:
        payer = pg.source_payer(s)
        if s["kind"] == "councilor":
            who = f"本縣{pg._person_call(s['names'], '議員')}建議"
        elif s["kind"] == "rep":
            who = f"{pg._person_call(s['names'], '代表')}建議"
        else:
            who = ""
        groups.setdefault(payer, [])
        if who and who not in groups[payer]:
            groups[payer].append(who)
    parts = [f"{p}（{'、'.join(w)}）" if w else p for p, w in groups.items()]
    return "及".join(parts)


def agency_rank(name):
    """補助機關排序：縣政府、縣議會、各鄉鎮市公所，其他機關最後（自籌另外放在最右邊）。"""
    n = str(name or "")
    if "縣政府" in n:
        return 0
    if "議會" in n:
        return 1
    if "公所" in n:
        return 2
    return 3


def order_agencies(names):
    """依 agency_rank 排序，同一類保留原本順序、去掉重複。"""
    names = list(dict.fromkeys(n for n in names if n))
    return sorted(names, key=lambda n: (agency_rank(n), names.index(n)))


def order_approvals(approvals):
    return sorted(approvals, key=lambda a: agency_rank(a.get("agency")))


def allocate(items, agencies_amounts):
    """預設分攤：依機關順序、依項目順序填滿各機關實際補助額；超過補助總額的部分列自籌。
    agencies_amounts: [(機關, 核定金額)]。回傳每個項目的 alloc。"""
    remaining = [[a, _num(m)] for a, m in agencies_amounts]
    for it in items:
        left = _num(it["actual"])
        alloc = {}
        for slot in remaining:
            if left <= 0:
                break
            take = min(slot[1], left)
            if take > 0:
                alloc[slot[0]] = alloc.get(slot[0], 0) + take
                slot[1] -= take
                left -= take
        if left > 0:
            alloc[SELF_FUND] = left
        it["alloc"] = alloc
    return items


def settlement_from_ctx(ctx, case=None, today=None):
    """用申請時的計畫內容建立核銷資料預設值；核准案號、核准金額先帶入案件④的資料。"""
    groups = payer_groups(ctx)
    approvals = order_approvals([{"agency": a, "date": "", "doc_no": "", "amount": amt, "ref": ""}
                                 for a, amt in groups.items()])
    import case_registry as cr
    per = cr.parse_agency_approvals(case["approve_no"]) if case is not None else {}
    if per:                                    # ④ 各機關分開填的核准案號、金額
        for a in approvals:
            got = per.get(a["agency"])
            if got:
                a["ref"] = got["no"]
                if got["amount"]:
                    a["amount"] = got["amount"]
    elif case is not None and len(approvals) == 1:
        approvals[0]["ref"] = str(case["approve_no"] or "").strip()
        amt = _num(case["approve_amount"])
        if amt:
            approvals[0]["amount"] = amt
    items = [{"name": it.get("name", ""), "budget": _num(it.get("total")), "actual": _num(it.get("total")), "alloc": {}}
             for it in ctx.items if it.get("name")]
    allocate(items, [(a["agency"], a["amount"]) for a in approvals])
    return Settlement(
        plan_name=ctx.title2, plan_type=ctx.plan_type, org_title=pg.org_title(ctx),
        signoff=pg.submission_signoff_labels(ctx), lead=pg.lead_display(pg.lead_unit(ctx)),
        funders=funders_text(ctx), approvals=approvals, items=items, report_date=today or date.today(),
        contact_phone=getattr(ctx, "contact_phone", "") or "", remarks=receipt_remarks(ctx))


def settlement_from_case(case, detail, today=None):
    """沒有保存計畫內容的舊案件：用案件主表與項目明細建立（計畫書、概算表無法重新產出）。"""
    kind = str(case["source_kind"] or "")
    agency = "臺東縣政府" if ("議員" in kind or "縣府" in kind or not kind) else str(case["source_detail"] or "○○公所")
    amt = _num(case["approve_amount"]) or _num(case["applied"])
    approvals = [{"agency": agency, "date": "", "doc_no": "", "amount": amt,
                  "ref": str(case["approve_no"] or "").strip()}]
    items = [{"name": it.get("name", ""), "budget": _num(it.get("total")), "actual": _num(it.get("total")), "alloc": {}}
             for it in (detail or {}).get("items") or [] if it.get("name")]
    allocate(items, [(agency, amt)])
    purpose = str(case["purpose"] or "")
    ptype = "equipment" if "設備" in purpose else ("training" if "訓練" in str(case["plan_name"]) else "activity")
    unit, bn = str(case["unit"] or ""), str(case["battalion"] or "")
    lead = str(case["section_dept"] or "")
    return Settlement(
        plan_name=str(case["plan_name"] or ""), plan_type=ptype,
        org_title=f"臺東縣消防局{bn}{unit}", signoff=["承辦人", "分隊長", "大隊長"],
        lead=pg.lead_display(lead) if lead else "", funders=str(case["source_detail"] or agency),
        approvals=approvals, items=items, report_date=today or date.today())


# ---------------------------------------------------------------- 檢查
def check(s):
    """回傳要修正的問題（字串清單）；空清單＝可以產出。"""
    probs = []
    if not s.items:
        probs.append("沒有支出項目。")
    for it in s.items:
        got = sum(_num(v) for v in it["alloc"].values())
        if got != _num(it["actual"]):
            probs.append(f"「{it['name']}」實際金額 {pg.money(_num(it['actual']))} 元，各機關分攤合計 {pg.money(got)} 元，兩者要相等。")
    for a in s.approvals:
        got = s.income_actual(a["agency"])
        if got > _num(a["amount"]):
            probs.append(f"{a['agency']}分攤合計 {pg.money(got)} 元，超過核定金額 {pg.money(_num(a['amount']))} 元。")
    return probs


def warnings(s):
    out = []
    for a in s.approvals:
        if not (a["date"] and a["doc_no"]):
            out.append(f"{a['agency']}的核定日期或文號還沒填，陳報單會留空白。")
    if s.actual_total < s.approved_total:
        out.append(f"實際支出 {pg.money(s.actual_total)} 元少於核定補助 {pg.money(s.approved_total)} 元，"
                   "補助款只能核銷實際支出的部分，未用完的補助款依各機關規定辦理。")
    return out


# ---------------------------------------------------------------- 1. 核銷陳報單
def _done_text(s):
    return "採購業已辦理完畢" if s.plan_type == "equipment" else "活動業已辦理完竣"


def subject(s):
    return f"有關本局辦理「{s.pn}」核銷及成果資料，請察核。"


def has_county(s):
    return any(a.endswith("縣政府") or a.endswith("議會") for a in s.agencies)


def has_township(s):
    return any(a.endswith("公所") for a in s.agencies)


def attachment_list(s):
    names = "及".join(s.agencies) or "補助機關"
    out = [f"{names}核准公文乙份。", "本案計畫及經費概算表乙份。"]
    if has_county(s):
        out.append("收支清單乙份。")
    if has_township(s):
        out.append("實際經費收支明細表乙份。")
        if s.plan_type != "equipment":
            out.append("活動成果暨效益考核表乙份。")
    n = len([a for a in s.agencies if s.income_actual(a)])
    out.append(f"自行收納款項統一收據{_cn_count(n)}份（每個補助機關各乙份）。" if n > 1 else "自行收納款項統一收據乙份。")
    out.append("憑證黏貼單、收據及存摺影本乙份。")
    n_adv = len(advance_rows(s))
    if n_adv:
        out.append(f"代墊款申請表{_cn_count(n_adv)}份。" if n_adv > 1 else "代墊款申請表乙份。")
    out.append("成果照片。")
    if shared_items(s):
        out.append("支出機關分攤表乙份。")     # 支出科目分攤表是局內不同科目共同支應時才用，補捐核銷不附
    if s.plan_type == "equipment":
        out.append("設備增加單報表。")
    if s.plan_type == "training":
        out.append("訓練安全計畫與檢核表（訓後檢討）乙份。")     # 職安資料送民力運用及訓練科檢閱
    return out


def roc_date_text(text):
    """核定日期統一寫成「115年12月28日」（月、日補零，例 115年07月15日）：115/12/28、115.12.28、115-12-28、1151228、2026/12/28、
    115年12月28日（含補零）都可以；看不懂就照原樣。"""
    import re
    t = str(text or "").strip().replace("民國", "").replace(" ", "")
    if not t:
        return ""
    m = (re.match(r"^(\d{2,4})[/.\-年](\d{1,2})[/.\-月](\d{1,2})日?$", t)
         or re.match(r"^(\d{3})(\d{2})(\d{2})$", t) or re.match(r"^(\d{4})(\d{2})(\d{2})$", t))
    if not m:
        return str(text).strip()
    y, mo, d = (int(x) for x in m.groups())
    if y > 1911:
        y -= 1911
    if not (1 <= mo <= 12 and 1 <= d <= 31 and 50 <= y <= 200):
        return str(text).strip()
    return f"{y}年{mo:02d}月{d:02d}日"          # 比照陳報單日期寫法（115年07月15日）


def doc_no_text(text):
    """核定文號補齊「第」「號」：府民捐字115000001 → 府民捐字第115000001號。"""
    import re
    t = str(text or "").strip()
    if not t:
        return ""
    t = re.sub(r"字(?=\d)", "字第", t)
    if not t.endswith("號"):
        t += "號"
    return t


def case_ref_text(text):
    """案號結尾是數字時補「號」：縣府1150000001 → 縣府1150000001號。"""
    t = str(text or "").strip()
    return t + "號" if t and t[-1].isdigit() else t


def applicant_self(s):
    """陳報單自稱：分隊申請寫「本分隊」，大隊申請寫「本大隊」。"""
    title = s.org_title or ""
    return "本分隊" if title.endswith("分隊") else "本大隊" if title.endswith("大隊") else "本局"


def sections(s):
    # 第一點依據申請時的陳報單：不論有沒有拿到補捐款，計畫奉核後都要辦理
    if isinstance(s.apply_date, date):
        when = f"{s.apply_date.year - 1911}年{s.apply_date.month:02d}月{s.apply_date.day:02d}日"
    else:
        when = roc_date_text(s.apply_date) or "　　年　　月　　日"
    doc = doc_no_text(s.apply_doc_no) if s.apply_doc_no and "○" not in s.apply_doc_no else (s.apply_doc_no or pg.SUBMISSION_DOC_NO)
    one = f"依據{applicant_self(s)}{when}{doc}陳報單奉核辦理。"
    subsidy = s.actual_total - s.self_fund_actual
    two = (f"本案總經費{pg._yuan_zheng(s.actual_total)}，其中由{s.funders}補助本局辦理「{s.pn}」"
           f"新台幣{pg.money(subsidy)}元")
    if s.self_fund_actual:
        two += f"，餘新台幣{pg.money(s.self_fund_actual)}元自籌"
    two += f"，{_done_text(s)}，建請鈞長准予辦理補助款核銷事宜。"
    three = "檢陳本案成果資料，謹請惠予開立本局自行收納款項收據及函文辦理請款事宜，相關成果資料如下："
    subs = [f"（{pg._CN_PLAIN[i]}）{t}" for i, t in enumerate(attachment_list(s))]
    paras = [one]
    granted = approvals_text(s)
    if granted:
        paras.append(granted)          # 補捐單位核定情形放在依據之後
    paras += [two, three]
    nums = ["一、", "二、", "三、", "四、", "五、"]
    return [(nums[i], t, subs if t is three else []) for i, t in enumerate(paras)]


def approvals_text(s):
    """補捐單位核定情形：本案經臺東縣政府115年12月28日府民捐字第115000001號函核定補助經費新台幣20,000元整
    （案號：縣府1150000001號）及……，合計補助經費新台幣40,000元整。沒有填核定公文就不寫。"""
    parts = []
    for a in s.approvals:
        if not a.get("agency") or not (a.get("doc_no") or a.get("date") or _num(a.get("amount"))):
            continue
        when = roc_date_text(a["date"]) or "　　年　　月　　日"
        doc = doc_no_text(a["doc_no"]) or "　　字第　　　　號"
        ref = f"（案號：{case_ref_text(a['ref'])}）" if a.get("ref") else ""
        parts.append(f"{a['agency']}{when}{doc}函核定補助經費{pg._yuan_zheng(a['amount'])}{ref}")
    if not parts:
        return ""
    text = "本案經" + "及".join(parts)
    if len(parts) > 1:
        text += f"，合計補助經費{pg._yuan_zheng(s.approved_total)}"
    return text + "。"


def meet_units(s):
    """核銷陳報單敬會：主辦單位、（訓練類加民力運用及訓練科：訓後職安資料送該科檢閱）、綜合企劃暨安全衛生科、會計室。"""
    safety = pg.SAFETY_SECTION if s.plan_type == "training" else ""
    units = [u for u in (s.lead, safety, GENERAL_AFFAIRS, "會計室") if u]
    return list(dict.fromkeys(units))


def build_submission_docx(s, case_no=""):
    ctx = pg.PlanContext(plan_type=s.plan_type, unit="", year=pg.roc_year(), name="", start=None, end=None, place="",
                         audience="", headcount=0, method="", instructors="", co_organizer="", supervisor="",
                         councilors="", subsidy=0, items=[], courses=[], roster=[])
    ctx.case_no = case_no
    return pg.build_submission_docx(ctx, heading=f"{s.org_title}陳報單", subject=subject(s), sections=sections(s),
                                    meet_units=meet_units(s), print_date=pg.submission_print_date(s.report_date),
                                    doc_no=s.doc_no or pg.SUBMISSION_DOC_NO, signoff=s.signoff)


def markdown(s):
    lines = [f"**{s.org_title}陳報單**　{pg.submission_print_date(s.report_date)}　{s.doc_no}", "",
             f"**主旨**：{subject(s)}", "", "**陳報內容**："]
    for no, text, subs in sections(s):
        lines.append(no + text)
        lines.extend(subs)
    lines += ["", "敬會　" + "　".join(meet_units(s)), "", "敬陳　局長"]
    return "  \n".join(lines).replace(RED_ON, ":red[**").replace(RED_OFF, "**]")


# ---------------------------------------------------------------- 5. 實際總收入支出明細表（公所）
TOWNSHIP_NOTE = "※依各公所格式為準，本表僅供參考。"


def build_township_statement_docx(s):
    """比照臺東市公所「實際總收入支出明細表」：左收入（各補助機關實際金額）、右支出（依核定概算項目順序）。"""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A
    from docx.shared import Cm

    doc = Document()
    pg._kai_default(doc)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.0)
    pg._para(doc, "實際總收入支出明細表", 18, True, A.CENTER, space_after=6)
    head = doc.add_paragraph()
    r = head.add_run("受補助學校及社團名稱：臺東縣消防局")
    pg._set_font(r, 13)
    unit = doc.add_paragraph()
    unit.alignment = A.RIGHT
    pg._set_font(unit.add_run("單位：元"), 12)

    income = [(a, s.income_actual(a)) for a in s.agencies if s.income_actual(a)]
    if s.self_fund_actual:
        income.append((SELF_FUND, s.self_fund_actual))
    expense = [(i["name"], _num(i["actual"])) for i in s.items]
    n = max(len(income), len(expense), 6)
    t = doc.add_table(rows=n + 3, cols=4)
    t.style = "Table Grid"
    widths = [4.4, 2.8, 6.4, 2.8]
    for row in t.rows:
        for c, w in zip(row.cells, widths):
            c.width = Cm(w)
    pg._cell_lines(t.cell(0, 0).merge(t.cell(0, 1)), ["收　入　明　細"], 13, True, A.CENTER, exact_pt=0)
    pg._cell_lines(t.cell(0, 2).merge(t.cell(0, 3)), ["支　出　明　細"], 13, True, A.CENTER, exact_pt=0)
    for j, h in enumerate(("各補助機關名稱", "金額", "項目名稱", "金額")):
        pg._cell_lines(t.cell(1, j), [h], 12, True, A.CENTER, exact_pt=0)
    for k in range(n):
        if k < len(income):
            pg._cell_lines(t.cell(k + 2, 0), [income[k][0]], 12, False, A.CENTER, exact_pt=0)
            pg._cell_lines(t.cell(k + 2, 1), [pg.money(income[k][1])], 12, False, A.RIGHT, exact_pt=0)
        if k < len(expense):
            pg._cell_lines(t.cell(k + 2, 2), [expense[k][0]], 12, False, A.LEFT, exact_pt=0)
            pg._cell_lines(t.cell(k + 2, 3), [pg.money(expense[k][1])], 12, False, A.RIGHT, exact_pt=0)
    last = n + 2
    pg._cell_lines(t.cell(last, 0), ["合計（a）"], 12, True, A.CENTER, exact_pt=0)
    pg._cell_lines(t.cell(last, 1), [pg.money(sum(v for _, v in income))], 12, True, A.RIGHT, exact_pt=0)
    pg._cell_lines(t.cell(last, 2), ["合計（b）"], 12, True, A.CENTER, exact_pt=0)
    pg._cell_lines(t.cell(last, 3), [pg.money(sum(v for _, v in expense))], 12, True, A.RIGHT, exact_pt=0)
    for text in ("註：（a）=（b）",
                 "※支出明細之項目名稱請依核定後經費概算明細項目依序填列。",
                 "※經費來源若由政府機關補助，填機關全銜；由受補助單位自付者填「自籌」。", "",
                 "承辦人：　　　　　　　　會計：　　　　　　　　負責人：",
                 f"聯絡電話：{s.contact_phone}", "",
                 TOWNSHIP_NOTE):
        p = doc.add_paragraph()
        pg._set_font(p.add_run(text), 12, bold=text == TOWNSHIP_NOTE)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- 6. 收支清單（縣府）
def build_county_ledger_xlsx(s, fiscal_year=None):
    """比照臺東縣政府「收支清單」：全案收入（各分攤機關含自籌）、全案支出與各機關分攤情形。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "收支清單"
    font = "標楷體"
    thin = Side(style="thin")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)

    def put(cell, value, size=12, bold=False, align=center, border=True, fmt=None):
        c = ws[cell]
        c.value = value
        c.font = Font(name=font, size=size, bold=bold)
        c.alignment = align
        if border:
            c.border = box
        if fmt:
            c.number_format = fmt
        return c

    for col, w in zip("ABCDEFG", (20, 13, 13, 13, 13, 13, 13)):
        ws.column_dimensions[col].width = w
    ws.merge_cells("A1:G1")
    put("A1", "臺東縣消防局", 16, True, border=False)
    ws.merge_cells("A3:G3")
    put("A3", "收支清單", 16, True, border=False)
    put("G4", pg.roc_date(s.report_date), 12, align=Alignment(horizontal="right"), border=False)
    county_ref = next((a["ref"] for a in s.approvals if a["agency"].endswith("縣政府") and a["ref"]), "")
    for r in (5, 6, 7):
        ws.merge_cells(f"B{r}:G{r}")
    put("A5", "會計年度:", border=False, align=left)
    put("B5", fiscal_year or s.fiscal_year, border=False, align=left)
    put("A6", "補助編號:", border=False, align=left)
    put("B6", county_ref, border=False, align=left)
    put("A7", "計畫名稱:", border=False, align=left)
    put("B7", red_rich(f"臺東縣消防局辦理「{s.pn}」", Font(name=font, size=12)), border=False, align=left)

    # 全案收入
    ws.merge_cells("A9:A10")
    put("A9", "各分攤機關名稱\n(含自籌款)", bold=True)
    ws.merge_cells("B9:G9")
    put("B9", "全案收入", bold=True)
    for col, h in zip("BCD", ("預算金額\n(A)", "實際金額\n(B)", "補助比例\n(%)")):
        put(f"{col}10", h, bold=True)
    ws.merge_cells("E10:G10")
    put("E10", "備註", bold=True)
    payers = list(s.agencies)
    budget_alloc = dict(allocate([{"actual": s.budget_total}], [(a["agency"], a["amount"]) for a in s.approvals])[0]["alloc"])
    rows_income = payers + ([SELF_FUND] if (s.self_fund_actual or budget_alloc.get(SELF_FUND)) else [])
    n_income = max(len(rows_income), 4)
    first, total_row = 11, 11 + n_income
    for k in range(n_income):
        r = first + k
        name = rows_income[k] if k < len(rows_income) else ""
        put(f"A{r}", name)
        put(f"B{r}", budget_alloc.get(name, 0) if name else None, fmt="#,##0")
        put(f"C{r}", s.income_actual(name) if name else None, fmt="#,##0")
        put(f"D{r}", f"=IF($C${total_row}=0,0,C{r}/$C${total_row})" if name else None, fmt="0.00%")
        ws.merge_cells(f"E{r}:G{r}")
        put(f"E{r}", None)
    put(f"A{total_row}", "合計", bold=True)
    put(f"B{total_row}", f"=SUM(B{first}:B{total_row - 1})", bold=True, fmt="#,##0")
    put(f"C{total_row}", f"=SUM(C{first}:C{total_row - 1})", bold=True, fmt="#,##0")
    put(f"D{total_row}", f"=SUM(D{first}:D{total_row - 1})", bold=True, fmt="0.00%")
    ws.merge_cells(f"E{total_row}:G{total_row}")
    put(f"E{total_row}", None)

    # 全案支出與分攤
    h1 = total_row + 1
    ws.merge_cells(f"A{h1}:A{h1 + 1}")
    put(f"A{h1}", "支出項目", bold=True)
    ws.merge_cells(f"B{h1}:C{h1}")
    put(f"B{h1}", "全案支出", bold=True)
    alloc_cols = rows_income[:4]
    ws.merge_cells(f"D{h1}:G{h1}")
    put(f"D{h1}", "補助經費分攤情形", bold=True)
    put(f"B{h1 + 1}", "預算金額\n(A)", bold=True)
    put(f"C{h1 + 1}", "實際金額\n(B)", bold=True)
    for j, col in enumerate("DEFG"):
        put(f"{col}{h1 + 1}", alloc_cols[j] if j < len(alloc_cols) else None, bold=True)
    start = h1 + 2
    n_items = max(len(s.items), 8)
    for k in range(n_items):
        r = start + k
        it = s.items[k] if k < len(s.items) else None
        put(f"A{r}", it["name"] if it else None, align=left)
        put(f"B{r}", _num(it["budget"]) if it else None, fmt="#,##0")
        put(f"C{r}", _num(it["actual"]) if it else None, fmt="#,##0")
        for j, col in enumerate("DEFG"):
            val = None
            if it and j < len(alloc_cols):
                val = _num(it["alloc"].get(alloc_cols[j]))
            put(f"{col}{r}", val, fmt="#,##0")
    end = start + n_items
    put(f"A{end}", "合計", bold=True)
    used = "BC" + "DEFG"[:len(alloc_cols)]
    for col in "BCDEFG":
        put(f"{col}{end}", f"=SUM({col}{start}:{col}{end - 1})" if col in used else None, bold=True, fmt="#,##0")
    ws.merge_cells(f"C{end + 1}:D{end + 1}")
    ws.merge_cells(f"E{end + 1}:G{end + 1}")
    put(f"A{end + 1}", "經辦人員:", border=False, align=left)
    put(f"C{end + 1}", "會計單位:", border=False, align=left)
    put(f"E{end + 1}", "機關首長或其授權代簽人:", border=False, align=left)
    # 框線比照縣府範本：表格內細線、外框與兩段表頭上緣、合計列下緣用中粗線；合併格子的每一格都畫，才不會缺線
    medium = Side(style="medium")
    for r in range(9, end + 1):
        for ci, col in enumerate("ABCDEFG"):
            ws[f"{col}{r}"].border = Border(
                left=medium if ci == 0 else thin, right=medium if ci == 6 else thin,
                top=medium if r in (9, h1) else thin, bottom=medium if r in (total_row, end) else thin)
    notes = ["填表說明:",
             "1.依規定同一案件受二個以上機關補(捐)助者，應列明各機關(單位)實際補(捐)助金額。",
             "2.本表全案收入預算金額(A)=全案支出預算金額(A)；全案收入實際金額(B)=全案支出實際金額(B)",
             "3.支出項目及預算金額與原計畫概算表相符，實際金額為活動實際支出金額"]
    for k, text in enumerate(notes):
        r = end + 3 + k
        ws.merge_cells(f"A{r}:G{r}")
        put(f"A{r}", text, 11, border=False, align=left)
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    return _finalize_xlsx(buf.getvalue())


# ---------------------------------------------------------------- 自行收納款項統一收據、支出機關分攤表
import os

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
RECEIPT_TEMPLATE = os.path.join(TEMPLATE_DIR, "self_receipt.xlsx")
RECEIPT_STAMP = os.path.join(TEMPLATE_DIR, "receipt_stamp.png")
SHARE_TEMPLATE = os.path.join(TEMPLATE_DIR, "expense_share.xlsx")
AGENCY_SELF = "臺東縣消防局（自籌）"


def _cn_count(n):
    return "乙兩參肆伍陸柒捌玖拾"[n - 1] if 1 <= n <= 10 else str(n)


def _roc(d):
    return d.year - 1911, d.month, d.day


def _sheet_title(text, used):
    bad = '[]:*?/\\'
    t = "".join("_" if ch in bad else ch for ch in str(text))[:28] or "工作表"
    base, k = t, 2
    while t in used:
        t = f"{base[:26]}{k}"
        k += 1
    used.add(t)
    return t


def full_agency(name, sep=""):
    """公所寫全銜：臺東市公所 → 臺東縣臺東市公所（收據上分兩行：臺東縣／臺東市公所）。"""
    if name.endswith("公所") and not name.startswith("臺東縣"):
        return f"臺東縣{sep}{name}"
    return name


def receipt_rows(s):
    """每個有實際補助金額的機關一張收據：(機關, 金額, 事由, 備註)。"""
    ref = {a["agency"]: a["ref"] for a in s.approvals}
    out = []
    for a in s.agencies:
        amt = s.income_actual(a)
        if amt <= 0:
            continue
        reason = f"臺東縣消防局辦理「{s.pn}」"
        if ref.get(a):
            reason += f"（案號：{ref[a]}）"
        out.append((a, amt, reason, s.remarks.get(a) or f"{a}補助"))
    return out


def _replace_rich(value, old, new):
    """取代文字但保留每段字型（標題大字、底線）。"""
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    if isinstance(value, CellRichText):
        return CellRichText([TextBlock(b.font, b.text.replace(old, new)) if isinstance(b, TextBlock)
                             else b.replace(old, new) for b in value])
    return str(value or "").replace(old, new)


def build_receipts_xlsx(s):
    """自行收納款項統一收據：每個補助機關一個工作表（一頁四聯），比照局內範本；收入科目及代號不改。"""
    import copy
    from openpyxl import load_workbook
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.drawing.spreadsheet_drawing import TwoCellAnchor, AnchorMarker
    from openpyxl.styles import Alignment

    rows = receipt_rows(s)
    if not rows:
        return None
    wb = load_workbook(RECEIPT_TEMPLATE, rich_text=True)   # 保留標題「自行收納款項統一收據」大字加底線
    base = wb.active
    _y, m, d = _roc(s.report_date)
    y = s.fiscal_year                     # 年份用計畫年度（116 年度計畫印 116）
    used = set()
    for agency, amt, reason, remark in rows:
        ws = wb.copy_worksheet(base)
        ws.title = _sheet_title(agency, used)
        for attr in ("page_setup", "page_margins", "print_options"):
            setattr(ws, attr, copy.copy(getattr(base, attr)))
        ws.print_area = "B1:S48"
        _fit(ws, pages_tall=2)
        ws.sheet_properties.pageSetUpPr.fitToPage = False      # 用固定縮放，分頁才會照下面的位置
        ws.page_setup.scale = 72
        from openpyxl.worksheet.pagebreak import Break, RowBreak
        ws.row_breaks = RowBreak()
        ws.row_breaks.append(Break(id=25))          # 一張 A4 兩聯：第一、二聯一頁，第三、四聯一頁
        for r in (2, 16, 27, 40):
            ws[f"B{r}"] = _replace_rich(base[f"B{r}"].value, "（115）", f"（{y}）")
        ws["F3"], ws["I3"], ws["K3"] = y, m, d
        ws["B6"] = full_agency(agency, "\n")
        ws["F6"] = red_rich(reason, ws["F6"].font)
        ws["K6"] = amt
        ws["S6"] = remark or None
        if remark:                                        # 第一聯備註：多位議員時每人一行，字放得下
            lines = remark.split("\n")
            longest = max(len(x) for x in lines)
            total = sum(len(x) for x in lines)
            size = 7 if total <= 40 else 6 if total <= 60 else 5
            ws["S6"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            f = copy.copy(ws["S6"].font)
            f.sz = size
            ws["S6"].font = f
        if os.path.exists(RECEIPT_STAMP):
            img = XLImage(RECEIPT_STAMP)
            img.width, img.height = 118, 71
            img.anchor = TwoCellAnchor(editAs="oneCell",        # 比照原範本戳記的位置與大小
                                       _from=AnchorMarker(col=1, colOff=42480, row=0, rowOff=304920),
                                       to=AnchorMarker(col=2, colOff=123480, row=2, rowOff=62640))
            ws.add_image(img)
    wb.remove(base)
    buf = io.BytesIO()
    wb.save(buf)
    return _finalize_xlsx(buf.getvalue(), stamp_xml=_stamp_anchor())


def _stamp_anchor():
    path = os.path.join(TEMPLATE_DIR, "receipt_stamp_anchor.xml")
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _finalize_xlsx(data, stamp_xml=""):
    """存檔後的修整，讓檔案和原始 Excel 範本一致：
    1. 圖片佔位換成原始範本的機關戳記圖形群組（文字、間距、外框都和原檔相同）。
    2. 文字改存成共用字串（和 Excel 自己存檔的方式相同），標題「自行收納款項統一收據」大字雙底線、
       「（116）消收字」小字等字型變化，各種 Excel 版本與檢視器才都看得到。"""
    import re
    import zipfile
    src = zipfile.ZipFile(io.BytesIO(data))
    names = src.namelist()
    files = {n: src.read(n) for n in names}
    if stamp_xml:
        for name in [n for n in names if re.match(r"xl/drawings/drawing\d+\.xml$", n)]:
            if b"<pic>" in files[name] or b"<xdr:pic>" in files[name]:
                files[name] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                               '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
                               'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                               'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                               f"{stamp_xml}</xdr:wsDr>").encode("utf-8")
    sst_name = "xl/sharedStrings.xml"
    items, index = [], {}

    def to_shared(m):
        body = m.group(3).replace("<t>", '<t xml:space="preserve">')
        if body not in index:
            index[body] = len(items)
            items.append(body)
        return f'<c r="{m.group(1)}"{m.group(2)} t="s"><v>{index[body]}</v></c>'

    if sst_name not in files:
        for name in [n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)]:
            x = files[name].decode("utf-8")
            x = re.sub(r'<c r="([A-Z]+\d+)"((?:\s+s="\d+")?)\s+t="inlineStr"><is>(.*?)</is></c>', to_shared, x, flags=re.S)
            files[name] = x.encode("utf-8")
        if items:
            total = sum(files[n].count(b't="s"') for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            files[sst_name] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                               '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                               f'count="{total}" uniqueCount="{len(items)}">'
                               + "".join(f"<si>{b}</si>" for b in items) + "</sst>").encode("utf-8")
            names.append(sst_name)
            ct = files["[Content_Types].xml"].decode("utf-8")
            ct = ct.replace("</Types>", '<Override PartName="/xl/sharedStrings.xml" ContentType="application/'
                                        'vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
            files["[Content_Types].xml"] = ct.encode("utf-8")
            rels = files["xl/_rels/workbook.xml.rels"].decode("utf-8")
            rels = rels.replace("</Relationships>", '<Relationship Id="rIdSst1" Type="http://schemas.openxmlformats.org/'
                                'officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
            files["xl/_rels/workbook.xml.rels"] = rels.encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.writestr(n, files[n])
    return out.getvalue()


def _fit(ws, pages_tall):
    """寬度縮到一頁 A4 直式，高度最多 pages_tall 頁。"""
    from openpyxl.worksheet.properties import PageSetupProperties
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = pages_tall
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)


def shared_items(s):
    """要附支出機關分攤表的項目：同一筆支出由兩個以上補助機關分攤。"""
    out = []
    for it in s.items:
        payers = [a for a, v in it["alloc"].items() if a != SELF_FUND and _num(v) > 0]
        if len(payers) >= 2:
            out.append(it)
    return out


def share_print_text(s):
    """支出機關分攤表要印幾份：每筆分攤支出「補助機關數＋1」份（各補助機關一份、本局一份）。"""
    items = shared_items(s)
    if not items:
        return ""
    copies = []
    for it in items:
        payers = [a for a in order_agencies(it["alloc"]) if a != SELF_FUND and _num(it["alloc"][a]) > 0]
        copies.append((it["name"], payers + ["本局"]))
    total = sum(len(c) for _, c in copies)
    if len(copies) == 1:
        return f"共印 {total} 份：" + "、".join(copies[0][1]) + "各 1 份"
    detail = "；".join(f"{name}：" + "、".join(who) for name, who in copies)
    return f"共印 {total} 份（{len(copies)} 筆分攤支出，每筆各機關及本局各 1 份）— {detail}"


def build_share_xlsx(s):
    """支出機關分攤表：每筆由多個機關分攤的支出，動用幾個補助機關就印 N+1 張（各機關各一張，另一張給消防局）。"""
    import copy
    from openpyxl import load_workbook

    items = shared_items(s)
    if not items:
        return None
    wb = load_workbook(SHARE_TEMPLATE, rich_text=True)
    base = wb.active
    _y, m, d = _roc(s.report_date)
    y = s.fiscal_year                     # 年份用計畫年度（116 年度計畫印 116）
    used = set()
    for n, it in enumerate(items, start=1):
        total = _num(it["actual"])
        parts = [(a, _num(v)) for a, v in it["alloc"].items() if a != SELF_FUND and _num(v) > 0]
        if _num(it["alloc"].get(SELF_FUND)):
            parts.append((AGENCY_SELF, _num(it["alloc"][SELF_FUND])))
        payers = [a for a, _ in parts if a != AGENCY_SELF]
        for copy_for in payers + ["消防局存查"]:
            ws = wb.copy_worksheet(base)
            ws.title = _sheet_title(f"{n}{it['name'][:8]}-{copy_for[:8]}", used)
            for attr in ("page_setup", "page_margins", "print_options"):
                setattr(ws, attr, copy.copy(getattr(base, attr)))
            ws.print_area = "A1:H24"
            _fit(ws, pages_tall=1)
            ws["A2"] = f"民  國{y}年{m}月{d}日 "
            ws["A3"] = f"所屬年度月份 :{y}年度{m}月份   總金額新台幣:{pg.to_cn_amount(total)}元整"
            for k, (agency, amt) in enumerate(parts[:8]):
                r = 5 + k
                ws[f"A{r}"] = full_agency(agency)
                ws[f"C{r}"] = (amt / total) if total else 0
                ws[f"E{r}"] = amt
            ws["C13"] = "=SUM(C5:C12)"
            ws["E13"] = "=SUM(E5:E12)"
    wb.remove(base)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()



# ---------------------------------------------------------------- 代墊款申請表
# 非本局正職員工代墊經費（例：義消分隊聯名帳戶代墊飯店住宿費）時，核銷一併送件；每個補助機關一張。
ADVANCE_TEMPLATE = os.path.join(TEMPLATE_DIR, "advance_form.docx")


def advance_rows(s):
    return [a for a in (s.advances or []) if _num(a.get("amount")) > 0 and a.get("agency")]


def advance_source_text(s, agency):
    """經費來源：泰源義消分隊115年度汽機車火警搶救訓練活動由許議員進榮建議臺東縣政府補助貳萬元整。"""
    import re
    plan = re.sub(r"計畫$", "", s.plan_name or "")
    if s.mark_name:
        plan = f"{RED_ON}{plan}{RED_OFF}"
    amount = next((_num(a["amount"]) for a in s.approvals if a["agency"] == agency), 0) or s.income_actual(agency)
    people = ""
    for line in (s.remarks.get(agency) or "").splitlines():
        if line.endswith("建議補助"):
            people = line[:-2]               # 「許議員進榮建議」
    who = f"{people}{agency}" if people else agency
    return f"{plan}由{who}補助{pg.to_cn_amount(amount)}元整" if amount else f"{plan}由{who}補助"


def _fill_cell(cell, text):
    """換掉儲存格文字，保留第一段第一個文字的字型；勾選符號（Wingdings）一併拿掉。"""
    from docx.oxml.ns import qn
    para = cell.paragraphs[0]
    runs = [r for r in para.runs]
    keep = next((r for r in runs if r._r.find(qn("w:sym")) is None), None)
    for r in runs:
        if r is not keep:
            r._r.getparent().remove(r._r)
    if keep is None:
        keep = para.add_run()
    pieces = pg._red_pieces(text)
    keep.text = pieces[0][0]
    import copy
    from docx.shared import RGBColor
    base_r = copy.deepcopy(keep._r)
    if pieces[0][1]:
        keep.font.color.rgb = RGBColor(0xFF, 0, 0)
    for piece, red in pieces[1:]:
        r = copy.deepcopy(base_r)
        para._p.append(r)
        from docx.text.run import Run
        run = Run(r, para)
        run.text = piece
        if red:
            run.font.color.rgb = RGBColor(0xFF, 0, 0)


def _fill_advance(a, s):
    import docx as _docx
    from docx.oxml.ns import qn
    doc = _docx.Document(ADVANCE_TEMPLATE)
    t = doc.tables[0]
    y, m, d = _roc(s.report_date)
    _fill_cell(t.cell(0, 1), s.unit_name or "")
    _fill_cell(t.cell(0, 2), f"{y}年{m}月{d}日")
    _fill_cell(t.cell(1, 1), advance_source_text(s, a["agency"]))
    _fill_cell(t.cell(2, 1), str(a.get("reason") or ""))
    _fill_cell(t.cell(3, 1), f"新台幣{pg.to_cn_amount(_num(a['amount']))}元整")
    card = str(a.get("method") or "") == "信用卡"
    _fill_cell(t.cell(4, 1), f"{'□' if card else '■'}現金　　　　　　{'■' if card else '□'}信用卡")
    # 「本案所簽屬實」「請准予檢據核銷」原本是自動編號，多張合併時會接續成三、四，改成固定的一、二
    marks = iter(("一、", "二、"))
    for para in t.cell(5, 0).paragraphs:
        pPr = para._p.pPr
        num = pPr.find(qn("w:numPr")) if pPr is not None else None
        if num is not None and para.runs:
            pPr.remove(num)
            para.runs[0].text = next(marks, "") + para.runs[0].text
    for para in doc.paragraphs:
        if para.text.startswith("受款人姓名"):
            runs = para.runs
            runs[0].text = f"受款人姓名：{a.get('payee') or ''}　　　　身分證字號　　　　　　　"
            for r in runs[1:]:
                r._r.getparent().remove(r._r)
        elif "匯入受款人郵局帳戶" in para.text:
            for r in list(para.runs):
                if r._r.find(qn("w:sym")) is not None:      # 原檔預勾郵局帳戶，改成空白讓受款人自己勾
                    r._r.getparent().remove(r._r)
            first = para.runs[0]
            first.text = "□" + first.text
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_advance_docx(s):
    """代墊款申請表（Word）：每個有代墊的補助機關一頁。"""
    import re
    import zipfile
    rows = advance_rows(s)
    if not rows:
        return None
    pages = [_fill_advance(a, s) for a in rows]
    if len(pages) == 1:
        return pages[0]
    first = zipfile.ZipFile(io.BytesIO(pages[0]))
    bodies = []
    for data in pages:
        x = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
        body = re.search(r"<w:body>(.*)</w:body>", x, re.S).group(1)
        bodies.append(re.sub(r"<w:sectPr\b.*?</w:sectPr>\s*$", "", body, flags=re.S))
    base = first.read("word/document.xml").decode("utf-8")
    sect = re.search(r"<w:sectPr\b.*?</w:sectPr>(?=\s*</w:body>)", base, re.S).group(0)
    brk = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
    merged = re.sub(r"<w:body>.*</w:body>", lambda _m: "<w:body>" + brk.join(bodies) + sect + "</w:body>", base, flags=re.S)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in first.namelist():
            z.writestr(n, merged.encode("utf-8") if n == "word/document.xml" else first.read(n))
    return out.getvalue()
