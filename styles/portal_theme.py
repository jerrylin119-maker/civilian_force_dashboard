"""3 號系統「民力科系統入口網站／義消單一入口網」的外觀主題。

設計語言與 2 號系統「義消專長資料庫及服務證」（styles/volunteer_theme.py）一致，
只管畫面樣式，不碰登入、SSO、資料庫或任何業務運算。

頁面入口（app.py）呼叫 apply_portal_theme() 一次；portal_ui.py 等顯示層只用
header_html()／system_card() 這類純外觀的小工具。

配色：
- 主色 深海軍藍 #0F2942：標頭、主要按鈕、標題
- 背景 淺灰 #F6F8FB；卡片 白底 #FFFFFF、細邊框 #E2E8F0、圓角 12px
- 強調色 消防紅 #C53030：只用在品牌標記與重點警示
"""
from __future__ import annotations

from html import escape

import streamlit as st

NAVY = "#0F2942"
NAVY_HOVER = "#1B3B5C"
NAVY_TINT = "#EEF3F8"
PAGE_BG = "#F6F8FB"
CARD_BG = "#FFFFFF"
BORDER = "#E2E8F0"
BORDER_STRONG = "#CBD5E1"
FIRE_RED = "#C53030"
FIRE_RED_TINT = "#FFF5F5"
TEXT = "#1A202C"
BODY = "#334155"
MUTED = "#64748B"
RADIUS = "12px"

BRAND_LABEL = "臺東消防"

_FONT_STACK = '"Noto Sans TC", "Microsoft JhengHei", "微軟正黑體", "PingFang TC", "Heiti TC", sans-serif'

THEME_CSS = f"""
<style>
/* ===================================================================
   基本：字體、背景、標題
   =================================================================== */
html, body, .stApp, .stApp button, .stApp input, .stApp textarea, .stApp select {{
    font-family: {_FONT_STACK};
}}
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
    background-color: {PAGE_BG};
}}
[data-testid="stHeader"] {{
    background-color: rgba(246, 248, 251, 0.85);
}}
[data-testid="stMainBlockContainer"] {{
    padding-top: 4.2rem;  /* 讓開 Streamlit 頂端工具列（約 3.75rem），標頭才不會被蓋住 */
    padding-bottom: 3rem;
    max-width: 1440px;
}}
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5 {{
    color: {NAVY};
    font-weight: 700;
    letter-spacing: 0.01em;
}}

/* ===================================================================
   系統標頭橫幅（沿用 .main-header，三個畫面共用）
   =================================================================== */
.main-header {{
    background: {NAVY};
    color: #FFFFFF;
    border-radius: {RADIUS};
    padding: 1.1rem 1.5rem 1.05rem 1.5rem;
    margin-bottom: 1rem;
    border-left: 6px solid {FIRE_RED};
    box-shadow: 0 4px 14px rgba(15, 41, 66, 0.12);
}}
.main-header .pt-header-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem 1.5rem;
    flex-wrap: wrap;
}}
.main-header h1 {{
    color: #FFFFFF !important;
    font-size: 1.5rem;
    font-weight: 700;
    margin: 0;
    padding: 0;
    line-height: 1.35;
}}
.main-header p {{
    color: #C9D6E3;
    font-size: 0.86rem;
    margin: 0.4rem 0 0 0;
}}
.main-header .pt-brand {{
    display: inline-block;
    background: {FIRE_RED};
    color: #FFFFFF;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    padding: 0.18rem 0.55rem;
    border-radius: 999px;
    margin-right: 0.6rem;
    vertical-align: middle;
}}
.main-header .pt-header-side {{
    margin-left: auto;
    color: #C9D6E3;
    font-size: 0.82rem;
    line-height: 1.6;
    text-align: right;
}}
.main-header .pt-header-side strong {{
    color: #FFFFFF;
}}

/* ===================================================================
   頁面區塊說明（原本各色漸層的說明框，統一為白底卡片）
   =================================================================== */
.pt-section-intro {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-left: 5px solid {NAVY};
    border-radius: {RADIUS};
    padding: 1.05rem 1.35rem;
    margin-bottom: 1.2rem;
    box-shadow: 0 1px 2px rgba(15, 41, 66, 0.04);
}}
.pt-section-intro h3 {{
    color: {NAVY};
    font-size: 1.25rem;
    margin: 0 0 0.35rem 0;
    padding: 0;
}}
.pt-section-intro p {{
    color: {BODY};
    font-size: 0.95rem;
    line-height: 1.65;
    margin: 0 0 0.55rem 0;
}}
.pt-section-intro p:last-child {{
    margin-bottom: 0;
}}
.pt-section-intro.pt-intro-alert {{
    border-left-color: {FIRE_RED};
}}
.pt-section-intro.pt-intro-alert h3 {{
    color: {FIRE_RED};
}}
.pt-chip {{
    display: inline-block;
    font-size: 0.84rem;
    color: {NAVY};
    background: {NAVY_TINT};
    border: 1px solid #D5DFEA;
    border-radius: 999px;
    padding: 2px 12px;
}}

/* 補捐助專區歡迎區塊 */
.pt-hero {{
    background: {NAVY};
    border-radius: {RADIUS};
    padding: 1.3rem 1.6rem;
    margin-bottom: 1.2rem;
    color: #FFFFFF;
    box-shadow: 0 4px 14px rgba(15, 41, 66, 0.12);
}}
.pt-hero h2 {{
    color: #FFFFFF !important;
    font-size: 1.4rem;
    margin: 0 0 0.4rem 0;
    padding: 0;
}}
.pt-hero p {{
    color: #C9D6E3;
    font-size: 0.98rem;
    line-height: 1.65;
    margin: 0;
}}

/* 公告欄（交辦協助事項）標題 */
.pt-notice-head {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-left: 5px solid {FIRE_RED};
    border-radius: {RADIUS};
    padding: 0.8rem 1.3rem;
    margin-bottom: 0.5rem;
}}
.pt-notice-head .pt-notice-title {{
    font-size: 1.08rem;
    font-weight: 700;
    color: {NAVY};
}}
.pt-notice-head .pt-notice-sub {{
    font-size: 0.84rem;
    color: {MUTED};
    margin-left: 0.8rem;
}}

/* ===================================================================
   白底卡片：KPI、展開區塊、表單、外框容器
   =================================================================== */
[data-testid="stMetric"] {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: {RADIUS};
    padding: 0.9rem 1rem 0.8rem 1rem;
    min-height: 108px;
    height: 100%;
    box-shadow: 0 1px 2px rgba(15, 41, 66, 0.04);
}}
[data-testid="stMetricLabel"] {{
    color: {MUTED};
    font-weight: 600;
}}
[data-testid="stMetricLabel"] p {{
    font-size: 0.86rem;
}}
[data-testid="stMetricValue"] {{
    color: {NAVY};
    font-weight: 700;
}}
[data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]) {{
    align-items: stretch;
}}
[data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]) > [data-testid="stColumn"] > [data-testid="stVerticalBlock"],
[data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]) > [data-testid="stColumn"] [data-testid="stElementContainer"]:has([data-testid="stMetric"]) {{
    height: 100%;
}}

/* 舊版 HTML KPI 卡片（.metric-card）也改成同一套樣式 */
.metric-card {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-top: 4px solid {NAVY};
    border-radius: {RADIUS};
    padding: 0.95rem 1.1rem;
    text-align: left;
    box-shadow: 0 1px 2px rgba(15, 41, 66, 0.04);
}}
.metric-card-alert {{
    border-top-color: {FIRE_RED};
    background: {CARD_BG};
}}
.metric-card-warning, .metric-card-success {{
    border-top-color: {NAVY};
}}
.metric-title {{
    color: {MUTED};
    font-size: 0.86rem;
    font-weight: 600;
    margin-bottom: 0.3rem;
}}
.metric-value {{
    color: {NAVY};
    font-size: 1.75rem;
    font-weight: 700;
}}

[data-testid="stExpander"] details {{
    background: {CARD_BG};
    border: 1px solid {BORDER} !important;
    border-radius: {RADIUS} !important;
}}
[data-testid="stExpander"] summary {{
    font-weight: 600;
    color: {NAVY};
}}
[data-testid="stExpander"] summary:hover {{
    color: {NAVY_HOVER};
}}
[data-testid="stForm"] {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: {RADIUS};
    padding: 1.1rem 1.2rem;
}}
[data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stLayoutWrapper"] > [data-testid="stVerticalBlock"][height] {{
    border-radius: {RADIUS};
}}
[data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"] {{
    background: {CARD_BG};
}}

/* ===================================================================
   業務卡片、情境卡片、回饋卡片
   =================================================================== */
.guide-clean-container {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-left: 5px solid {NAVY};
    border-radius: {RADIUS};
    padding: 1.3rem 1.6rem;
    margin-bottom: 1.5rem;
    box-shadow: 0 1px 2px rgba(15, 41, 66, 0.04);
}}
.guide-clean-header {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.4rem 0;
    margin-bottom: 0.8rem;
}}
.guide-clean-title {{
    font-size: 1.22rem;
    font-weight: 700;
    color: {NAVY};
}}
.guide-clean-badge {{
    background: {NAVY_TINT};
    border: 1px solid #D5DFEA;
    color: {NAVY};
    padding: 0.2rem 0.65rem;
    border-radius: 999px;
    font-size: 0.8rem;
    font-weight: 600;
    margin-left: 0.8rem;
}}
.guide-desc-box {{
    background: {PAGE_BG};
    border: 1px solid {BORDER};
    border-left: 4px solid {NAVY};
    border-radius: 8px;
    padding: 0.9rem 1.2rem;
    color: {TEXT};
    font-size: 0.96rem;
    line-height: 1.65;
    margin-bottom: 0.8rem;
}}
.task-card {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: {RADIUS};
    padding: 1.15rem 1.35rem;
    margin-bottom: 1.1rem;
    box-shadow: 0 1px 2px rgba(15, 41, 66, 0.04);
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
}}
.task-card:hover {{
    border-color: {NAVY};
    box-shadow: 0 4px 14px rgba(15, 41, 66, 0.08);
}}
.task-card-highlighted {{
    border-left: 5px solid {FIRE_RED};
    background: {CARD_BG};
}}
.task-card-target-focus {{
    border: 2px solid {NAVY} !important;
    border-left: 7px solid {NAVY} !important;
    background: {NAVY_TINT} !important;
    box-shadow: 0 4px 16px rgba(15, 41, 66, 0.16) !important;
}}
.highlight-banner {{
    background: {FIRE_RED_TINT};
    border: 1px solid #FEB2B2;
    border-left: 5px solid {FIRE_RED};
    color: #9B2C2C;
    padding: 0.75rem 1rem;
    border-radius: 8px;
    font-size: 0.95rem;
    font-weight: 600;
    margin: 0.7rem 0 1rem 0;
    animation: pt-pulse-border 2.5s infinite;
}}
@keyframes pt-pulse-border {{
    0% {{ box-shadow: 0 0 0 0 rgba(197, 48, 48, 0.28); }}
    70% {{ box-shadow: 0 0 0 6px rgba(197, 48, 48, 0); }}
    100% {{ box-shadow: 0 0 0 0 rgba(197, 48, 48, 0); }}
}}
.feedback-card {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: {RADIUS};
    padding: 1.15rem 1.35rem;
    margin-bottom: 1rem;
    box-shadow: 0 1px 2px rgba(15, 41, 66, 0.04);
}}
.feedback-reply-box {{
    background: {PAGE_BG};
    border: 1px solid {BORDER};
    border-left: 4px solid {NAVY};
    padding: 0.8rem 1rem;
    border-radius: 8px;
    margin-top: 0.8rem;
    color: {TEXT};
    font-size: 0.92rem;
}}

/* 狀態標籤：保留原本的語意顏色，只統一形狀 */
.badge-status {{
    display: inline-block;
    padding: 0.18rem 0.6rem;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 600;
    margin-left: 0.5rem;
}}
.badge-normal {{ background: #dcfce7; color: #15803d; border: 1px solid #86efac; }}
.badge-running {{ background: {NAVY_TINT}; color: {NAVY}; border: 1px solid #C3D0DE; }}
.badge-planning {{ background: #fef3c7; color: #b45309; border: 1px solid #fde68a; }}
.badge-reimburse {{ background: #ffedd5; color: #c2410c; border: 1px solid #fdba74; }}
.badge-closed {{ background: #f1f5f9; color: #475569; border: 1px solid {BORDER_STRONG}; }}
.badge-subcat {{
    background: {NAVY_TINT};
    color: {NAVY};
    padding: 0.18rem 0.55rem;
    border-radius: 6px;
    font-size: 0.8rem;
    font-weight: 600;
    margin-right: 0.4rem;
}}

/* 補捐助流程進度 */
.pipeline-step {{
    display: inline-block;
    padding: 0.4rem 0.8rem;
    margin: 0.2rem 0.15rem;
    border-radius: 999px;
    font-size: 0.85rem;
    font-weight: 600;
    border: 1px solid {BORDER};
}}
.step-active {{ background: {NAVY}; color: #FFFFFF; border-color: {NAVY}; }}
.step-pending {{ background: {CARD_BG}; color: {MUTED}; }}
.step-plain {{ background: {NAVY_TINT}; color: {NAVY}; border-color: #D5DFEA; }}
.step-done {{ background: #ecfdf5; color: #047857; border-color: #a7f3d0; }}

/* 連結藥丸 */
.link-box {{
    display: inline-block;
    background: {CARD_BG};
    border: 1px solid {BORDER};
    color: {NAVY};
    padding: 0.35rem 0.8rem;
    border-radius: 8px;
    font-size: 0.88rem;
    margin: 0.25rem 0.4rem 0.25rem 0;
    font-weight: 600;
}}
.link-box a {{
    color: {NAVY} !important;
}}
.link-box:hover {{
    border-color: {NAVY};
}}
.pending-box {{
    display: inline-block;
    background: {PAGE_BG};
    border: 1px dashed {BORDER_STRONG};
    color: {MUTED};
    padding: 0.35rem 0.8rem;
    border-radius: 8px;
    font-size: 0.88rem;
    margin: 0.25rem 0.4rem 0.25rem 0;
}}

/* ===================================================================
   表格
   =================================================================== */
[data-testid="stDataFrame"], [data-testid="stDataFrameResizable"] {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: {RADIUS};
    overflow: hidden;
}}
.stApp [data-testid="stMarkdownContainer"] table {{
    width: 100% !important;
    border-collapse: separate !important;
    border-spacing: 0 !important;
    margin: 1rem 0 !important;
    font-size: 0.92rem !important;
    background: {CARD_BG};
    border: 1px solid {BORDER} !important;
    border-radius: {RADIUS} !important;
    overflow: hidden !important;
}}
.stApp [data-testid="stMarkdownContainer"] th {{
    background: {NAVY} !important;
    color: #FFFFFF !important;
    font-weight: 700 !important;
    text-align: left !important;
    padding: 10px 14px !important;
    border: none !important;
}}
.stApp [data-testid="stMarkdownContainer"] td {{
    padding: 9px 14px !important;
    border: none !important;
    border-top: 1px solid {BORDER} !important;
    color: {BODY} !important;
}}
.stApp [data-testid="stMarkdownContainer"] tr:nth-child(even) td {{
    background-color: #F8FAFC !important;
}}
.stApp [data-testid="stMarkdownContainer"] tr:hover td {{
    background-color: {NAVY_TINT} !important;
}}

/* ===================================================================
   按鈕與輸入欄位
   =================================================================== */
.stApp button[data-testid^="stBaseButton"],
.stApp a[data-testid^="stBaseLinkButton"] {{
    border-radius: 10px;
    font-weight: 600;
    min-height: 2.5rem;
}}
.stApp button[data-testid="stBaseButton-primary"],
.stApp button[data-testid="stBaseButton-primaryFormSubmit"],
.stApp a[data-testid="stBaseLinkButton-primary"] {{
    background-color: {NAVY};
    border-color: {NAVY};
    color: #FFFFFF;
}}
.stApp button[data-testid="stBaseButton-primary"]:hover,
.stApp button[data-testid="stBaseButton-primaryFormSubmit"]:hover,
.stApp a[data-testid="stBaseLinkButton-primary"]:hover {{
    background-color: {NAVY_HOVER};
    border-color: {NAVY_HOVER};
    color: #FFFFFF;
}}
.stApp a[data-testid="stBaseLinkButton-primary"] p {{
    color: #FFFFFF;
}}
.stApp button[data-testid="stBaseButton-secondary"],
.stApp button[data-testid="stBaseButton-secondaryFormSubmit"],
.stApp a[data-testid="stBaseLinkButton-secondary"] {{
    background-color: {CARD_BG};
    border: 1px solid {BORDER_STRONG};
    color: {NAVY};
}}
.stApp button[data-testid="stBaseButton-secondary"]:hover,
.stApp button[data-testid="stBaseButton-secondaryFormSubmit"]:hover,
.stApp a[data-testid="stBaseLinkButton-secondary"]:hover {{
    border-color: {NAVY};
    color: {NAVY};
    background-color: {NAVY_TINT};
}}
.stApp button[data-testid^="stBaseButton"]:disabled {{
    background-color: #F1F5F9;
    border-color: {BORDER};
    color: #94A3B8;
}}
.stApp [data-baseweb="select"] > div,
.stApp [data-baseweb="input"],
.stApp [data-baseweb="textarea"] {{
    border-radius: 8px;
}}
[data-testid="stAlertContainer"] {{
    border-radius: 10px;
}}

/* ===================================================================
   頁籤導覽（水平選項 → 膠囊式頁籤，目前所在為海軍藍）
   =================================================================== */
[data-testid="stMain"] [role="radiogroup"][aria-orientation="horizontal"] {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: {RADIUS};
    padding: 0.55rem 0.7rem;
    margin-bottom: 1.1rem;
}}
[data-testid="stMain"] [role="radiogroup"][aria-orientation="horizontal"] [data-testid="stRadioOption"] {{
    margin: 0 !important;
    padding: 0.4rem 0.9rem;
    border: 1px solid {BORDER};
    border-radius: 999px;
    background: {PAGE_BG};
    cursor: pointer;
    transition: background 0.12s ease, border-color 0.12s ease;
}}
[data-testid="stMain"] [role="radiogroup"][aria-orientation="horizontal"] [data-testid="stRadioOption"]:hover {{
    border-color: {NAVY};
}}
/* 藏起圓點，只留文字膠囊 */
[data-testid="stMain"] [role="radiogroup"][aria-orientation="horizontal"] [data-testid="stRadioOption"] > div > div:first-child {{
    display: none;
}}
[data-testid="stMain"] [role="radiogroup"][aria-orientation="horizontal"] [data-testid="stRadioOption"] p {{
    font-size: 0.92rem;
    font-weight: 600;
    color: {NAVY} !important;
    margin: 0;
}}
[data-testid="stMain"] [role="radiogroup"][aria-orientation="horizontal"] [data-testid="stRadioOption"][data-selected="true"],
[data-testid="stMain"] [role="radiogroup"][aria-orientation="horizontal"] [data-testid="stRadioOption"]:has(input:checked) {{
    background: {NAVY};
    border-color: {NAVY};
}}
[data-testid="stMain"] [role="radiogroup"][aria-orientation="horizontal"] [data-testid="stRadioOption"][data-selected="true"] p,
[data-testid="stMain"] [role="radiogroup"][aria-orientation="horizontal"] [data-testid="stRadioOption"]:has(input:checked) p {{
    color: #FFFFFF !important;
}}

/* ===================================================================
   側邊欄
   =================================================================== */
[data-testid="stSidebar"] {{
    background-color: {CARD_BG};
    border-right: 1px solid {BORDER};
}}
[data-testid="stSidebar"] h1 {{
    font-size: 1.45rem;
    line-height: 1.3;
    padding-bottom: 0.1rem;
}}
[data-testid="stSidebar"] h3 {{
    font-size: 1.05rem;
    padding-top: 0.3rem;
}}
[data-testid="stSidebar"] h4 {{
    font-size: 1rem;
}}
[data-testid="stSidebar"] h5 {{
    font-size: 0.92rem;
    color: {MUTED};
}}
[data-testid="stSidebar"] hr {{
    margin: 1.1rem 0;
    border-color: {BORDER};
}}
[data-testid="stSidebar"] [data-testid="stMarkdown"] p,
[data-testid="stSidebar"] [data-testid="stMarkdown"] li {{
    font-size: 0.92rem;
    line-height: 1.65;
    color: {BODY};
}}
[data-testid="stSidebar"] [data-testid="stForm"] {{
    padding: 0.85rem 0.9rem;
}}
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] > div > div:first-child {{
    background-color: {NAVY} !important;
    border-color: {NAVY} !important;
}}
.pt-sidebar-brand {{
    display: flex;
    align-items: center;
    gap: 0.6rem;
    margin-bottom: 0.2rem;
}}
.pt-sidebar-brand .pt-brand {{
    display: inline-block;
    background: {FIRE_RED};
    color: #FFFFFF;
    font-size: 0.7rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    padding: 0.15rem 0.5rem;
    border-radius: 999px;
}}

/* ===================================================================
   統一登入卡片
   =================================================================== */
div[class*="st-key-pt-login-card"] {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: {RADIUS};
    padding: 1.3rem 1.4rem 1rem 1.4rem;
    box-shadow: 0 4px 14px rgba(15, 41, 66, 0.06);
}}
[data-testid="stSidebar"] div[class*="st-key-pt-login-card"] {{
    padding: 0.9rem 0.85rem 0.6rem 0.85rem;
    box-shadow: none;
    background: {PAGE_BG};
}}
div[class*="st-key-pt-login-card"] [data-testid="stForm"] {{
    border: none;
    padding: 0;
    background: transparent;
}}
.pt-login-title {{
    font-size: 1.15rem;
    font-weight: 700;
    color: {NAVY};
    margin: 0 0 0.25rem 0;
}}
[data-testid="stSidebar"] .pt-login-title {{
    font-size: 1rem;
}}
.pt-login-lead {{
    font-size: 0.88rem;
    color: {MUTED};
    line-height: 1.6;
    margin: 0 0 0.8rem 0;
}}
.pt-login-label {{
    display: flex;
    align-items: center;
    gap: 0.45rem;
    font-size: 0.86rem;
    font-weight: 700;
    color: {NAVY};
    margin: 0.15rem 0 0.35rem 0;
}}
.pt-login-label .pt-step {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 1.3rem;
    height: 1.3rem;
    border-radius: 999px;
    background: {NAVY};
    color: #FFFFFF;
    font-size: 0.72rem;
}}
.pt-login-divider {{
    display: flex;
    align-items: center;
    gap: 0.6rem;
    color: {MUTED};
    font-size: 0.8rem;
    margin: 0.7rem 0 0.55rem 0;
}}
.pt-login-divider::before, .pt-login-divider::after {{
    content: "";
    flex: 1;
    border-top: 1px solid {BORDER};
}}
.pt-login-status {{
    background: {NAVY_TINT};
    border: 1px solid #D5DFEA;
    border-left: 4px solid {NAVY};
    border-radius: 10px;
    padding: 0.7rem 0.9rem;
    margin-bottom: 0.6rem;
    color: {TEXT};
    font-size: 0.92rem;
    line-height: 1.55;
}}
.pt-login-status strong {{
    color: {NAVY};
}}
.pt-login-status .pt-login-scope {{
    display: block;
    color: {MUTED};
    font-size: 0.84rem;
}}

/* ===================================================================
   系統入口卡片牆
   =================================================================== */
.pt-section-title {{
    display: flex;
    align-items: baseline;
    gap: 0.6rem;
    margin: 1.2rem 0 0.25rem 0;
}}
.pt-section-title span {{
    font-size: 1.08rem;
    font-weight: 700;
    color: {NAVY};
}}
[data-testid="stSidebar"] .pt-section-title span {{
    font-size: 0.98rem;
}}
.pt-section-title::before {{
    content: "";
    width: 4px;
    height: 1.05rem;
    border-radius: 2px;
    background: {FIRE_RED};
    align-self: center;
}}
div[class*="st-key-pt-sys-"] {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: {RADIUS};
    padding: 0.95rem 1rem 0.85rem 1rem;
    height: 100%;
    min-height: 168px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 0.6rem;
    box-shadow: 0 1px 2px rgba(15, 41, 66, 0.04);
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
}}
div[class*="st-key-pt-sys-"]:hover {{
    border-color: {NAVY};
    box-shadow: 0 4px 14px rgba(15, 41, 66, 0.08);
}}
[data-testid="stSidebar"] div[class*="st-key-pt-sys-"] {{
    min-height: 0;
    padding: 0.75rem 0.8rem 0.7rem 0.8rem;
    margin-bottom: 0.1rem;
}}
/* 同一列卡片等高 */
[data-testid="stHorizontalBlock"]:has(div[class*="st-key-pt-sys-"]) {{
    align-items: stretch;
}}
[data-testid="stHorizontalBlock"]:has(div[class*="st-key-pt-sys-"]) > [data-testid="stColumn"] > [data-testid="stVerticalBlock"],
[data-testid="stHorizontalBlock"]:has(div[class*="st-key-pt-sys-"]) > [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"] {{
    height: 100%;
}}
/* Streamlit 的 markdown 底部預設 -1rem，卡片內要歸零，文字才不會壓到按鈕 */
div[class*="st-key-pt-sys-"] [data-testid="stMarkdownContainer"],
div[class*="st-key-pt-login-card"] [data-testid="stMarkdownContainer"] {{
    margin-bottom: 0;
}}
.pt-sys-head {{
    display: flex;
    align-items: center;
    gap: 0.55rem;
}}
.pt-sys-icon {{
    flex: 0 0 auto;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.1rem;
    height: 2.1rem;
    border-radius: 10px;
    background: {NAVY_TINT};
    font-size: 1.1rem;
}}
.pt-sys-name {{
    font-size: 1.02rem;
    font-weight: 700;
    color: {NAVY};
    line-height: 1.35;
}}
.pt-sys-desc {{
    font-size: 0.86rem;
    color: {MUTED};
    line-height: 1.6;
    margin: 0.45rem 0 0 0;
}}
.pt-sys-tag {{
    display: inline-block;
    font-size: 0.7rem;
    font-weight: 700;
    color: {NAVY};
    background: {NAVY_TINT};
    border-radius: 999px;
    padding: 0.05rem 0.5rem;
    margin-left: 0.15rem;
    vertical-align: middle;
}}
div[class*="st-key-pt-sys-"] > div:last-child {{
    margin-top: auto;
}}
.pt-sys-note {{
    font-size: 0.8rem;
    color: {MUTED};
    line-height: 1.5;
}}

/* 三大新系統操作手冊連結（側欄） */
.pt-newsys-link {{
    display: block;
    text-decoration: none !important;
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-left: 4px solid var(--pt-accent, {NAVY});
    border-radius: 10px;
    padding: 0.55rem 0.75rem;
    margin-bottom: 0.45rem;
    color: {NAVY} !important;
    font-weight: 700;
    font-size: 0.9rem;
    line-height: 1.4;
    transition: border-color 0.15s ease, background 0.15s ease;
}}
.pt-newsys-link:hover {{
    border-color: {NAVY};
    border-left-color: var(--pt-accent, {NAVY});
    background: {NAVY_TINT};
}}
.pt-newsys-link .pt-newsys-tag {{
    display: inline-block;
    background: {NAVY};
    color: #FFFFFF;
    border-radius: 999px;
    padding: 0 0.45rem;
    font-size: 0.68rem;
    margin-right: 0.4rem;
    vertical-align: 1px;
}}

/* 業務分頁裡的新系統入口卡片 */
.pt-newsys-card {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-left: 5px solid var(--pt-accent, {NAVY});
    border-radius: {RADIUS};
    padding: 0.95rem 1.2rem;
    margin: 0.4rem 0 0.7rem 0;
    box-shadow: 0 1px 2px rgba(15, 41, 66, 0.04);
    transition: border-color 0.15s ease;
}}
.pt-newsys-card:hover {{
    border-color: {NAVY};
    border-left-color: var(--pt-accent, {NAVY});
}}
.pt-newsys-card .pt-newsys-tag {{
    background: {FIRE_RED};
    color: #FFFFFF;
    border-radius: 999px;
    padding: 0.1rem 0.55rem;
    font-size: 0.74rem;
    font-weight: 700;
    margin-right: 0.5rem;
    vertical-align: 2px;
}}
.pt-newsys-card .pt-newsys-name {{
    font-size: 1.1rem;
    font-weight: 700;
    color: {NAVY};
}}
.pt-newsys-card .pt-newsys-summary {{
    color: {MUTED};
    font-size: 0.92rem;
    margin: 0.35rem 0 0.7rem 0;
}}
.pt-newsys-card a.pt-btn {{
    display: inline-block;
    padding: 0.4rem 0.95rem;
    border-radius: 10px;
    font-weight: 600;
    text-decoration: none !important;
    margin: 0 0.5rem 0.3rem 0;
    border: 1px solid {NAVY};
}}
.pt-newsys-card a.pt-btn-primary {{
    background: {NAVY};
    color: #FFFFFF !important;
}}
.pt-newsys-card a.pt-btn-primary:hover {{
    background: {NAVY_HOVER};
}}
.pt-newsys-card a.pt-btn-secondary {{
    background: {CARD_BG};
    color: {NAVY} !important;
    border-color: {BORDER_STRONG};
}}
.pt-newsys-card a.pt-btn-secondary:hover {{
    border-color: {NAVY};
    background: {NAVY_TINT};
}}
.pt-step-num {{
    background: {NAVY};
    color: #FFFFFF;
    border-radius: 50%;
    display: inline-block;
    width: 1.5rem;
    height: 1.5rem;
    text-align: center;
    line-height: 1.5rem;
    font-size: 0.8rem;
    font-weight: 700;
    margin-right: 0.5rem;
}}

/* ===================================================================
   手機版
   =================================================================== */
@media (max-width: 768px) {{
    [data-testid="stMainBlockContainer"] {{
        padding: 4rem 0.75rem 2.5rem 0.75rem;
    }}
    .main-header {{
        padding: 0.9rem 1rem;
        border-left-width: 5px;
    }}
    .main-header h1 {{
        font-size: 1.15rem;
    }}
    .main-header p {{
        font-size: 0.8rem;
    }}
    .main-header .pt-header-side {{
        text-align: left;
    }}
    .pt-section-intro, .pt-hero {{
        padding: 0.9rem 1rem;
    }}
    .pt-section-intro h3 {{
        font-size: 1.08rem;
    }}
    .pt-hero h2 {{
        font-size: 1.2rem;
    }}
    .pt-notice-head .pt-notice-sub {{
        display: block;
        margin: 0.2rem 0 0 0;
    }}
    /* 欄位一律單欄堆疊，不會左右滑動 */
    [data-testid="stHorizontalBlock"] {{
        flex-wrap: wrap;
        gap: 0.6rem;
    }}
    [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
        flex: 1 1 100% !important;
        width: 100% !important;
        min-width: 100% !important;
    }}
    /* KPI 卡片一列兩張，減少捲動 */
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) > [data-testid="stColumn"] {{
        flex: 1 1 calc(50% - 0.6rem) !important;
        width: calc(50% - 0.6rem) !important;
        min-width: calc(50% - 0.6rem) !important;
    }}
    [data-testid="stMetric"] {{
        min-height: 92px;
        padding: 0.7rem 0.8rem;
    }}
    [data-testid="stMetricValue"] {{
        font-size: 1.5rem;
    }}
    [data-testid="stForm"] {{
        padding: 0.8rem 0.8rem 0.3rem 0.8rem;
    }}
    div[class*="st-key-pt-login-card"] {{
        padding: 1rem 0.9rem 0.7rem 0.9rem;
    }}
    div[class*="st-key-pt-sys-"] {{
        min-height: 0;
    }}
    /* 按鈕放大好點擊 */
    .stApp button[data-testid^="stBaseButton"],
    .stApp a[data-testid^="stBaseLinkButton"] {{
        min-height: 2.9rem;
        width: 100%;
    }}
    .pt-newsys-card a.pt-btn {{
        display: block;
        text-align: center;
        padding: 0.65rem 0.9rem;
        margin: 0 0 0.45rem 0;
    }}
    [data-testid="stMain"] [role="radiogroup"][aria-orientation="horizontal"] [data-testid="stRadioOption"] {{
        padding: 0.5rem 0.85rem;
    }}
    /* 寬表格在卡片內捲動，不撐破整頁 */
    .stApp [data-testid="stMarkdownContainer"] table {{
        display: block;
        overflow-x: auto !important;
    }}
}}
</style>
"""


def apply_portal_theme() -> None:
    """載入主題 CSS。每次頁面執行呼叫一次即可。"""
    st.markdown(THEME_CSS, unsafe_allow_html=True)


def header_html(title: str, subtitle: str = "", side_html: str = "") -> str:
    """系統標頭橫幅的 HTML。沿用 main-header class；side_html 由呼叫端組好（已跳脫）。"""
    side = f'<div class="pt-header-side">{side_html}</div>' if side_html else ""
    sub = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    return (
        '<div class="main-header">'
        '<div class="pt-header-top">'
        f'<div><h1><span class="pt-brand">{BRAND_LABEL}</span>{escape(title)}</h1>{sub}</div>'
        f"{side}"
        "</div>"
        "</div>"
    )


def section_title(text: str) -> str:
    """卡片牆的分類標題。"""
    return f'<div class="pt-section-title"><span>{escape(text)}</span></div>'


def system_card_head(icon: str, name: str, desc: str = "", tag: str = "") -> str:
    """系統入口卡片的上半部（圖示、名稱、說明）。按鈕由呼叫端用 Streamlit 元件放在下方。"""
    tag_html = f'<span class="pt-sys-tag">{escape(tag)}</span>' if tag else ""
    desc_html = f'<p class="pt-sys-desc">{escape(desc)}</p>' if desc else ""
    return (
        f'<div><div class="pt-sys-head"><span class="pt-sys-icon">{escape(icon)}</span>'
        f'<span class="pt-sys-name">{escape(name)}{tag_html}</span></div>{desc_html}</div>'
    )


def card_container(key: str):
    """白底圓角卡片容器。key 只用來套樣式，必須在頁面內唯一。"""
    return st.container(key=key)
