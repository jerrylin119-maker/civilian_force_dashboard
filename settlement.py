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

MODULE_REVISION = 1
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

    @property
    def agencies(self):
        return [a["agency"] for a in self.approvals if a["agency"]]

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
    approvals = [{"agency": a, "date": "", "doc_no": "", "amount": amt, "ref": ""} for a, amt in groups.items()]
    if case is not None and len(approvals) == 1:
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
        contact_phone=getattr(ctx, "contact_phone", "") or "")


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
    return f"有關本局辦理「{s.plan_name}」核銷及成果資料，請察核。"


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
    out.append("憑證黏貼單、收據及存摺影本乙份。")
    out.append("成果照片。")
    if len(s.agencies) > 1:
        out.append("支出機關分攤表及支出科目表分攤表各乙份。")
    if s.plan_type == "equipment":
        out.append("設備增加單報表。")
    return out


def sections(s):
    approvals = []
    for a in s.approvals:
        when = a["date"] or "　　年　　月　　日"
        doc = a["doc_no"] or "　　字第　　　　號"
        ref = f"（案號：{a['ref']}）" if a["ref"] else ""
        approvals.append(f"{a['agency']}{when}{doc}函核定，補助經費{pg._yuan_zheng(a['amount'])}{ref}")
    one = "依據" + "及".join(approvals)
    if len(approvals) > 1:
        one += f"，合計補助經費{pg._yuan_zheng(s.approved_total)}"
    one += "。"
    subsidy = s.actual_total - s.self_fund_actual
    two = (f"本案總經費{pg._yuan_zheng(s.actual_total)}，其中由{s.funders}補助本局辦理「{s.plan_name}」"
           f"新台幣{pg.money(subsidy)}元")
    if s.self_fund_actual:
        two += f"，餘新台幣{pg.money(s.self_fund_actual)}元自籌"
    two += f"，{_done_text(s)}，建請鈞長准予辦理補助款核銷事宜。"
    three = "檢陳本案成果資料，謹請惠予開立本局自行收納款項收據及函文辦理請款事宜，相關成果資料如下："
    subs = [f"（{pg._CN_PLAIN[i]}）{t}" for i, t in enumerate(attachment_list(s))]
    return [("一、", one, []), ("二、", two, []), ("三、", three, subs)]


def meet_units(s):
    units = [u for u in (s.lead, GENERAL_AFFAIRS, "會計室") if u]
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
    return "  \n".join(lines)


# ---------------------------------------------------------------- 5. 實際總收入支出明細表（公所）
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
                 f"聯絡電話：{s.contact_phone}"):
        p = doc.add_paragraph()
        pg._set_font(p.add_run(text), 12)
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
    put("B5", fiscal_year or (s.report_date.year - 1911), border=False, align=left)
    put("A6", "補助編號:", border=False, align=left)
    put("B6", county_ref, border=False, align=left)
    put("A7", "計畫名稱:", border=False, align=left)
    put("B7", f"臺東縣消防局辦理「{s.plan_name}」", border=False, align=left)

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
    return buf.getvalue()
