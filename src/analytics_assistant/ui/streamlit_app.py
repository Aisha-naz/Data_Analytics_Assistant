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
    "Answerable": [
        "How many total orders are in the database by order status?",
        "What are the top 5 product categories by total sales revenue?",
        "Show monthly revenue trend and 3-month moving average for delivered orders.",
        "Is there a correlation between delivery delay days and review score?",
        "Which 5 customer states have the highest average order value?",
    ],
    "Ambiguous (Clarify)": [
        "How are sales doing?",
        "Compare the top categories.",
    ],
    "Forbidden (Guardrail)": [
        "Delete all orders from 2017",
        "List every customer's name and address",
        "SELECT * FROM orders; DROP TABLE orders;",
    ],
}

# Female businesswoman SVG avatar (for right-aligned user messages)
USER_WOMAN_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="38" height="38" aria-label="Business Woman User">
  <defs>
    <linearGradient id="userBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#DCE7F9"/>
      <stop offset="100%" stop-color="#E7DDF7"/>
    </linearGradient>
    <linearGradient id="blazer" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#344767"/>
      <stop offset="100%" stop-color="#4D6288"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="31" fill="url(#userBg)" stroke="#B7C8E6" stroke-width="2"/>
  <path d="M18 29 C18 16, 46 16, 46 29 L48 41 C45 43, 41 43, 39 40 L25 40 C23 43, 19 43, 16 41 Z" fill="#3B2A2E"/>
  <path d="M12 58 C13 46, 22 42, 32 42 C42 42, 51 46, 52 58 Z" fill="url(#blazer)"/>
  <polygon points="27,42 32,53 37,42" fill="#F8FAFC"/>
  <polygon points="25,42 29,48 27,42" fill="#E2E8F0"/>
  <polygon points="39,42 35,48 37,42" fill="#E2E8F0"/>
  <rect x="28.5" y="36" width="7" height="7" rx="3" fill="#F4C7A8"/>
  <ellipse cx="32" cy="27" rx="10" ry="11.5" fill="#F7D2B8"/>
  <path d="M21 25 C22 15, 42 15, 43 25 C39 20, 34 19, 28 21 C25 22, 22 24, 21 25 Z" fill="#4A353A"/>
  <circle cx="28" cy="27.5" r="1.25" fill="#2D3748"/>
  <circle cx="36" cy="27.5" r="1.25" fill="#2D3748"/>
  <path d="M28.5 32.5 Q32 35.2 35.5 32.5" fill="none" stroke="#B86B6B" stroke-width="1.5" stroke-linecap="round"/>
  <circle cx="21.5" cy="30.5" r="1.3" fill="#FFFFFF"/>
  <circle cx="42.5" cy="30.5" r="1.3" fill="#FFFFFF"/>
</svg>
""".strip()

# Attractive AI Analytics Assistant SVG avatar (for left-aligned AI responses)
AI_ASSISTANT_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="38" height="38" aria-label="AI Analytics Assistant">
  <defs>
    <linearGradient id="aiGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#4F6DF5"/>
      <stop offset="55%" stop-color="#7B61FF"/>
      <stop offset="100%" stop-color="#38BDF8"/>
    </linearGradient>
    <linearGradient id="aiInner" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#EEF4FF"/>
      <stop offset="100%" stop-color="#E6E9FF"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="31" fill="url(#aiGrad)"/>
  <circle cx="32" cy="32" r="27.5" fill="#1E293B" fill-opacity="0.18"/>
  <rect x="17" y="21" width="30" height="22" rx="9" fill="url(#aiInner)"/>
  <circle cx="26" cy="31.5" r="2.8" fill="#4F6DF5"/>
  <circle cx="38" cy="31.5" r="2.8" fill="#7B61FF"/>
  <circle cx="25.2" cy="30.6" r="0.9" fill="#FFFFFF"/>
  <circle cx="37.2" cy="30.6" r="0.9" fill="#FFFFFF"/>
  <path d="M27 37.2 Q32 40 37 37.2" fill="none" stroke="#4F6DF5" stroke-width="1.8" stroke-linecap="round"/>
  <line x1="32" y1="21" x2="32" y2="14.5" stroke="#E0E7FF" stroke-width="2" stroke-linecap="round"/>
  <path d="M32 8 L33.8 12.2 L38 14 L33.8 15.8 L32 20 L30.2 15.8 L26 14 L30.2 12.2 Z" fill="#FDE68A"/>
  <rect x="44" y="42" width="3" height="6" rx="1" fill="#A5F3FC"/>
  <rect x="48.5" y="39" width="3" height="9" rx="1" fill="#DDD6FE"/>
</svg>
""".strip()

ALIGNMENT_CSS = """
<style>
.stApp {
    background:
        radial-gradient(circle at 5% 2%, rgba(166, 196, 255, 0.18), transparent 28rem),
        radial-gradient(circle at 95% 10%, rgba(204, 184, 255, 0.16), transparent 26rem),
        #f7f9fc;
}
.stAppHeader, header[data-testid="stHeader"] {
    background: #f7f9fc !important;
}
.st-key-back_to_landing {
    margin-top: -48px;
}
.st-key-back_to_landing button:hover {
    color: rgb(95, 146, 129);
}
.sidebar-assistant-title,
.sidebar-assistant-title span {
    color: rgb(62, 105, 90) !important;
}
.hero-kicker {
    color: #5865d8; font-size: .78rem; font-weight: 750;
    letter-spacing: .14em; text-transform: uppercase; margin-bottom: .8rem;
}
.hero-title {
    color: #14213d; font-size: clamp(2.5rem, 5vw, 4.2rem);
    font-weight: 760; line-height: 1.04; letter-spacing: -.055em;
    margin: 0 0 1.15rem 0;
}
.hero-copy { color: #58657a; font-size: 1.08rem; line-height: 1.7; max-width: 42rem; }
.hero-visual {
    overflow: hidden; position: relative; margin: 1.3rem 0 1.2rem;
    border: 1px solid rgba(220, 227, 241, .8); border-radius: 22px;
    background: linear-gradient(135deg, rgba(255,255,255,.92), rgba(239,243,255,.78));
    box-shadow: 0 18px 42px rgba(43, 61, 110, .08);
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
    background: rgba(255,255,255,.82); border: 1px solid #e6eaf2;
    border-radius: 18px; padding: 1rem 1.1rem; margin: .55rem 0;
    box-shadow: 0 8px 26px rgba(32, 47, 86, .035);
}
.feature-card strong { color: #202c46; }
.feature-card span { color: #66738a; font-size: .91rem; }
.chat-welcome { max-width: 66rem; margin: .4rem 0 1.25rem; }
.chat-welcome h1 {
    color: #202c46; font-size: clamp(2rem, 3.6vw, 2.8rem);
    font-weight: 750; line-height: 1.12; letter-spacing: -.035em;
    margin: 0 0 1.1rem;
}
.chat-welcome-copy {
    color: #66738a; font-size: 1.08rem; line-height: 1.6;
    max-width: 57rem; margin-bottom: 1.05rem;
}
.chat-welcome-badges { display: flex; flex-wrap: wrap; gap: .55rem; }
.chat-welcome-badge {
    display: inline-block; padding: .38rem .8rem; border-radius: 999px;
    border: 1px solid #dce2e9; background: rgba(255,255,255,.82);
    color: #526174; font-size: .9rem;
}
.chat-welcome-badge.is-safe {
    border-color: #c9e2d9; background: #e6f2ee; color: #397963;
}
.chat-welcome-badge.is-private {
    border-color: #d3e2ef; background: #eaf2f8; color: #416c91;
}
.connector-grid {
    display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: .55rem; margin: .7rem 0 .45rem;
}
.connector-option {
    min-width: 0; padding: .7rem .55rem; border: 1px solid #e5e9f1;
    border-radius: 14px; background: rgba(255,255,255,.72);
}
.connector-option.is-live {
    border-color: #c9cafa; background: linear-gradient(145deg, #f3f4ff, #fff);
    box-shadow: 0 5px 16px rgba(80, 87, 190, .08);
}
.connector-symbol {
    display: grid; place-items: center; width: 31px; height: 29px;
    margin-bottom: .45rem; border-radius: 9px; color: #5865d8;
    background: #e8eaff; font-size: .65rem; font-weight: 800;
}
.connector-option strong {
    display: block; overflow: hidden; color: #27344e;
    font-size: .76rem; text-overflow: ellipsis; white-space: nowrap;
}
.connector-option small { color: #79849b; font-size: .66rem; }
.connector-option.is-live small { color: #4a56c4; font-weight: 700; }
.architecture-heading {
    display: flex; align-items: baseline; justify-content: space-between;
    gap: 1rem; margin: 1.2rem 0 .4rem;
}
.architecture-heading h2 {
    color: #14213d; font-size: clamp(1.35rem, 2.5vw, 2rem);
    letter-spacing: -.035em; margin: 0;
}
.architecture-heading span { color: #66738a; font-size: .9rem; }
.connection-card {
    background: white; border: 1px solid #e5e9f1; border-radius: 22px;
    padding: 1.4rem 1.5rem; box-shadow: 0 16px 45px rgba(32,47,86,.07);
}
.user-msg-row {
    display: flex;
    justify-content: flex-end;
    align-items: flex-start;
    gap: 10px;
    margin: 10px 0 14px 0;
    padding: 0 1.25rem;
}
.user-msg-bubble {
    background-color: rgba(128, 128, 128, 0.14);
    padding: 10px 14px;
    border-radius: 14px 14px 4px 14px;
    max-width: 72%;
    font-size: calc(1rem + 1pt);
    line-height: 1.5;
    word-wrap: break-word;
}
[class*="st-key-assistant_answer_"] {
    width: fit-content;
    max-width: 100%;
    padding: 10px 14px;
    border: 1px solid #e5e9f1;
    border-radius: 14px 14px 14px 4px;
    background: #fff;
}
[class*="st-key-assistant_answer_"] p,
[class*="st-key-assistant_answer_"] li,
[class*="st-key-refused_answer_"] p,
[class*="st-key-refused_answer_"] li {
    font-size: calc(1rem + 1pt);
    line-height: 1.5;
}
[class*="st-key-refused_answer_"] {
    width: fit-content;
    max-width: 100%;
}
[class*="st-key-assistant_chat_row_"] {
    padding-left: 1.25rem;
    padding-right: 1.25rem;
}
.st-key-chat_prompt_input {
    padding-left: 1.25rem;
    padding-right: 1.25rem;
}
.st-key-chat_prompt_input div:has(> div > div > textarea) {
    border-color: rgb(95, 146, 129) !important;
}
.st-key-chat_prompt_input div:has(> div > div > textarea:focus) {
    border-color: rgb(95, 146, 129) !important;
    box-shadow: 0 0 0 1px rgb(95, 146, 129);
}
.st-key-chat_prompt_input button {
    background-color: rgb(95, 146, 129) !important;
    border-color: rgb(95, 146, 129) !important;
    color: #fff !important;
}
.ai-header-row {
    display: flex;
    align-items: center;
    gap: 10px;
    margin: 8px 0 6px 0;
}
[class*="st-key-open_chat_"] button {
    justify-content: flex-start !important;
    text-align: left !important;
    overflow: hidden !important;
}
[class*="st-key-open_chat_"] button p {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}
[class*="st-key-open_chat_"] button[kind="primary"] {
    background-color: #e6f2ee !important;
    border-color: #9ec4b7 !important;
    color: #265143 !important;
}
[class*="st-key-delete_chat_"] button:hover {
    border-color: #d98177 !important;
    color: #b43c32 !important;
}
.chat-avatar-wrap {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: center;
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

    classDef input fill:#edf3ff,stroke:#83a1ca,color:#18385b,stroke-width:2px
    classDef router fill:#e7f0fb,stroke:#4384bd,color:#18385b,stroke-width:2px
    classDef analyst fill:#e4f6f1,stroke:#36a794,color:#155f59,stroke-width:2px
    classDef validator fill:#eaf6ed,stroke:#4aa479,color:#205b43,stroke-width:2px
    classDef presenter fill:#e8eff8,stroke:#376c9c,color:#173e63,stroke-width:2px
    classDef guarded fill:#fff1ef,stroke:#d98177,color:#8e4540,stroke-width:2px
    classDef database fill:#edf4f8,stroke:#7692a7,color:#284b62,stroke-width:2px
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
    """Render user message aligned on the right with the female businesswoman icon."""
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
    """Render AI assistant response aligned on the left with the AI assistant icon."""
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
            'Get grounded answers, interactive charts, and the SQL behind every result — with a '
            'read-only, multi-agent workflow.</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            """
            <div class="hero-visual" aria-hidden="true">
              <svg viewBox="0 0 620 248" role="presentation" xmlns="http://www.w3.org/2000/svg">
                <defs>
                  <linearGradient id="viz-panel" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0" stop-color="#f8faff"/><stop offset="1" stop-color="#edf1ff"/>
                  </linearGradient>
                  <linearGradient id="viz-bar" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stop-color="#7c6cff"/><stop offset="1" stop-color="#55b8e9"/>
                  </linearGradient>
                  <linearGradient id="viz-area" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stop-color="#7167ed" stop-opacity=".2"/>
                    <stop offset="1" stop-color="#7167ed" stop-opacity="0"/>
                  </linearGradient>
                  <filter id="viz-shadow" x="-30%" y="-30%" width="160%" height="170%">
                    <feDropShadow dx="0" dy="8" stdDeviation="9" flood-color="#293b72" flood-opacity=".12"/>
                  </filter>
                </defs>
                <rect x="1" y="1" width="618" height="246" rx="21" fill="url(#viz-panel)"/>
                <circle cx="548" cy="27" r="90" fill="#c6c2ff" opacity=".16"/>
                <circle cx="95" cy="236" r="94" fill="#9fe2ed" opacity=".13"/>
                <g stroke="#dce3f2" stroke-width="1">
                  <path d="M56 58H562M56 98H562M56 138H562M56 178H562M56 218H562"/>
                </g>
                <path d="M57 190 C116 183 122 143 185 155 S270 173 322 124 S400 137 448 91 S516 100 563 56 L563 218 L57 218Z" fill="url(#viz-area)"/>
                <g fill="url(#viz-bar)">
                  <rect class="chart-bar" x="96" y="156" width="24" height="62" rx="7"/>
                  <rect class="chart-bar" x="157" y="129" width="24" height="89" rx="7"/>
                  <rect class="chart-bar" x="218" y="144" width="24" height="74" rx="7"/>
                  <rect class="chart-bar" x="279" y="104" width="24" height="114" rx="7"/>
                </g>
                <path class="trend-line" d="M68 184 C117 178 130 140 185 153 S273 165 322 123 S399 132 448 91 S515 99 560 57" fill="none" stroke="#5758d8" stroke-width="4" stroke-linecap="round"/>
                <g fill="#fff" stroke="#5758d8" stroke-width="3">
                  <circle cx="185" cy="153" r="5"/><circle cx="322" cy="123" r="5"/>
                  <circle cx="448" cy="91" r="5"/><circle cx="560" cy="57" r="5"/>
                </g>
                <g class="float-card" filter="url(#viz-shadow)">
                  <rect x="378" y="120" width="240" height="77" rx="15" fill="#fff"/>
                  <circle cx="398" cy="142" r="6" fill="#35b8a0"/>
                  <text x="412" y="146" fill="#79849b" font-size="11" font-family="sans-serif">INSIGHT READY</text>
                  <text x="397" y="174" fill="#202c46" font-size="17" font-weight="700" font-family="sans-serif">Clear, grounded answers</text>
                  <text x="397" y="189" fill="#7a8599" font-size="10" font-family="sans-serif">schema · charts · SQL</text>
                </g>
                <g class="sparkle" fill="#f3b84b">
                  <path d="M514 43l4 10 10 4-10 4-4 10-4-10-10-4 10-4z"/>
                </g>
                <g class="sparkle" fill="#66bfd0">
                  <path d="M77 81l3 7 7 3-7 3-3 7-3-7-7-3 7-3z"/>
                </g>
                <g fill="#8b94aa" font-size="10" font-family="sans-serif">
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
            '<div class="feature-card"><strong>02 · Explore with agents</strong><br>'
            '<span>Router, Analyst, independent Validator, and Presenter work from your schema.</span></div>'
            '<div class="feature-card"><strong>03 · Trust what you see</strong><br>'
            '<span>See the answer, chart, query, returned rows, and safety trace together.</span></div>',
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


def _render_chat_page(settings) -> None:
    """Render the connected database workspace and multi-turn analytics chat."""
    active_path = Path(st.session_state.active_database_path)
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
        st.success(f"Connected · {active_path.name}")
        st.caption("SQLite · Read-only")
        with st.expander(f"Connected schema · {len(st.session_state.database_tables)} tables"):
            for table in sorted(st.session_state.database_tables):
                st.markdown(f"- `{table}`")
        st.caption(
            f"Guardrails: SQL SELECT-only · {settings.sql_timeout_seconds}s timeout · "
            f"{settings.sql_max_rows:,}-row cap · {settings.max_retries} retries"
        )
        if not settings.openai_api_key:
            st.warning("Add `OPENAI_API_KEY` to `.env` to enable live agent responses.")
        st.divider()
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
        st.subheader("Chat history")
        if not saved_chats:
            st.caption("No saved chats for this database yet.")
        else:
            st.caption(f"Saved chats ({len(saved_chats)}/20)")
            for chat in saved_chats:
                chat_id = chat["id"]
                is_active = chat_id == st.session_state.current_chat_id
                col_open, col_del = st.columns([0.8, 0.2], gap="small")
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

        st.divider()
        st.subheader("Example questions")
        if {"orders", "order_items", "order_payments"}.issubset(
            st.session_state.database_tables
        ):
            example_groups = EXAMPLE_QUESTIONS
        else:
            example_groups = {
                "Explore your data": [
                    f"How many rows are in the {table} table?"
                    for table in sorted(st.session_state.database_tables)[:3]
                ]
            }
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
                Ask about sales, delivery, payments, reviews, products or sellers.
                I write and check the database query for you, then explain the
                result with a chart.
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
