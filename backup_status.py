# -*- coding: utf-8 -*-
"""雲端備份的金鑰讀取與結果紀錄。

網站每次重啟都會用 GitHub 上的備份還原，備份沒成功，之後改的資料就會消失。
這裡記住最近一次備份的結果，讓維護畫面能直接顯示成功或失敗。
"""
import threading
from datetime import datetime, timedelta, timezone

PAT_NAME = "github_pat"

_LOCK = threading.Lock()   # 同時多筆異動時依序推送，避免互相覆蓋
_LAST = {}                 # 最近一次備份結果；網站重啟後清空


def _is_section(value):
    return hasattr(value, "keys")


def pat_from_secrets(secrets):
    """從 Secrets 找備份金鑰。貼在某個 [區段] 底下時會被算進該區段，也一併找。"""
    try:
        top = secrets.get(PAT_NAME)
        if top and not _is_section(top):
            return str(top).strip()
        for name in secrets.keys():
            section = secrets.get(name)
            if _is_section(section):
                nested = section.get(PAT_NAME)
                if nested and not _is_section(nested):
                    return str(nested).strip()
    except Exception:
        pass   # 沒有 Secrets 檔（例如本機）時當作沒設定
    return ""


def explain_error(error):
    """把 GitHub 的錯誤換成承辦人看得懂的說明。"""
    text = str(error or "").strip()
    if "401" in text:
        return "備份金鑰無效或已過期，請重新產生金鑰"
    if "403" in text:
        return "備份金鑰沒有寫入權限，或 GitHub 暫時限制使用"
    if "404" in text:
        return "備份金鑰看不到這個 GitHub 專案，請確認金鑰有勾選這個專案"
    if "409" in text:
        return "同時有另一筆備份在寫入，請再備份一次"
    return f"無法寫入 GitHub（{text or '原因不明'}）"


def record(ok, error=""):
    tw_now = datetime.now(timezone(timedelta(hours=8)))
    _LAST.clear()
    _LAST.update(ok=bool(ok), time=tw_now.strftime("%Y-%m-%d %H:%M:%S"),
                 error="" if ok else explain_error(error))


def last_result():
    return dict(_LAST)


def run_backup(push, pat):
    """執行一次備份並記住結果。push(pat) 回傳 (成功與否, 摘要, 錯誤訊息)。"""
    with _LOCK:
        try:
            ok, summary, err = push(pat)
        except Exception as e:
            ok, summary, err = False, "", str(e)
        record(ok, err)
        return ok, summary, err


def banner(pat):
    """維護畫面上方要顯示的備份狀態：(類型, 文字)；還沒有可以說的就回傳 None。"""
    if not pat:
        return "error", ("⚠️ **尚未設定備份金鑰，現在輸入的資料在網站重啟後會消失。** "
                         "請在 Streamlit 的 Secrets 設定 `github_pat`。")
    last = last_result()
    if not last:
        return None
    if last["ok"]:
        return "success", f"☁️ 最近一次雲端備份成功：{last['time']}（台灣時間）"
    return "error", (f"⚠️ **雲端備份失敗（{last['time']}），剛才的修改在網站重啟後會消失。** "
                     f"原因：{last['error']}。")
