"""義消統一登入的帳號核對。

帳號密碼跟「義消專長資料庫」共用同一張 Google 試算表的「系統帳號備份」，
做法對齊 volunteer_assessment 的 utils/cloud_accounts.py：
服務帳戶唯讀、PBKDF2-SHA256、26 萬次、只接受狀態為「啟用」的帳號。

「加密密碼(管理員查看用)」這一欄一律不讀。Google 登入則查另一張對照表。
這個檔案不依賴 Streamlit，方便單元測試。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re

ROLE_UNIT = "unit"
ROLE_BATTALION = "battalion"
ROLE_ADMIN = "admin"
ROLES = (ROLE_UNIT, ROLE_BATTALION, ROLE_ADMIN)
ROLE_LABELS = {ROLE_UNIT: "單位", ROLE_BATTALION: "大隊", ROLE_ADMIN: "民力科"}

ACCOUNT_TAB = "系統帳號備份"
MAP_UNIT_TAB = "單位"
MAP_EMAIL_TAB = "信箱"

GOOGLE_NOT_REGISTERED = "此 Google 帳號尚未登記，請與業務科聯繫，方能使用Google帳號登入"

DEFAULT_SCHEME = "pbkdf2_sha256_260000_bytes"
_SCHEME_RE = re.compile(r"^pbkdf2_sha256_(\d+)_(bytes|text)$")

# 只列名稱，不放任何密碼或金鑰。
SECRET_SERVICE_ACCOUNT = "GOOGLE_SERVICE_ACCOUNT"
SECRET_ACCOUNT_SHEET = "ACCOUNT_SHEET_ID"
SECRET_HASH_SCHEME = "ACCOUNT_HASH_SCHEME"
SECRET_MAP_SHEET = "SSO_MAP_SHEET_ID"
SECRET_SSO = "SSO_SHARED_SECRET"
SECRET_TRAINING_URL = "SSO_TARGET_TRAINING_URL"
AUTH_FIELDS = ("redirect_uri", "cookie_secret", "client_id", "client_secret", "server_metadata_url")

SPECIALTY_URL = "https://ttfd-volunteer.streamlit.app/"
ASSESSMENT_URL = "https://volunteerassessment.streamlit.app/"
JUMP_TARGETS = (
    {"key": "specialty", "label": "義消專長資料庫", "url": SPECIALTY_URL},
    {"key": "assessment", "label": "義勇消防組織業務自主評核", "url": ASSESSMENT_URL},
    {"key": "training", "label": "116年義消訓練管制系統", "url": ""},
)

_ACCOUNT_ALIASES = {
    "account": ("帳號", "帳號id", "account"),
    "org": ("所屬單位", "單位", "單位名稱"),
    "role": ("角色", "role"),
    "display": ("顯示名稱", "名稱", "displayname"),
    "status": ("狀態", "status"),
    "hash": ("密碼雜湊", "密碼雜湊值"),
    "salt": ("密碼鹽值", "鹽值"),
}
_UNIT_ALIASES = {
    "account": ("帳號id", "帳號", "accountid", "acct"),
    "unit": ("專長資料庫單位名稱", "單位名稱", "所屬單位", "單位"),
    "battalion": ("所屬大隊", "大隊"),
    "role": ("角色", "role"),
    "status": ("status", "狀態", "啟用"),
}
_EMAIL_ALIASES = {
    "email": ("email", "e-mail", "信箱", "電子郵件", "google信箱", "google帳號"),
    "account": ("帳號id", "帳號", "accountid", "acct"),
    "unit": ("單位名稱", "所屬單位", "單位"),
    "role": ("角色", "role"),
    "enabled": ("啟用", "狀態", "status", "enabled"),
}

_ADMIN_WORDS = {"admin", "管理員", "管理者", "系統管理員", "民力科", "民力訓練科", "民力運用及訓練科", "業務科", "hq"}
_BATTALION_WORDS = {"battalion", "大隊", "大隊帳號"}
_UNIT_WORDS = {"unit", "單位", "分隊", "分隊帳號", "分隊承辦"}
_ENABLED = {"啟用", "已啟用", "是", "y", "yes", "true", "1"}
_DISABLED = {"停用", "已停用", "否", "n", "no", "false", "0"}

# 帳號表沒寫大隊時，用公開的編組補上。比對時臺、台視為相同。
_BATTALION_UNITS = {
    "臺東大隊": ["蘭嶼分隊", "綠島分隊", "知本分隊", "卑南分隊", "特種搜救分隊", "特搜分隊", "南王分隊",
               "大豐分隊", "豐田分隊", "臺東救護分隊", "臺東分隊", "搜救犬分隊"],
    "關山大隊": ["利稻分隊", "延平分隊", "鹿野分隊", "海端分隊", "池上分隊", "關山分隊"],
    "成功大隊": ["東河分隊", "泰源分隊", "都蘭分隊", "成功分隊", "長濱分隊"],
    "大武大隊": ["達仁分隊", "大溪分隊", "金峰分隊", "太麻里分隊", "大武分隊"],
}


class SheetFormatError(Exception):
    """試算表標題列對不上，無法安全讀取。"""


class HashSchemeError(Exception):
    """ACCOUNT_HASH_SCHEME 不是支援的寫法。"""


def fold_key(text) -> str:
    raw = "" if text is None else str(text)
    return raw.replace("\ufeff", "").replace(" ", "").replace("　", "").replace("臺", "台").strip().casefold()


def norm_header(text) -> str:
    return fold_key(text)


def _battalion_index():
    out = {}
    for battalion, units in _BATTALION_UNITS.items():
        for unit in units:
            out[fold_key(unit)] = battalion
    return out


UNIT_BATTALION = _battalion_index()


def hash_password(password: str, salt: str, scheme: str | None = None) -> str:
    name = (scheme or DEFAULT_SCHEME).strip() or DEFAULT_SCHEME
    matched = _SCHEME_RE.match(name)
    if not matched:
        raise HashSchemeError(name)
    rounds = int(matched.group(1))
    if matched.group(2) == "bytes":
        salt_bytes = bytes.fromhex(salt)
    else:
        salt_bytes = str(salt).encode("utf-8")
    digest = hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"), salt_bytes, rounds)
    return digest.hex()


def verify_password(password: str, salt: str, expected_hash: str, scheme: str | None = None) -> bool:
    try:
        digest = hash_password(password or "", salt, scheme)
    except HashSchemeError:
        raise
    except (ValueError, TypeError):
        return False
    expected = (expected_hash or "").strip().lower()
    if not expected:
        return False
    try:
        return hmac.compare_digest(digest.lower(), expected)
    except Exception:
        return False


def _header_map(headers, aliases: dict) -> dict:
    """標題 -> 欄號。含「加密密碼」的欄位直接跳過，不參與任何對應。"""
    index = {}
    for i, header in enumerate(headers):
        if "加密密碼" in str(header or ""):
            continue
        index.setdefault(norm_header(header), i)
    found = {}
    for key, names in aliases.items():
        for name in names:
            pos = index.get(norm_header(name))
            if pos is not None:
                found[key] = pos
                break
    return found


def _header_row(rows, groups) -> int:
    """前幾列裡，同時對上至少兩組已知標題的那一列。"""
    for i, row in enumerate(rows[:8]):
        norms = {norm_header(cell) for cell in row}
        hits = 0
        for group in groups:
            if any(norm_header(name) in norms for name in group):
                hits += 1
        if hits >= 2:
            return i
    return 0


def _cell(row, idx) -> str:
    if idx is None or idx >= len(row) or idx < 0:
        return ""
    return str(row[idx]).replace("\ufeff", "").strip()


def _require(found: dict, keys, label: str):
    missing = [key for key in keys if key not in found]
    if missing:
        raise SheetFormatError(label)


def parse_account_rows(rows) -> dict:
    """回傳 {帳號: 紀錄}。紀錄只有帳號欄位，不會帶出加密密碼。"""
    if not rows:
        raise SheetFormatError("系統帳號備份是空的")
    start = _header_row(rows, [_ACCOUNT_ALIASES["account"], _ACCOUNT_ALIASES["hash"], _ACCOUNT_ALIASES["status"]])
    found = _header_map(rows[start], _ACCOUNT_ALIASES)
    _require(found, ("account", "status", "hash", "salt"), "系統帳號備份")
    out = {}
    for row in rows[start + 1:]:
        if not row or not any(str(cell).strip() for cell in row):
            continue
        account = _cell(row, found.get("account"))
        if not account:
            continue
        out[account] = {
            "account": account,
            "org": _cell(row, found.get("org")),
            "role": _cell(row, found.get("role")),
            "display": _cell(row, found.get("display")),
            "status": _cell(row, found.get("status")),
            "hash": _cell(row, found.get("hash")),
            "salt": _cell(row, found.get("salt")),
        }
    return out


def _flag_enabled(value, blank_is_enabled: bool) -> bool:
    text = "" if value is None else str(value).strip()
    folded = text.casefold()
    if folded in _ENABLED or text in _ENABLED:
        return True
    if text == "" and blank_is_enabled:
        return True
    if folded in _DISABLED or text in _DISABLED or text == "":
        return False
    return False


def parse_unit_rows(rows) -> dict:
    """帳號ID -> {account, unit, battalion, role}。status 明確停用的列略過。"""
    if not rows:
        return {}
    start = _header_row(rows, [_UNIT_ALIASES["account"], _UNIT_ALIASES["unit"], _UNIT_ALIASES["battalion"]])
    found = _header_map(rows[start], _UNIT_ALIASES)
    if "account" not in found:
        raise SheetFormatError("單位")
    out = {}
    for row in rows[start + 1:]:
        if not row or not any(str(cell).strip() for cell in row):
            continue
        account = _cell(row, found.get("account"))
        if not account:
            continue
        if "status" in found and not _flag_enabled(_cell(row, found.get("status")), blank_is_enabled=True):
            continue
        out[fold_key(account)] = {
            "account": account,
            "unit": _cell(row, found.get("unit")),
            "battalion": _cell(row, found.get("battalion")),
            "role": _cell(row, found.get("role")),
        }
    return out


def parse_email_rows(rows) -> dict:
    """小寫 email -> {email, account, unit, role, enabled}。"""
    if not rows:
        raise SheetFormatError("信箱")
    start = _header_row(rows, [_EMAIL_ALIASES["email"], _EMAIL_ALIASES["enabled"]])
    found = _header_map(rows[start], _EMAIL_ALIASES)
    _require(found, ("email", "enabled"), "信箱")
    out = {}
    for row in rows[start + 1:]:
        if not row or not any(str(cell).strip() for cell in row):
            continue
        email = _cell(row, found.get("email")).lower()
        if not email or "@" not in email:
            continue
        enabled = _flag_enabled(_cell(row, found.get("enabled")), blank_is_enabled=False)
        rec = {
            "email": email,
            "account": _cell(row, found.get("account")),
            "unit": _cell(row, found.get("unit")),
            "role": _cell(row, found.get("role")),
            "enabled": enabled,
        }
        previous = out.get(email)
        if previous and previous["enabled"] and not enabled:
            continue
        out[email] = rec
    return out


def normalize_role(role_text, org="", account="") -> str:
    raw = "" if role_text is None else str(role_text).strip()
    compact = raw.replace(" ", "").replace("　", "")
    folded = compact.casefold()
    if folded in _ADMIN_WORDS or compact in _ADMIN_WORDS:
        return ROLE_ADMIN
    if folded in _BATTALION_WORDS or compact in _BATTALION_WORDS:
        return ROLE_BATTALION
    if folded in _UNIT_WORDS or compact in _UNIT_WORDS:
        return ROLE_UNIT
    if compact:
        if "admin" in folded or any(word in compact for word in ("管理員", "民力", "業務科")):
            return ROLE_ADMIN
        if "大隊" in compact and "分隊" not in compact:
            return ROLE_BATTALION
        if "分隊" in compact or "單位" in compact:
            return ROLE_UNIT
    org_text = "" if org is None else str(org).strip()
    acct = fold_key(account)
    if acct in {"admin", "管理員"} or fold_key(org_text) in {fold_key(w) for w in _ADMIN_WORDS}:
        return ROLE_ADMIN
    if "大隊" in org_text and "分隊" not in org_text:
        return ROLE_BATTALION
    return ROLE_UNIT


def infer_battalion(unit: str, role: str = "") -> str:
    name = "" if unit is None else str(unit).strip()
    found = UNIT_BATTALION.get(fold_key(name))
    if found:
        return found
    if "大隊" in name and "分隊" not in name:
        return name
    return ""


def _identity(*, acct, unit, role, battalion, display, method, email=""):
    return {
        "acct": str(acct or ""),
        "unit": str(unit or ""),
        "role": role if role in ROLES else ROLE_UNIT,
        "battalion": str(battalion or ""),
        "display": str(display or unit or acct or ""),
        "method": method,
        "email": str(email or ""),
    }


def identity_from_account(rec: dict, unit_index: dict | None = None) -> dict:
    mapped = (unit_index or {}).get(fold_key(rec.get("account")))
    unit = ((mapped or {}).get("unit") or rec.get("org") or "")
    role_text = (mapped or {}).get("role") or rec.get("role") or ""
    battalion = (mapped or {}).get("battalion") or ""
    role = normalize_role(role_text, unit or rec.get("org") or "", rec.get("account"))
    if not battalion:
        battalion = infer_battalion(unit or rec.get("org") or "", role)
    if role == ROLE_BATTALION and not battalion:
        battalion = unit or rec.get("org") or ""
    display = rec.get("display") or unit or rec.get("account")
    return _identity(acct=rec.get("account"), unit=unit, role=role, battalion=battalion,
                     display=display, method="password")


def authenticate(rows, account: str, password: str, scheme: str | None = None, unit_rows=None):
    """核對帳號密碼。失敗時訊息一律是「帳號或密碼錯誤」，不透露帳號是否存在。"""
    key = fold_key(account)
    if not key or not str(password or ""):
        return None, "請輸入帳號與密碼"
    try:
        book = parse_account_rows(rows)
    except SheetFormatError:
        raise
    except HashSchemeError:
        raise
    rec = None
    for item in book.values():
        if fold_key(item["account"]) == key:
            rec = item
            break
    invalid = rec is None or rec.get("status") != "啟用" or not rec.get("hash") or not rec.get("salt")
    try:
        if invalid:
            verify_password(password, "00112233445566778899aabbccddeeff", "00", scheme)
            ok = False
        else:
            ok = verify_password(password, rec["salt"], rec["hash"], scheme)
    except HashSchemeError:
        return None, "帳號驗證設定不正確，請與業務科聯繫。"
    if not ok:
        return None, "帳號或密碼錯誤"
    try:
        unit_index = parse_unit_rows(unit_rows) if unit_rows else {}
    except SheetFormatError:
        unit_index = {}
    return identity_from_account(rec, unit_index), ""


def resolve_google_email(email: str, email_rows, unit_rows=None):
    """依小寫 email 找對照表。沒登記或未啟用都回 not_registered / not_enabled。"""
    key = ("" if email is None else str(email)).strip().lower()
    if not key:
        return None, "no_email"
    found = parse_email_rows(email_rows)
    rec = found.get(key)
    if rec is None:
        return None, "not_registered"
    if not rec.get("enabled"):
        return None, "not_enabled"
    try:
        units = parse_unit_rows(unit_rows) if unit_rows else {}
    except SheetFormatError:
        units = {}
    mapped = units.get(fold_key(rec.get("account"))) if rec.get("account") else None
    unit = rec.get("unit") or (mapped or {}).get("unit") or ""
    role_text = rec.get("role") or (mapped or {}).get("role") or ""
    battalion = (mapped or {}).get("battalion") or ""
    role = normalize_role(role_text, unit, rec.get("account"))
    if not battalion:
        battalion = infer_battalion(unit, role)
    if role == ROLE_BATTALION and not battalion:
        battalion = unit
    acct = rec.get("account") or key
    return _identity(acct=acct, unit=unit, role=role, battalion=battalion, display=unit or acct,
                     method="google", email=key), ""


def coerce_service_account(raw):
    """接受 JSON 字串或字典。缺 client_email、private_key 就視為沒設定。"""
    if raw is None:
        return None
    data = None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
    else:
        try:
            data = dict(raw)
        except Exception:
            return None
    if not isinstance(data, dict):
        return None
    email = str(data.get("client_email") or "").strip()
    key = str(data.get("private_key") or "").strip()
    if not email or not key:
        return None
    return data


def secret_text(secrets, key) -> str:
    if secrets is None:
        return ""
    try:
        value = secrets.get(key, "")
    except Exception:
        return ""
    if value is None or isinstance(value, (dict, list)):
        return ""
    return str(value).strip()


def auth_section_exists(secrets) -> bool:
    if secrets is None:
        return False
    try:
        auth = secrets.get("auth")
    except Exception:
        return False
    if not auth:
        return False
    try:
        return len(dict(auth)) > 0
    except Exception:
        return True


def auth_is_ready(secrets) -> bool:
    """[auth] 裡登入真正會用到的欄位都有值，才顯示 Google 按鈕。"""
    if not auth_section_exists(secrets):
        return False
    try:
        data = dict(secrets.get("auth"))
    except Exception:
        return False
    return all(str(data.get(field) or "").strip() for field in AUTH_FIELDS)


def build_jump_links(identity: dict, secret: str, training_url: str = "", *, now=None, nonce=None):
    """每個系統一條帶 sso 的網址。密鑰或網址不足時 url 為 None，並附上給畫面看的說明。"""
    import sso

    secret_text_value = "" if secret is None else str(secret).strip()
    links = []
    for target in JUMP_TARGETS:
        base = target["url"] or ("" if training_url is None else str(training_url).strip())
        if not secret_text_value:
            links.append({**target, "url": None, "note": "尚未設定 SSO_SHARED_SECRET，暫時無法帶入登入狀態。"})
            continue
        if not base:
            links.append({**target, "url": None, "note": "尚未設定訓練系統網址（SSO_TARGET_TRAINING_URL）。"})
            continue
        try:
            token = sso.sign_token(secret_text_value, identity, now=now, nonce=nonce)
            links.append({**target, "url": sso.append_sso(base, token), "note": ""})
        except sso.TokenError:
            links.append({**target, "url": None, "note": "網址或登入資料不正確，暫時無法產生連結。"})
    return links
