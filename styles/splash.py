"""首頁開場動畫（約 5 秒）。純 HTML／CSS，只管畫面，不碰登入、資料庫或任何業務運算。

- 每次瀏覽（Streamlit session）只在第一次進首頁時播放，用 st.session_state 記錄。
- 「略過」用原生 <details>/<summary>，不需要 JavaScript；滑鼠、觸控、鍵盤都能操作。
- 使用者的系統設定為減少動態（prefers-reduced-motion）時完全不顯示。
- 蓋板的靜止狀態就是隱藏，只有動畫進行中才看得到；動畫沒有執行時也不會擋住首頁。
"""
from __future__ import annotations

import time

import streamlit as st

from styles.portal_theme import FIRE_RED, NAVY, PAGE_BG

STATE_KEY = "_splash_started_at"
DURATION = 5.0   # 秒，含最後的淡出

SPLASH_HTML = f"""
<style>
.st-key-pt-splash, div:has(> .st-key-pt-splash) {{
    position: absolute;   /* 不佔版面，首頁排版與沒有動畫時相同 */
}}
.pt-splash, .pt-splash-skip {{
    font-family: "Noto Sans TC", "Microsoft JhengHei", "微軟正黑體", "PingFang TC", "Heiti TC", sans-serif;
    position: fixed;
    visibility: hidden;
    opacity: 0;
    animation: pt-splash-cover {DURATION}s linear both;
}}
.pt-splash {{
    inset: 0;
    z-index: 1000000;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 0 1.5rem;
    overflow: hidden;
    text-align: center;
    background: {NAVY};
    color: {PAGE_BG};
}}
/* 標題比底色早一點淡出，才不會和底下的首頁文字疊在一起 */
.pt-splash-inner {{
    width: 100%;
    animation: pt-splash-out {DURATION}s linear both;
}}
.pt-splash-org, .pt-splash-dept {{
    line-height: 1.4;
    animation: pt-splash-rise 1s cubic-bezier(0.22, 1, 0.36, 1) both;
}}
.pt-splash-org {{
    font-size: 3.5rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    margin-right: -0.08em;   /* 抵銷最後一字的字距，維持置中 */
    animation-delay: 0.3s;
}}
.pt-splash-dept {{
    font-size: 1.75rem;
    font-weight: 500;
    letter-spacing: 0.2em;
    margin-right: -0.2em;
    animation-delay: 1.9s;
}}
/* 紅線：先由左到右掃過整個畫面，再收成兩行標題中間的短線 */
.pt-splash-line {{
    position: relative;
    width: 100%;
    height: 4px;
    margin: 1.5rem 0;
}}
.pt-splash-line span {{
    position: absolute;
    top: 0;
    left: 50%;
    width: 100vw;
    height: 100%;
    margin-left: -50vw;
    background: {FIRE_RED};
    animation: pt-splash-sweep 1.5s cubic-bezier(0.65, 0, 0.35, 1) 1s both;
}}
.pt-splash-skip {{
    top: 1.25rem;
    right: 1.5rem;
    z-index: 1000001;
    margin: 0;
    border: 0;
    background: none;
}}
.pt-splash-skip summary {{
    display: flex;
    align-items: center;
    justify-content: center;
    min-width: 5rem;
    min-height: 2.75rem;
    padding: 0 1.25rem;
    border: 1px solid {PAGE_BG};
    border-radius: 12px;
    background: {NAVY};
    color: {PAGE_BG};
    font-size: 1rem;
    font-weight: 500;
    list-style: none;
    cursor: pointer;
}}
.pt-splash-skip summary::-webkit-details-marker {{
    display: none;
}}
.pt-splash-skip summary:hover {{
    background: {PAGE_BG};
    color: {NAVY};
}}
.pt-splash-skip summary:focus-visible {{
    outline: 3px solid {PAGE_BG};
    outline-offset: 3px;
}}
/* 按下「略過」後 details 變成 open，蓋板與按鈕立即收起 */
.pt-splash-skip[open], .pt-splash-skip[open] + .pt-splash {{
    display: none;
}}
@keyframes pt-splash-cover {{
    0%, 86% {{ opacity: 1; visibility: visible; }}
    99.9% {{ opacity: 0; visibility: visible; }}
    100% {{ opacity: 0; visibility: hidden; }}
}}
@keyframes pt-splash-out {{
    0%, 80% {{ opacity: 1; }}
    88%, 100% {{ opacity: 0; }}
}}
@keyframes pt-splash-rise {{
    from {{ opacity: 0; transform: translateY(14px); }}
    to {{ opacity: 1; transform: none; }}
}}
@keyframes pt-splash-sweep {{
    0% {{ clip-path: inset(0 100% 0 0); }}
    55% {{ clip-path: inset(0 0 0 0); }}
    100% {{ clip-path: inset(0 calc(50% - 3rem) 0 calc(50% - 3rem)); }}
}}
@media (max-width: 768px) {{
    .pt-splash-org {{ font-size: min(2.1rem, 8vw); letter-spacing: 0.04em; margin-right: -0.04em; }}
    .pt-splash-dept {{ font-size: min(1.2rem, 4.8vw); letter-spacing: 0.12em; margin-right: -0.12em; }}
    .pt-splash-line {{ height: 3px; margin: 1.1rem 0; }}
    .pt-splash-skip {{ top: 1rem; right: 1rem; }}
}}
@media (prefers-reduced-motion: reduce) {{
    .pt-splash, .pt-splash-skip {{ display: none; }}
}}
</style>
<details class="pt-splash-skip"><summary>略過</summary></details>
<div class="pt-splash"><div class="pt-splash-inner"><div class="pt-splash-org">臺東縣義勇消防總隊</div><div class="pt-splash-line"><span></span></div><div class="pt-splash-dept">民力運用及訓練科</div></div></div>
"""


def render_splash() -> None:
    """首頁最前面呼叫一次。

    容器每次都建立（沒內容時不顯示也不佔位），後面元件的順序才不會因為動畫結束而改變。
    播放期間若頁面剛好重新執行，會送出相同內容讓動畫接著播，不會中斷也不會重播。
    """
    slot = st.container(key="pt-splash")
    now = time.time()
    started = st.session_state.setdefault(STATE_KEY, now)
    if now - started < DURATION:
        slot.markdown(SPLASH_HTML, unsafe_allow_html=True)
