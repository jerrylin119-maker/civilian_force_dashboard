"""首頁標題橫幅的開場動畫（約 5 秒）。純 HTML／CSS，只管畫面，不碰登入、資料庫或任何業務運算。

動畫疊在首頁標題橫幅上面，播完淡出露出原本的標題；頁面其他地方不受影響，播放中照常可以操作。

- 每次瀏覽（Streamlit session）只在第一次進首頁時播放，用 st.session_state 記錄。
- 「略過」用原生 <details>/<summary>，不需要 JavaScript；滑鼠、觸控、鍵盤都能操作。
- 使用者的系統設定為減少動態（prefers-reduced-motion）時完全不顯示。
- 蓋板的靜止狀態就是隱藏，只有動畫進行中才看得到；動畫沒有執行時也不會擋住標題。
"""
from __future__ import annotations

import time

import streamlit as st

from styles.portal_theme import FIRE_RED, NAVY, PAGE_BG

STATE_KEY = "_splash_started_at"
DURATION = 5.0   # 秒，含最後的淡出

SPLASH_HTML = f"""<div class="pt-splash-box"><style>
.main-header:has(> .pt-splash-box) {{
    position: relative;
}}
.pt-splash, .pt-splash-skip {{
    position: absolute;
    visibility: hidden;
    opacity: 0;
    animation: pt-splash-cover {DURATION}s linear both;
}}
.pt-splash {{
    inset: 0;
    z-index: 1;
    display: flex;
    flex-direction: column;
    justify-content: center;
    padding: 0 1.5rem;
    overflow: hidden;
    border-radius: inherit;
    background: {NAVY};
    color: {PAGE_BG};
}}
.pt-splash-box {{
    border-radius: inherit;
}}
.pt-splash-inner {{
    animation: pt-splash-out {DURATION}s linear both;   /* 文字比底色早淡出，才不會和原標題疊在一起 */
}}
.pt-splash-motto {{
    display: flex;
    flex-wrap: wrap;
    gap: 0 0.6em;
    padding-right: 5rem;   /* 讓開「略過」按鈕 */
    font-size: 1.6rem;
    font-weight: 700;
    line-height: 1.3;
}}
.pt-splash-motto span, .pt-splash-dept {{
    animation: pt-splash-rise 0.8s cubic-bezier(0.22, 1, 0.36, 1) 0.2s both;
}}
.pt-splash-motto span + span {{
    animation-delay: 0.9s;
}}
.pt-splash-dept {{
    font-size: 1.1rem;
    font-weight: 500;
    line-height: 1.4;
    letter-spacing: 0.12em;
    animation-delay: 2.4s;
}}
/* 紅線：先由左到右掃過整個橫幅，再收成標題下方的短線 */
.pt-splash-line {{
    height: 3px;
    margin: 0.5rem -1.5rem;
    background: {FIRE_RED};
    animation: pt-splash-sweep 1.4s cubic-bezier(0.65, 0, 0.35, 1) 1.6s both;
}}
.pt-splash-skip {{
    top: 0.75rem;
    right: 0.75rem;
    z-index: 2;
    margin: 0;
    border: 0;
    background: none;
}}
.pt-splash-skip summary {{
    display: flex;
    align-items: center;
    justify-content: center;
    min-width: 4rem;
    min-height: 2.25rem;
    padding: 0 0.9rem;
    border: 1px solid {PAGE_BG};
    border-radius: 10px;
    background: {NAVY};
    color: {PAGE_BG};
    font-size: 0.9rem;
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
    outline: 2px solid {PAGE_BG};
    outline-offset: 2px;
}}
/* 按下「略過」後 details 變成 open，蓋板與按鈕立即收起 */
.pt-splash-skip[open], .pt-splash-skip[open] + .pt-splash {{
    display: none;
}}
@keyframes pt-splash-cover {{
    0%, 88% {{ opacity: 1; visibility: visible; }}
    99.9% {{ opacity: 0; visibility: visible; }}
    100% {{ opacity: 0; visibility: hidden; }}
}}
@keyframes pt-splash-out {{
    0%, 82% {{ opacity: 1; }}
    90%, 100% {{ opacity: 0; }}
}}
@keyframes pt-splash-rise {{
    from {{ opacity: 0; transform: translateY(8px); }}
    to {{ opacity: 1; transform: none; }}
}}
@keyframes pt-splash-sweep {{
    0% {{ clip-path: inset(0 100% 0 0); }}
    55% {{ clip-path: inset(0 0 0 0); }}
    100% {{ clip-path: inset(0 calc(100% - 5.5rem) 0 1.5rem); }}
}}
@media (max-width: 768px) {{
    .pt-splash {{ padding: 0 1rem; }}
    .pt-splash-motto {{ flex-direction: column; font-size: min(1.35rem, 5.6vw); }}
    .pt-splash-dept {{ font-size: 1rem; }}
    .pt-splash-line {{ margin: 0.6rem -1rem; animation-name: pt-splash-sweep-narrow; }}
    .pt-splash-skip summary {{ min-height: 2.75rem; }}
    /* 手機一進站時側邊欄是展開的，會蓋住標題；先停在開頭，收起側邊欄才開始播 */
    body:has([data-testid="stSidebar"]:is([data-collapsed="false"], [aria-expanded="true"])) .pt-splash-box * {{
        animation-play-state: paused;
    }}
}}
@keyframes pt-splash-sweep-narrow {{
    0% {{ clip-path: inset(0 100% 0 0); }}
    55% {{ clip-path: inset(0 0 0 0); }}
    100% {{ clip-path: inset(0 calc(100% - 5rem) 0 1rem); }}
}}
@media (prefers-reduced-motion: reduce) {{
    .pt-splash, .pt-splash-skip {{ display: none; }}
}}
</style><details class="pt-splash-skip"><summary>略過</summary></details><div class="pt-splash"><div class="pt-splash-inner"><div class="pt-splash-motto"><span>Volunteer Firefighters.</span><span>It’s all about people.</span></div><div class="pt-splash-line"></div><div class="pt-splash-dept">民力運用及訓練科</div></div></div></div>"""


def _is_phone() -> bool:
    try:
        return "Mobi" in (st.context.headers.get("User-Agent") or "")
    except Exception:
        return False


def with_splash(header: str) -> str:
    """把動畫疊進 header_html() 產生的標題橫幅；這次瀏覽已經播過就原樣傳回。

    播放期間若頁面剛好重新執行，會送出相同內容讓動畫接著播，不會中斷也不會重播。
    手機要等側邊欄收起才開始播，伺服器不知道何時播完，所以固定送出相同內容；
    瀏覽器對同一個元素只會播一次，播完就保持隱藏。
    """
    now = time.time()
    started = st.session_state.setdefault(STATE_KEY, now)
    if now - started >= DURATION and not _is_phone():
        return header
    return header.removesuffix("</div>") + SPLASH_HTML + "</div>"
