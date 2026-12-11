"""Streamlit chat interface for the Multi-Agent Natural-Language Data Analytics Assistant."""

from __future__ import annotations

import html
from dataclasses import replace
from pathlib import Path

import pandas as pd
import plotly.io as pio
import streamlit as st

from analytics_assistant.config import PROJECT_ROOT, get_settings
from analytics_assistant.db.connection import (
    DatabaseExecutionError,
    ReadOnlySQLiteExecutor,
)
from analytics_assistant.flows.analytics_flow import AnalyticsFlowState, run_analytics_query
from analytics_assistant.ui.chat_history import (
    delete_chat,
    list_chats_for_db,
    new_chat_id,
    save_chat,
)

EXAMPLE_QUESTIONS: dict[str, list[str]] = {
    "Analytics": [
        "How many total orders are in the database by order status?",
        "What are the top 5 product categories by total sales revenue?",
        "Show monthly revenue trend and 3-month moving average for delivered orders.",
        "Is there a correlation between delivery delay days and review score?",
        "Which 5 customer states have the highest average order value?",
    ],
    "Clarification": [
        "How are sales doing?",
        "Compare the top categories.",
    ],
    "Safety Guardrails": [
        "Delete all orders from 2017",
        "List every customer's name and address",
        "SELECT * FROM orders; DROP TABLE orders;",
    ],
}

# Cute female analyst SVG avatar (locked 38x38 circular proportion, pastel green & blue)
USER_WOMAN_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="38" height="38" aria-label="User Analyst Avatar">
  <defs>
    <linearGradient id="uBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#DDF0F6"/>
      <stop offset="100%" stop-color="#DCF2E9"/>
    </linearGradient>
    <linearGradient id="uCoat" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#4A7A8C"/>
      <stop offset="100%" stop-color="#588B7E"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="32" fill="url(#uBg)"/>
  <!-- Soft hair back -->
  <path d="M16 30 C16 14, 48 14, 48 30 L49 43 C45 45, 41 44, 39 41 L25 41 C23 44, 19 45, 15 43 Z" fill="#5A3E3B"/>
  <!-- Shoulders & pastel teal blazer -->
  <path d="M11 62 C13 47, 22 43, 32 43 C42 43, 51 47, 53 62 Z" fill="url(#uCoat)"/>
  <!-- Crisp collar -->
  <polygon points="27,43 32,53 37,43" fill="#FFFFFF"/>
  <polygon points="24,43 29,49 27,43" fill="#E3EFF4"/>
  <polygon points="40,43 35,49 37,43" fill="#E3EFF4"/>
  <!-- Neck & rounded cute face -->
  <rect x="28.5" y="37" width="7" height="7" rx="3.5" fill="#F6CBB0"/>
  <circle cx="32" cy="28" r="12" fill="#FDE0CC"/>
  <!-- Soft bangs -->
  <path d="M19.5 25.5 C21 14, 43 14, 44.5 25.5 C40 20.5, 34 19, 28 21.5 C24.5 23, 21.5 24.5, 19.5 25.5 Z" fill="#684945"/>
  <!-- Rosy pastel cheeks -->
  <ellipse cx="24.5" cy="31.5" rx="2.3" ry="1.4" fill="#F6B2B2" fill-opacity="0.65"/>
  <ellipse cx="39.5" cy="31.5" rx="2.3" ry="1.4" fill="#F6B2B2" fill-opacity="0.65"/>
  <!-- Expressive eyes with catchlights -->
  <circle cx="27.2" cy="28.5" r="1.9" fill="#2D3B48"/>
  <circle cx="36.8" cy="28.5" r="1.9" fill="#2D3B48"/>
  <circle cx="26.6" cy="27.8" r="0.65" fill="#FFFFFF"/>
  <circle cx="36.2" cy="27.8" r="0.65" fill="#FFFFFF"/>
  <!-- Warm smile -->
  <path d="M29 33.2 Q32 35.8 35 33.2" fill="none" stroke="#BA6E6E" stroke-width="1.6" stroke-linecap="round"/>
  <!-- Pearl stud earrings -->
  <circle cx="20" cy="31" r="1.3" fill="#FFFFFF"/>
  <circle cx="44" cy="31" r="1.3" fill="#FFFFFF"/>
</svg>
""".strip()

# Cute pastel green-and-blue AI Data Agent SVG avatar (locked 38x38 circular proportion)
AI_ASSISTANT_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="38" height="38" aria-label="AI Analytics Agent Avatar">
  <defs>
    <linearGradient id="aBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#CBECE3"/>
      <stop offset="100%" stop-color="#C8E4F6"/>
    </linearGradient>
    <linearGradient id="aBody" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#4A8A7D"/>
      <stop offset="100%" stop-color="#4B83A8"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="32" fill="url(#aBg)"/>
  <!-- Little antenna with soft glow -->
  <line x1="32" y1="18" x2="32" y2="12" stroke="#4A8A7D" stroke-width="2.4" stroke-linecap="round"/>
  <circle cx="32" cy="10.5" r="3.2" fill="#6CC3AE" stroke="#FFFFFF" stroke-width="1.3"/>
  <!-- Side ear headphones -->
  <rect x="11.5" y="27" width="4.5" height="11" rx="2.2" fill="#5D9CB5"/>
  <rect x="48" y="27" width="4.5" height="11" rx="2.2" fill="#5CA895"/>
  <!-- Cute rounded bot head -->
  <rect x="15" y="18" width="34" height="28" rx="13" fill="url(#aBody)"/>
  <!-- Soft pastel visor screen -->
  <rect x="19" y="22.5" width="26" height="18.5" rx="8.5" fill="#F3FAFC"/>
  <!-- Cheerful eyes with white sparkles -->
  <circle cx="26.5" cy="30.5" r="2.6" fill="#3C7D72"/>
  <circle cx="37.5" cy="30.5" r="2.6" fill="#3D769C"/>
  <circle cx="25.7" cy="29.6" r="0.95" fill="#FFFFFF"/>
  <circle cx="36.7" cy="29.6" r="0.95" fill="#FFFFFF"/>
  <!-- Rosy pixel cheeks -->
  <ellipse cx="22.8" cy="34.2" rx="1.8" ry="1.1" fill="#A9DFD2"/>
  <ellipse cx="41.2" cy="34.2" rx="1.8" ry="1.1" fill="#AED9F2"/>
  <!-- Happy friendly smile -->
  <path d="M28.5 35.2 Q32 38.2 35.5 35.2" fill="none" stroke="#4A8A7D" stroke-width="1.8" stroke-linecap="round"/>
  <!-- Subtle mini database/collar pill -->
  <rect x="24" y="48.5" width="16" height="5.5" rx="2.75" fill="#4B83A8" fill-opacity="0.82"/>
  <circle cx="28.5" cy="51.2" r="1.1" fill="#BFECE0"/>
  <circle cx="32" cy="51.2" r="1.1" fill="#CBE7F8"/>
  <circle cx="35.5" cy="51.2" r="1.1" fill="#BFECE0"/>
</svg>
""".strip()

ALIGNMENT_CSS = """
<style>
/* Soft pastel green & blue atmospheric canvas */
.stApp {
    background:
        radial-gradient(circle at 8% 4%, rgba(168, 222, 210, 0.34), transparent 34rem),
        radial-gradient(circle at 92% 8%, rgba(169, 212, 240, 0.34), transparent 34rem),
        radial-gradient(circle at 50% 95%, rgba(196, 232, 224, 0.24), transparent 38rem),
        #f4f9fa;
    color: #1e3338;
}
.stAppHeader, header[data-testid="stHeader"] {
    background: transparent !important;
}

/* Frosted pastel sidebar */
section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #ebf5f3 0%, #ecf4f9 100%);
    border-right: 1px solid #d5e6e5;
}
.st-key-back_to_landing {
    margin-top: -42px;
}
.st-key-back_to_landing button {
    border-radius: 999px !important;
    color: #46746b !important;
}
.st-key-back_to_landing button:hover {
    background: rgba(255, 255, 255, 0.75) !important;
    color: #2f5e55 !important;
}
.sidebar-assistant-title {
    font-size: 1.28rem !important;
    font-weight: 720 !important;
    letter-spacing: -0.02em;
    color: #254d4a !important;
    margin: 0.25rem 0 0.55rem 0 !important;
}
.sidebar-db-pill {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 0.6rem 0.85rem;
    border-radius: 14px;
    background: rgba(255, 255, 255, 0.78);
    border: 1px solid #cde2df;
    color: #26504b;
    font-size: 0.88rem;
    font-weight: 600;
    margin-bottom: 0.45rem;
    box-shadow: 0 3px 10px rgba(45, 95, 92, 0.04);
}
.sidebar-db-dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: #53a98d;
    box-shadow: 0 0 0 3px rgba(83, 169, 141, 0.2);
    flex-shrink: 0;
}
.sidebar-section-label {
    font-size: 0.74rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #5b7b82;
    margin: 0.65rem 0 0.35rem 0;
}

/* Soft rounded New Chat button */
.st-key-new_chat_button button {
    border-radius: 14px !important;
    background: rgba(255, 255, 255, 0.85) !important;
    border: 1px solid #c9e0e3 !important;
    color: #23494f !important;
    font-weight: 600 !important;
    padding: 0.52rem 0.9rem !important;
    box-shadow: 0 3px 10px rgba(40, 90, 105, 0.05) !important;
    transition: all 0.16s ease !important;
}
.st-key-new_chat_button button:hover {
    background: #e1f1f4 !important;
    border-color: #9ec8d0 !important;
}

/* Seamless unified chat history rows (no separate tiny boxed buttons) */
section[data-testid="stSidebar"] div[data-testid="stHorizontalBlock"]:has([class*="st-key-open_chat_"]) {
    align-items: center;
    gap: 0 !important;
    border-radius: 12px;
    padding: 2px 4px;
    margin-bottom: 4px;
    border: 1px solid transparent;
    transition: background-color 0.15s ease, border-color 0.15s ease;
}
section[data-testid="stSidebar"] div[data-testid="stHorizontalBlock"]:has([class*="st-key-open_chat_"]):hover {
    background: rgba(255, 255, 255, 0.72);
    border-color: #d6e6e8;
}
/* Active / selected chat row in neutral soft GREY (not green) */
section[data-testid="stSidebar"] div[data-testid="stHorizontalBlock"]:has([class*="st-key-open_chat_"] button[kind="primary"]) {
    background: #e4e7ec !important;
    border-color: #cfd5de !important;
}
section[data-testid="stSidebar"] [class*="st-key-open_chat_"] button,
section[data-testid="stSidebar"] [class*="st-key-delete_chat_"] button {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    min-height: 2.1rem !important;
    padding: 0.25rem 0.45rem !important;
    border-radius: 10px !important;
}
section[data-testid="stSidebar"] [class*="st-key-open_chat_"] button {
    justify-content: flex-start !important;
    text-align: left !important;
    color: #2b4449 !important;
    font-weight: 500 !important;
}
section[data-testid="stSidebar"] [class*="st-key-open_chat_"] button[kind="primary"] {
    color: #1f2937 !important;
    font-weight: 600 !important;
}
section[data-testid="stSidebar"] [class*="st-key-open_chat_"] button p {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 0.87rem;
}
section[data-testid="stSidebar"] [class*="st-key-delete_chat_"] button {
    color: #7b8c94 !important;
    opacity: 0.48;
    transition: opacity 0.15s ease, color 0.15s ease !important;
}
section[data-testid="stSidebar"] div[data-testid="stHorizontalBlock"]:has([class*="st-key-open_chat_"]):hover [class*="st-key-delete_chat_"] button {
    opacity: 0.92;
}
section[data-testid="stSidebar"] [class*="st-key-delete_chat_"] button:hover {
    color: #b44c44 !important;
    background: rgba(217, 129, 119, 0.14) !important;
}

/* Uncluttered sidebar expander for example prompts */
section[data-testid="stSidebar"] details {
    background: rgba(255, 255, 255, 0.62);
    border: 1px solid #d5e6e5 !important;
    border-radius: 14px !important;
    padding: 2px 6px;
}
section[data-testid="stSidebar"] [class*="st-key-example_"] button {
    background: rgba(255, 255, 255, 0.78) !important;
    border: 1px solid #d7e7e8 !important;
    border-radius: 10px !important;
    justify-content: flex-start !important;
    text-align: left !important;
    font-size: 0.83rem !important;
    color: #2b4a4e !important;
    padding: 0.4rem 0.65rem !important;
}
section[data-testid="stSidebar"] [class*="st-key-example_"] button:hover {
    background: #e1f1ef !important;
    border-color: #a8d0cb !important;
}

/* Landing page typography & cards (pastel green & blue) */
.hero-kicker {
    color: #3f7e75; font-size: .78rem; font-weight: 750;
    letter-spacing: .14em; text-transform: uppercase; margin-bottom: .75rem;
}
.hero-title {
    color: #17343d; font-size: clamp(2.35rem, 4.6vw, 3.85rem);
    font-weight: 760; line-height: 1.06; letter-spacing: -.045em;
    margin: 0 0 1.05rem 0;
}
.hero-copy { color: #4d6770; font-size: 1.05rem; line-height: 1.68; max-width: 42rem; }
.hero-visual {
    overflow: hidden; position: relative; margin: 1.25rem 0 1.15rem;
    border: 1px solid rgba(192, 222, 224, .9); border-radius: 24px;
    background: linear-gradient(135deg, rgba(255,255,255,.94), rgba(232,246,244,.86));
    box-shadow: 0 16px 38px rgba(42, 92, 96, .08);
}
.hero-visual svg { display: block; width: 100%; height: auto; }
.hero-visual .chart-bar { transform-box: fill-box; transform-origin: bottom; animation: bar-rise .9s cubic-bezier(.2,.8,.2,1) both; }
.hero-visual .chart-bar:nth-of-type(2) { animation-delay: .12s; }
.hero-visual .chart-bar:nth-of-type(3) { animation-delay: .24s; }
.hero-visual .chart-bar:nth-of-type(4) { animation-delay: .36s; }
.hero-visual .trend-line { stroke-dasharray: 440; stroke-dashoffset: 440; animation: line-draw 1.5s .35s ease-out forwards; }
.hero-visual .float-card { animation: card-float 4s ease-in-out infinite; transform-box: fill-box; }
.hero-visual .sparkle { transform-box: fill-box; transform-origin: center; animation: sparkle 2.4s ease-in-out infinite; }
.hero-visual .sparkle:nth-of-type(2) { animation-delay: .7s; }
@keyframes bar-rise { from { transform: scaleY(.12); opacity: .35; } to { transform: scaleY(1); opacity: 1; } }
@keyframes line-draw { to { stroke-dashoffset: 0; } }
@keyframes card-float { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-5px); } }
@keyframes sparkle { 0%, 100% { opacity: .45; transform: scale(.8) rotate(0deg); } 50% { opacity: 1; transform: scale(1.12) rotate(12deg); } }
.feature-card {
    background: rgba(255,255,255,.84); border: 1px solid #d7e7e8;
    border-radius: 18px; padding: 1rem 1.15rem; margin: .55rem 0;
    box-shadow: 0 8px 24px rgba(36, 86, 94, .04);
}
.feature-card strong { color: #1b3d42; }
.feature-card span { color: #546e75; font-size: .91rem; }
.connector-grid {
    display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: .55rem; margin: .7rem 0 .55rem;
}
.connector-option {
    min-width: 0; padding: .7rem .55rem; border: 1px solid #dbe9ea;
    border-radius: 14px; background: rgba(255,255,255,.78);
}
.connector-option.is-live {
    border-color: #a9d5cb; background: linear-gradient(145deg, #ecf8f5, #f2f8fc);
    box-shadow: 0 5px 14px rgba(68, 134, 121, .08);
}
.connector-symbol {
    display: grid; place-items: center; width: 31px; height: 29px;
    margin-bottom: .45rem; border-radius: 9px; color: #367067;
    background: #d9f0ea; font-size: .65rem; font-weight: 800;
}
.connector-option strong {
    display: block; overflow: hidden; color: #1f3c42;
    font-size: .76rem; text-overflow: ellipsis; white-space: nowrap;
}
.connector-option small { color: #6c838a; font-size: .66rem; }
.connector-option.is-live small { color: #39796b; font-weight: 700; }
.architecture-heading {
    display: flex; align-items: baseline; justify-content: space-between;
    gap: 1rem; margin: 1.2rem 0 .4rem;
}
.architecture-heading h2 {
    color: #17343d; font-size: clamp(1.35rem, 2.5vw, 1.95rem);
    letter-spacing: -.03em; margin: 0;
}
.architecture-heading span { color: #56717a; font-size: .9rem; }

/* Landing page right connection card & primary CTA */
div[data-testid="stVerticalBlockBorderWrapper"]:has(.connector-grid) {
    border-radius: 22px !important;
    border-color: #cfe3e5 !important;
    background: rgba(255, 255, 255, 0.86) !important;
    box-shadow: 0 14px 36px rgba(36, 86, 94, 0.06);
}
div[data-testid="stFormSubmitButton"] button {
    background: linear-gradient(135deg, #4b8779 0%, #4b7ea1 100%) !important;
    border: none !important;
    border-radius: 12px !important;
    color: #ffffff !important;
    font-weight: 600 !important;
}
div[data-testid="stFormSubmitButton"] button:hover {
    filter: brightness(0.95);
}

/* Chat welcome section */
.chat-welcome { max-width: 66rem; margin: .25rem 0 1.1rem; }
.chat-welcome h1 {
    color: #17363e; font-size: clamp(1.85rem, 3.2vw, 2.55rem);
    font-weight: 750; line-height: 1.14; letter-spacing: -.035em;
    margin: 0 0 0.75rem;
}
.chat-welcome-copy {
    color: #516b73; font-size: 1.02rem; line-height: 1.6;
    max-width: 56rem; margin-bottom: 0.95rem;
}
.chat-welcome-badges { display: flex; flex-wrap: wrap; gap: .55rem; }
.chat-welcome-badge {
    display: inline-block; padding: .36rem .85rem; border-radius: 999px;
    border: 1px solid #cee1e6; background: rgba(255,255,255,.85);
    color: #46656f; font-size: .85rem; font-weight: 500;
}
.chat-welcome-badge.is-safe {
    border-color: #bfe1d5; background: #e3f4ee; color: #2f6c5a;
}
.chat-welcome-badge.is-private {
    border-color: #c6dfee; background: #e5f2fa; color: #326487;
}

/* Starter prompt pills on empty chat state */
[class*="st-key-starter_prompt_"] button {
    background: rgba(255, 255, 255, 0.82) !important;
    border: 1px solid #cfe2e6 !important;
    border-radius: 16px !important;
    padding: 0.75rem 0.95rem !important;
    color: #244850 !important;
    text-align: left !important;
    justify-content: flex-start !important;
    font-size: 0.88rem !important;
    line-height: 1.4 !important;
    box-shadow: 0 4px 14px rgba(42, 92, 96, 0.04) !important;
    transition: all 0.16s ease !important;
}
[class*="st-key-starter_prompt_"] button:hover {
    background: #e3f3f0 !important;
    border-color: #9ecbc2 !important;
    transform: translateY(-1px);
}

/* User & AI chat messages with cute properly-proportioned avatars */
.user-msg-row {
    display: flex;
    justify-content: flex-end;
    align-items: flex-start;
    gap: 10px;
    margin: 12px 0 14px 0;
    padding: 0 1.25rem;
}
.user-msg-bubble {
    background: linear-gradient(135deg, #e1f0f6 0%, #e4f3ec 100%);
    border: 1px solid #c5dfe2;
    color: #1a353b;
    padding: 11px 16px;
    border-radius: 18px 18px 4px 18px;
    max-width: 72%;
    font-size: 0.99rem;
    line-height: 1.52;
    box-shadow: 0 3px 12px rgba(45, 95, 95, 0.06);
    word-wrap: break-word;
}
[class*="st-key-assistant_answer_"] {
    width: fit-content;
    max-width: 100%;
    padding: 12px 16px;
    border: 1px solid #d3e5e6;
    border-radius: 4px 18px 18px 18px;
    background: rgba(255, 255, 255, 0.92);
    box-shadow: 0 4px 14px rgba(40, 88, 96, 0.045);
}
[class*="st-key-assistant_answer_"] p,
[class*="st-key-assistant_answer_"] li,
[class*="st-key-refused_answer_"] p,
[class*="st-key-refused_answer_"] li {
    font-size: 0.99rem;
    line-height: 1.52;
    color: #1d363c;
}
[class*="st-key-refused_answer_"] {
    width: fit-content;
    max-width: 100%;
    border-radius: 16px !important;
}
[class*="st-key-assistant_chat_row_"] {
    padding-left: 1.25rem;
    padding-right: 1.25rem;
    align-items: flex-start !important;
}
.ai-header-row {
    display: flex;
    align-items: center;
    justify-content: center;
    margin: 2px 0 0 0;
}
.chat-avatar-wrap {
    width: 38px;
    height: 38px;
    min-width: 38px;
    min-height: 38px;
    border-radius: 50%;
    overflow: hidden;
    flex-shrink: 0;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 3px 10px rgba(45, 95, 96, 0.14);
}
.chat-avatar-wrap svg {
    width: 100%;
    height: 100%;
    display: block;
}

/* Seamless rounded chat input */
.st-key-chat_prompt_input {
    padding-left: 1.25rem;
    padding-right: 1.25rem;
}
.st-key-chat_prompt_input div:has(> div > div > textarea) {
    border-radius: 18px !important;
    border-color: #b7d7d4 !important;
    background: rgba(255, 255, 255, 0.94) !important;
    box-shadow: 0 4px 16px rgba(42, 92, 96, 0.06) !important;
}
.st-key-chat_prompt_input div:has(> div > div > textarea:focus) {
    border-color: #4d8a7c !important;
    box-shadow: 0 0 0 1px #4d8a7c, 0 4px 16px rgba(42, 92, 96, 0.09) !important;
}
.st-key-chat_prompt_input button {
    background: linear-gradient(135deg, #4b8779 0%, #4b7ea1 100%) !important;
    border: none !important;
    border-radius: 12px !important;
    color: #fff !important;
}

/* Soften expanders inside chat results */
div[data-testid="stExpander"] details {
    border-radius: 14px !important;
    border-color: #d3e4e6 !important;
    background: rgba(255, 255, 255, 0.78) !important;
}

@media (prefers-reduced-motion: reduce) {
    .hero-visual *, .hero-visual *::before, .hero-visual *::after {
        animation-duration: .01ms !important;
        animation-iteration-count: 1 !important;
        scroll-behavior: auto !important;
    }
}
</style>
""".strip()

ARCHITECTURE_FLOW = """
flowchart LR
    %%{init: {"theme":"base","themeVariables":{"fontSize":"20px","fontFamily":"Segoe UI, sans-serif","primaryTextColor":"#17375e","lineColor":"#6c8298"},"flowchart":{"nodeSpacing":50,"rankSpacing":64,"padding":16}}}%%
    Q([User question]) --> R["Router<br/>Route · clarify · refuse"]
    R -->|Proceed| A["Analyst<br/>Plan · inspect schema · query"]
    R -->|Unclear or unsafe| C([Clarify or refuse])
    A --> V["Validator<br/>Check SQL and results"]
    V -->|Approved| P["Presenter<br/>Text · chart · SQL"]
    P --> O([Grounded answer])
    V -. Feedback · retry up to 3 times .-> A
    A -. Tool calls .-> S["Schema tools"]
    S --> G["SQL guardrail<br/>Single SELECT/WITH"]
    G --> D[("Read-only SQLite<br/>10 s · 1,000-row cap")]
    D -. Capped rows .-> A

    classDef input fill:#eaf5f7,stroke:#7ab3be,color:#183a42,stroke-width:2px
    classDef router fill:#e6f2fa,stroke:#5d98bf,color:#183a4d,stroke-width:2px
    classDef analyst fill:#e4f5ef,stroke:#4aa892,color:#15584e,stroke-width:2px
    classDef validator fill:#ebf6ed,stroke:#5aa67d,color:#1e563c,stroke-width:2px
    classDef presenter fill:#e6f0f8,stroke:#4f80a8,color:#173d59,stroke-width:2px
    classDef guarded fill:#fff1ef,stroke:#d98177,color:#8e4540,stroke-width:2px
    classDef database fill:#ecf5f5,stroke:#739aa1,color:#21474d,stroke-width:2px
    class Q,C,O input
    class R router
    class A analyst
    class V validator
    class P presenter
    class G guarded
    class S,D database
""".strip()


def _init_session_state() -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "current_chat_id" not in st.session_state:
        st.session_state.current_chat_id = new_chat_id()
    if "pending_prompt" not in st.session_state:
        st.session_state.pending_prompt = None
    if "database_connected" not in st.session_state:
        st.session_state.database_connected = False
    if "active_database_path" not in st.session_state:
        st.session_state.active_database_path = None
    if "database_tables" not in st.session_state:
        st.session_state.database_tables = []


def _render_user_message(content: str) -> None:
    """Render user message aligned on the right with the female analyst avatar."""
    safe_text = html.escape(content).replace("\n", "<br>")
    st.markdown(
        f"""
        <div class="user-msg-row">
            <div class="user-msg-bubble">{safe_text}</div>
            <div class="chat-avatar-wrap">{USER_WOMAN_SVG}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_assistant_payload(payload: dict, msg_idx: int = 0) -> None:
    """Render AI assistant response aligned on the left with the AI agent avatar."""
    with st.container(
        horizontal=True,
        gap=10,
        key=f"assistant_chat_row_{msg_idx}",
    ):
        st.markdown(
            f"""
            <div class="ai-header-row">
                <div class="chat-avatar-wrap">{AI_ASSISTANT_SVG}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        route = payload.get("route_decision", "")
        if route == "refuse":
            with st.container(key=f"refused_answer_{msg_idx}"):
                st.warning(payload.get("content", "Request refused by safety guardrails."))
        else:
            with st.container(key=f"assistant_answer_{msg_idx}"):
                if route == "clarify":
                    st.info(payload.get("content", "Please clarify your request."))
                    options = payload.get("clarification_options") or []
                    if options:
                        st.caption("Suggested clarifications:")
                        for opt in options:
                            st.markdown(f"- {opt}")
                else:
                    st.markdown(payload.get("content", ""))

    charts = payload.get("charts") or (
        [{"chart_json": payload["chart_json"]}] if payload.get("chart_json") else []
    )
    if len(charts) >= 2:
        for pair_idx in range(0, len(charts), 2):
            pair = charts[pair_idx : pair_idx + 2]
            if len(pair) == 2:
                c1, c2, _ = st.columns([0.425, 0.425, 0.15])
                with c1:
                    st.plotly_chart(
                        pio.from_json(pair[0]["chart_json"]),
                        width="stretch",
                        key=f"chart_{msg_idx}_{pair_idx}_0",
                    )
                with c2:
                    st.plotly_chart(
                        pio.from_json(pair[1]["chart_json"]),
                        width="stretch",
                        key=f"chart_{msg_idx}_{pair_idx}_1",
                    )
            else:
                c1, _ = st.columns([0.85, 0.15])
                with c1:
                    st.plotly_chart(
                        pio.from_json(pair[0]["chart_json"]),
                        width="stretch",
                        key=f"chart_{msg_idx}_{pair_idx}_0",
                    )
    elif len(charts) == 1:
        c1, _ = st.columns([0.85, 0.15])
        with c1:
            st.plotly_chart(
                pio.from_json(charts[0]["chart_json"]),
                width="stretch",
                key=f"chart_{msg_idx}_0",
            )

    col_meta, _ = st.columns([0.85, 0.15])
    with col_meta:
        executed_sql = payload.get("executed_sql")
        if executed_sql:
            with st.expander("Executed SQL & Returned Rows", expanded=False):
                st.code(executed_sql, language="sql")
                rows = payload.get("rows") or []
                if rows:
                    st.dataframe(pd.DataFrame(rows), width="stretch")
                    if payload.get("truncated"):
                        st.caption("Results capped at 1,000 rows by safety guardrail.")
                else:
                    st.caption("Query returned 0 rows.")

        trace = payload.get("trace")
        if trace:
            with st.expander("Agent Trace & Guardrails", expanded=False):
                st.json(trace)


def _state_to_message_payload(state: AnalyticsFlowState) -> dict:
    return {
        "role": "assistant",
        "content": state.final_answer,
        "route_decision": state.route_decision,
        "clarification_options": state.clarification_options,
        "executed_sql": state.executed_sql,
        "rows": state.rows,
        "truncated": state.truncated,
        "chart_json": state.chart_json,
        "charts": state.charts,
        "trace": {
            "route_decision": state.route_decision,
            "guardrail_category": state.guardrail_category,
            "attempts": state.attempt,
            "validator_approved": state.validator_approved,
            "validator_feedback": state.validator_feedback,
            "tools_used": [t["tool"] for t in state.tool_calls],
            "latency_ms": state.latency_ms,
            "token_usage": state.token_usage,
        },
    }


def _render_connection_page(settings) -> None:
    """Render the welcome page and explicit manual SQLite connection form."""
    left, right = st.columns([1.15, 0.85], gap="large")
    with left:
        st.markdown('<div class="hero-kicker">Your data, in plain language</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="hero-title">Multi-Agent Natural-Language <br> Data Analytics Assistant</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="hero-copy">Connect your database and ask questions in plain English. '
            'Get grounded answers, interactive charts, and the SQL behind every result — powered by a '
            'read-only multi-agent analytics crew.</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            """
            <div class="hero-visual" aria-hidden="true">
              <svg viewBox="0 0 620 248" role="presentation" xmlns="http://www.w3.org/2000/svg">
                <defs>
                  <linearGradient id="viz-panel" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0" stop-color="#f7fbfb"/><stop offset="1" stop-color="#e8f4f5"/>
                  </linearGradient>
                  <linearGradient id="viz-bar" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stop-color="#5ca998"/><stop offset="1" stop-color="#76b4d6"/>
                  </linearGradient>
                  <linearGradient id="viz-area" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stop-color="#539e95" stop-opacity=".22"/>
                    <stop offset="1" stop-color="#539e95" stop-opacity="0"/>
                  </linearGradient>
                  <filter id="viz-shadow" x="-30%" y="-30%" width="160%" height="170%">
                    <feDropShadow dx="0" dy="8" stdDeviation="9" flood-color="#265458" flood-opacity=".11"/>
                  </filter>
                </defs>
                <rect x="1" y="1" width="618" height="246" rx="23" fill="url(#viz-panel)"/>
                <circle cx="548" cy="27" r="90" fill="#a8e0d3" opacity=".2"/>
                <circle cx="95" cy="236" r="94" fill="#a6d4ee" opacity=".2"/>
                <g stroke="#d5e7e8" stroke-width="1">
                  <path d="M56 58H562M56 98H562M56 138H562M56 178H562M56 218H562"/>
                </g>
                <path d="M57 190 C116 183 122 143 185 155 S270 173 322 124 S400 137 448 91 S516 100 563 56 L563 218 L57 218Z" fill="url(#viz-area)"/>
                <g fill="url(#viz-bar)">
                  <rect class="chart-bar" x="96" y="156" width="24" height="62" rx="8"/>
                  <rect class="chart-bar" x="157" y="129" width="24" height="89" rx="8"/>
                  <rect class="chart-bar" x="218" y="144" width="24" height="74" rx="8"/>
                  <rect class="chart-bar" x="279" y="104" width="24" height="114" rx="8"/>
                </g>
                <path class="trend-line" d="M68 184 C117 178 130 140 185 153 S273 165 322 123 S399 132 448 91 S515 99 560 57" fill="none" stroke="#42857b" stroke-width="4" stroke-linecap="round"/>
                <g fill="#fff" stroke="#42857b" stroke-width="3">
                  <circle cx="185" cy="153" r="5"/><circle cx="322" cy="123" r="5"/>
                  <circle cx="448" cy="91" r="5"/><circle cx="560" cy="57" r="5"/>
                </g>
                <g class="float-card" filter="url(#viz-shadow)">
                  <rect x="378" y="120" width="240" height="77" rx="16" fill="#fff"/>
                  <circle cx="398" cy="142" r="6" fill="#51b094"/>
                  <text x="412" y="146" fill="#68848a" font-size="11" font-family="sans-serif">AGENTS VERIFIED</text>
                  <text x="397" y="174" fill="#18383f" font-size="17" font-weight="700" font-family="sans-serif">Clear, grounded answers</text>
                  <text x="397" y="189" fill="#6b868c" font-size="10" font-family="sans-serif">read-only · charts · SQL</text>
                </g>
                <g class="sparkle" fill="#7ec8b5">
                  <path d="M514 43l4 10 10 4-10 4-4 10-4-10-10-4 10-4z"/>
                </g>
                <g class="sparkle" fill="#7bc0e3">
                  <path d="M77 81l3 7 7 3-7 3-3 7-3-7-7-3 7-3z"/>
                </g>
                <g fill="#739096" font-size="10" font-family="sans-serif">
                  <text x="83" y="234">JAN</text><text x="144" y="234">FEB</text>
                  <text x="205" y="234">MAR</text><text x="266" y="234">APR</text>
                </g>
              </svg>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.write("")
        st.markdown(
            '<div class="feature-card"><strong>01 · Connect on your terms</strong><br>'
            '<span>Choose a local SQLite database. Your connection is opened read-only.</span></div>'
            '<div class="feature-card"><strong>02 · Collaborate with AI agents</strong><br>'
            '<span>Router, Analyst, independent Validator, and Presenter verify every step.</span></div>'
            '<div class="feature-card"><strong>03 · Trust what you see</strong><br>'
            '<span>See the answer, charts, executed SQL, returned rows, and safety trace together.</span></div>',
            unsafe_allow_html=True,
        )

    st.markdown(
        '<div class="architecture-heading"><h2>How your question becomes a trusted answer</h2>'
        '<span>Router → Analyst ↔ Validator → Presenter</span></div>',
        unsafe_allow_html=True,
    )
    st.mermaid_chart(
        ARCHITECTURE_FLOW,
        width="stretch",
        alt="User question routes through Router, Analyst, Validator, and Presenter; the Analyst and Validator retry up to three times, while Analyst tools use schema lookup and guarded read-only SQLite.",
    )

    with right:
        with st.container(border=True):
            st.subheader("Connect a database")
            st.caption("Choose a connector. SQLite is available now; PostgreSQL and MySQL are coming soon.")
            st.markdown(
                """
                <div class="connector-grid" role="list" aria-label="Database connectors">
                  <div class="connector-option is-live" role="listitem">
                    <span class="connector-symbol">SQL</span>
                    <strong>SQLite</strong><small>Available now</small>
                  </div>
                  <div class="connector-option" role="listitem">
                    <span class="connector-symbol">PG</span>
                    <strong>PostgreSQL</strong><small>Coming soon</small>
                  </div>
                  <div class="connector-option" role="listitem">
                    <span class="connector-symbol">MY</span>
                    <strong>MySQL</strong><small>Coming soon</small>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.caption("SQLite database file · read-only access")
            with st.form("connect_database_form"):
                initial_path = st.session_state.get(
                    "database_path_input",
                    str(st.session_state.active_database_path or settings.db_path),
                )
                path_text = st.text_input(
                    "Database file path",
                    value=initial_path,
                    placeholder=r"E:\data\my_database.sqlite",
                    help="Enter an absolute path, or a path relative to the project folder.",
                )
                submitted = st.form_submit_button(
                    "Connect securely", type="primary", width="stretch"
                )

            if submitted:
                st.session_state.database_path_input = path_text.strip()
                candidate = Path(path_text.strip()).expanduser()
                if not candidate.is_absolute():
                    candidate = PROJECT_ROOT / candidate
                try:
                    tables = ReadOnlySQLiteExecutor(db_path=candidate).list_tables()
                    if not tables:
                        st.error("This database has no user tables to analyze.")
                    else:
                        previous_path = st.session_state.active_database_path
                        if previous_path and Path(previous_path).resolve() != candidate.resolve():
                            st.session_state.messages = []
                            st.session_state.current_chat_id = new_chat_id()
                        st.session_state.active_database_path = str(candidate.resolve())
                        st.session_state.database_tables = list(tables)
                        st.session_state.database_connected = True
                        st.rerun()
                except DatabaseExecutionError as exc:
                    st.error(f"Could not connect to this database: {exc}")

            st.caption("Try the bundled Olist sample: `data/olist.db`")


def _get_example_groups() -> dict[str, list[str]]:
    if {"orders", "order_items", "order_payments"}.issubset(
        st.session_state.database_tables
    ):
        return EXAMPLE_QUESTIONS
    return {
        "Explore": [
            "How many total records are stored in the main table?",
            "Show the top categories or groups by count.",
            "Compare trends over time.",
        ]
    }


def _render_chat_page(settings) -> None:
    """Render the connected database workspace and multi-turn analytics chat."""
    active_path = Path(st.session_state.active_database_path)
    example_groups = _get_example_groups()

    with st.sidebar:
        if st.button(
            ":material/arrow_back:",
            type="tertiary",
            key="back_to_landing",
            help="Return to the landing page",
        ):
            st.session_state.database_connected = False
            st.session_state.pending_prompt = None
            st.rerun()

        st.markdown(
            '<h1 class="sidebar-assistant-title">Data Analytics Assistant</h1>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f"""
            <div class="sidebar-db-pill">
                <span class="sidebar-db-dot"></span>
                <span>{html.escape(active_path.name)} · Read-only</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.caption(
            f"SELECT-only · {settings.sql_timeout_seconds}s timeout · "
            f"{settings.sql_max_rows:,}-row cap · {settings.max_retries} retries"
        )
        if not settings.openai_api_key:
            st.warning("Add `OPENAI_API_KEY` to `.env` to enable live agent responses.")

        st.write("")
        if st.button(
            ":material/add: New chat",
            key="new_chat_button",
            width="stretch",
        ):
            if st.session_state.messages:
                save_chat(
                    st.session_state.current_chat_id,
                    active_path,
                    st.session_state.messages,
                )
            st.session_state.messages = []
            st.session_state.pending_prompt = None
            st.session_state.current_chat_id = new_chat_id()
            st.rerun()

        saved_chats = list_chats_for_db(active_path)
        st.markdown(
            f'<div class="sidebar-section-label">Chat history ({len(saved_chats)}/20)</div>',
            unsafe_allow_html=True,
        )
        if not saved_chats:
            st.caption("Your previous conversations will appear here.")
        else:
            for chat in saved_chats:
                chat_id = chat["id"]
                is_active = chat_id == st.session_state.current_chat_id
                col_open, col_del = st.columns([0.84, 0.16], gap=None)
                with col_open:
                    if st.button(
                        chat.get("title", "Untitled chat"),
                        key=f"open_chat_{chat_id}",
                        type="primary" if is_active else "secondary",
                        width="stretch",
                    ):
                        if (
                            st.session_state.messages
                            and st.session_state.current_chat_id != chat_id
                        ):
                            save_chat(
                                st.session_state.current_chat_id,
                                active_path,
                                st.session_state.messages,
                            )
                        st.session_state.current_chat_id = chat_id
                        st.session_state.messages = list(chat.get("messages", []))
                        st.session_state.pending_prompt = None
                        st.rerun()
                with col_del:
                    if st.button(
                        ":material/delete:",
                        key=f"delete_chat_{chat_id}",
                        help="Delete this chat",
                        width="stretch",
                    ):
                        delete_chat(chat_id)
                        if is_active:
                            st.session_state.messages = []
                            st.session_state.pending_prompt = None
                            st.session_state.current_chat_id = new_chat_id()
                        st.rerun()

        st.write("")
        with st.expander("Example prompts", expanded=False):
            for group, questions in example_groups.items():
                st.caption(group)
                for idx, question in enumerate(questions):
                    if st.button(
                        question,
                        key=f"example_{group}_{idx}",
                        width="stretch",
                    ):
                        st.session_state.pending_prompt = question

    st.markdown(
        """
        <section class="chat-welcome">
            <h1>What would you like to know about your business?</h1>
            <div class="chat-welcome-copy">
                Ask about sales, delivery, payments, reviews, products, or sellers.
                Our multi-agent crew writes, validates, and visualizes the query for you.
            </div>
            <div class="chat-welcome-badges">
                <span class="chat-welcome-badge is-safe">Read-only access</span>
                <span class="chat-welcome-badge is-private">Customer data masked</span>
                <span class="chat-welcome-badge">Every answer shows its SQL</span>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )
    if not settings.openai_api_key:
        st.info("The database is connected. Configure `OPENAI_API_KEY` to run the CrewAI agents.")

    # Clean starter prompt cards on empty chat state
    if not st.session_state.messages:
        starter_list = next(iter(example_groups.values()))[:3]
        starter_cols = st.columns(len(starter_list))
        for idx, (col, starter) in enumerate(zip(starter_cols, starter_list)):
            with col:
                if st.button(
                    starter,
                    key=f"starter_prompt_{idx}",
                    width="stretch",
                ):
                    st.session_state.pending_prompt = starter

    for idx, msg in enumerate(st.session_state.messages):
        if msg["role"] == "user":
            _render_user_message(msg["content"])
        else:
            _render_assistant_payload(msg, msg_idx=idx)

    user_input = st.chat_input(
        "Ask a question about the connected database...",
        key="chat_prompt_input",
    )
    prompt = user_input or st.session_state.pending_prompt
    if st.session_state.pending_prompt:
        st.session_state.pending_prompt = None

    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        _render_user_message(prompt)
        history = [
            {"role": msg["role"], "content": msg["content"]}
            for msg in st.session_state.messages[:-1]
        ]
        with st.spinner("Router → Analyst → Validator → Presenter..."):
            state = run_analytics_query(
                question=prompt,
                conversation_history=history,
                settings=replace(settings, db_path=active_path),
            )
        payload = _state_to_message_payload(state)
        _render_assistant_payload(payload, msg_idx=len(st.session_state.messages))
        st.session_state.messages.append(payload)
        save_chat(
            st.session_state.current_chat_id,
            active_path,
            st.session_state.messages,
        )
        st.rerun()


def render_app() -> None:
    """Render the connect-first SQLite analytics assistant."""
    st.set_page_config(
        page_title="Data Analytics Assistant",
        page_icon="📊",
        layout="wide",
    )
    st.markdown(ALIGNMENT_CSS, unsafe_allow_html=True)
    _init_session_state()
    settings = get_settings()
    if st.session_state.database_connected:
        _render_chat_page(settings)
    else:
        _render_connection_page(settings)


if __name__ == "__main__":
    render_app()
