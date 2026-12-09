"""Streamlit chat interface for the Multi-Agent Natural-Language Data Analytics Assistant."""

from __future__ import annotations

import html

import pandas as pd
import plotly.io as pio
import streamlit as st

from analytics_assistant.config import ALLOWED_TABLES, get_settings
from analytics_assistant.flows.analytics_flow import AnalyticsFlowState, run_analytics_query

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
.user-msg-row {
    display: flex;
    justify-content: flex-end;
    align-items: flex-start;
    gap: 10px;
    margin: 10px 0 14px 0;
}
.user-msg-bubble {
    background-color: rgba(128, 128, 128, 0.14);
    padding: 10px 14px;
    border-radius: 14px 14px 4px 14px;
    max-width: 72%;
    line-height: 1.5;
    word-wrap: break-word;
}
.ai-header-row {
    display: flex;
    align-items: center;
    gap: 10px;
    margin: 8px 0 6px 0;
}
.chat-avatar-wrap {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: center;
}
</style>
""".strip()


def _init_session_state() -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "pending_prompt" not in st.session_state:
        st.session_state.pending_prompt = None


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
    col_left, _ = st.columns([0.85, 0.15])
    with col_left:
        st.markdown(
            f"""
            <div class="ai-header-row">
                <div class="chat-avatar-wrap">{AI_ASSISTANT_SVG}</div>
                <strong>AI Assistant</strong>
            </div>
            """,
            unsafe_allow_html=True,
        )

        route = payload.get("route_decision", "")
        if route == "refuse":
            st.warning(payload.get("content", "Request refused by safety guardrails."))
        elif route == "clarify":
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
                        use_container_width=True,
                        key=f"chart_{msg_idx}_{pair_idx}_0",
                    )
                with c2:
                    st.plotly_chart(
                        pio.from_json(pair[1]["chart_json"]),
                        use_container_width=True,
                        key=f"chart_{msg_idx}_{pair_idx}_1",
                    )
            else:
                c1, _ = st.columns([0.85, 0.15])
                with c1:
                    st.plotly_chart(
                        pio.from_json(pair[0]["chart_json"]),
                        use_container_width=True,
                        key=f"chart_{msg_idx}_{pair_idx}_0",
                    )
    elif len(charts) == 1:
        c1, _ = st.columns([0.85, 0.15])
        with c1:
            st.plotly_chart(
                pio.from_json(charts[0]["chart_json"]),
                use_container_width=True,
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
                    st.dataframe(pd.DataFrame(rows), use_container_width=True)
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


def render_app() -> None:
    """Render the Streamlit analytics assistant chat application."""
    st.set_page_config(
        page_title="Olist Multi-Agent Data Analyst",
        page_icon="📊",
        layout="wide",
    )
    st.markdown(ALIGNMENT_CSS, unsafe_allow_html=True)

    _init_session_state()
    settings = get_settings()

    with st.sidebar:
        st.title("Safe Read-Only Analyst")
        st.caption("CrewAI Multi-Agent System over Olist E-Commerce SQLite")

        db_ok = settings.db_path.exists()
        st.markdown(f"**Database:** `{'Ready' if db_ok else 'Missing'}` (`{settings.db_path.name}`)")
        st.markdown(f"**Model:** `{settings.openai_model_name}`")
        st.markdown(
            f"**Guardrails:** Read-Only URI · `sqlglot` Single-SELECT · "
            f"{settings.sql_timeout_seconds}s Timeout · {settings.sql_max_rows}-Row Cap · "
            f"Max {settings.max_retries} Retries"
        )

        with st.expander("Allowlisted Tables"):
            for tbl in sorted(ALLOWED_TABLES):
                st.markdown(f"- `{tbl}`")

        st.divider()
        st.subheader("Try Example Questions")
        for group, questions in EXAMPLE_QUESTIONS.items():
            st.caption(group)
            for idx, q in enumerate(questions):
                if st.button(q, key=f"ex_{group}_{idx}", use_container_width=True):
                    st.session_state.pending_prompt = q

        st.divider()
        if st.button("Clear Conversation", use_container_width=True):
            st.session_state.messages = []
            st.session_state.pending_prompt = None
            st.rerun()

    st.header("Multi-Agent Natural-Language Data Analytics Assistant")
    st.markdown(
        "Ask business questions about **Olist sales, deliveries, payments, products, and reviews**. "
        "All queries are validated in code (`sqlglot` + read-only SQLite + PII masking)."
    )

    if not settings.openai_api_key:
        st.info(
            "Tip: Set `OPENAI_API_KEY` in `.env` to enable live GPT-4o CrewAI agents. "
            "Deterministic input guardrails still protect all forbidden inputs."
        )

    for idx, msg in enumerate(st.session_state.messages):
        if msg["role"] == "user":
            _render_user_message(msg["content"])
        else:
            _render_assistant_payload(msg, msg_idx=idx)

    user_input = st.chat_input("Ask a question about Olist e-commerce data...")
    prompt = user_input or st.session_state.pending_prompt
    if st.session_state.pending_prompt:
        st.session_state.pending_prompt = None

    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        _render_user_message(prompt)

        history = [
            {"role": m["role"], "content": m["content"]}
            for m in st.session_state.messages[:-1]
        ]

        with st.spinner("Router -> Analyst -> Validator -> Presenter..."):
            state = run_analytics_query(
                question=prompt,
                conversation_history=history,
                settings=settings,
            )
        payload = _state_to_message_payload(state)
        _render_assistant_payload(payload, msg_idx=len(st.session_state.messages))
        st.session_state.messages.append(payload)


if __name__ == "__main__":
    render_app()
