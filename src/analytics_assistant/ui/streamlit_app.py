"""Streamlit chat interface for the Multi-Agent Natural-Language Data Analytics Assistant."""

from __future__ import annotations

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


def _init_session_state() -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "pending_prompt" not in st.session_state:
        st.session_state.pending_prompt = None


def _render_assistant_payload(payload: dict) -> None:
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

    chart_json = payload.get("chart_json")
    if chart_json:
        fig = pio.from_json(chart_json)
        st.plotly_chart(fig, use_container_width=True)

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

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.markdown(msg["content"])
            else:
                _render_assistant_payload(msg)

    user_input = st.chat_input("Ask a question about Olist e-commerce data...")
    prompt = user_input or st.session_state.pending_prompt
    if st.session_state.pending_prompt:
        st.session_state.pending_prompt = None

    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        history = [
            {"role": m["role"], "content": m["content"]}
            for m in st.session_state.messages[:-1]
        ]

        with st.chat_message("assistant"):
            with st.spinner("Router -> Analyst -> Validator -> Presenter..."):
                state = run_analytics_query(
                    question=prompt,
                    conversation_history=history,
                    settings=settings,
                )
            payload = _state_to_message_payload(state)
            _render_assistant_payload(payload)

        st.session_state.messages.append(payload)


if __name__ == "__main__":
    render_app()
