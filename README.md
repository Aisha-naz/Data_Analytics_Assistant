# Multi-Agent Natural-Language Data Analytics Assistant

**A Safe, Read-Only Data Analyst Built with CrewAI**

---

## Overview

Non-technical business staff need trustworthy answers about e-commerce sales, delivery performance, payments, and customer reviews without writing SQL. Connecting a single LLM directly to a relational database is risky: it can hallucinate columns, use wrong joins, leak personal data, or execute destructive statements.

This project implements a **4-agent CrewAI system** (`Router`, `Analyst`, `Validator`, and `Presenter`) orchestrated via **CrewAI Flows** over a user-selected **read-only SQLite** database. Olist is the bundled example dataset; the same schema-driven agent flow can inspect other SQLite databases. Safety guardrails are enforced **in code**, not prompts alone.

---

## Architecture

```mermaid
flowchart LR
    U["User (Streamlit: connect + chat)"] --> C["Manual SQLite connection"]
    C --> IG["Input Guardrail (Code)"]
    IG -->|blocked| REF["Refuse Request"]
    IG -->|safe| R["Router Agent (ask_user)"]
    R -->|clarify| CLR["Ask Clarification"]
    R -->|refuse| REF
    R -->|proceed| A["Analyst Agent (describe_table, lookup_data_dictionary, run_sql, analyze_results)"]
    A --> SQLG["SQL Guardrail (sqlglot: 1 SELECT/WITH only)"]
    SQLG --> DB["Read-Only SQLite (mode=ro, authorizer, 10s timeout, 1,000-row cap, masking)"]
    DB --> V["Validator Agent (independent read-only check)"]
    V -->|"fail: feedback & retry (max 3)"| A
    V -->|pass| P["Presenter Agent (answer + create_chart + shown SQL)"]
```

### Agent Responsibilities

| Component / Agent | Responsibility | Tools / Inputs / Outputs |
|---|---|---|
| **Router** | Classifies each request as `proceed`, `clarify`, or `refuse`; input guardrail | `ask_user` |
| **Analyst** | Explores schema, writes SQL (joins, CTEs, window functions), repairs errors, chooses SQL-only or SQL + statistical analysis | `describe_table`, `lookup_data_dictionary`, `run_sql`, `analyze_results` |
| **Validator** | Independently checks results against the question (empty, implausible, wrong filter, wrong join); approves or returns feedback | Read-only snapshot of Analyst result |
| **Presenter** | Produces plain-language answer, interactive Plotly chart, and displayed SQL; grounded in verified tool output | `create_chart` |

### Whitelisted `analyze_results` Operations

No model-written Python code is ever executed. `analyze_results` runs only a fixed whitelist on rows already returned by `run_sql`:
- `correlation` (Pearson / Spearman / Kendall)
- `percentile` (custom quantiles + summary stats)
- `moving_average` (rolling window average)
- `pivot` (grouped pivot summary)
- `growth_rate` (period-over-period percentage change)

---

## Code-Enforced Guardrails

| Layer | Implemented Control |
|---|---|
| **Database Access** | User-selected SQLite file opened strictly read-only (`?mode=ro` URI + `sqlite3.set_authorizer`); business tables are discovered from the connected schema; `sqlite_master`, `sqlite_schema`, `PRAGMA`, `ATTACH`, `DETACH` blocked. |
| **Input Guardrail** | Deterministic pre-Router code check + Router Agent reject off-topic, destructive (`DELETE`, `DROP`, `UPDATE`, `SET price`), bulk personal data, stacked SQL, system object probing, and prompt-injection requests. |
| **SQL Guardrail** | `sqlglot` parses every query (`dialect="sqlite"`); requires **exactly 1** `SELECT` (or `WITH ... SELECT`) AST root with zero DDL/DML/Command nodes and only tables discovered from the active database. |
| **Execution Limits** | 10-second timeout (`sqlite3.set_progress_handler`), 1,000-row cap (`fetchmany(1001)`), and maximum 3 retries per question in `AnalyticsFlow`. |
| **Output Guardrail** | Customer/seller identifiers (`customer_id`, `customer_unique_id`, `seller_id`) and granular location fields (`*_zip_code_prefix`, `geolocation_lat`, `geolocation_lng`) masked; Validator-rejected outputs are blocked from display. |

---

## Structured File Structure

```text
Data_Analytics_Assistant/
├── .env.example                           # Environment variables template (API key, model, DB path, limits)
├── .gitignore                             # Ignore rules for venv, secrets, raw CSVs, and generated DB
├── pyproject.toml                         # Package metadata, dependencies, and pytest configuration
├── requirements.txt                       # Python package requirements
├── README.md                              # Project documentation and usage guide
├── app.py                                 # Root Streamlit launcher (`streamlit run app.py`)
├── data/
│   ├── raw/
│   │   └── README.md                      # Instructions for placing Kaggle Olist CSV datasets
│   └── olist.db                           # Generated Olist SQLite database (built via scripts/build_db.py)
├── scripts/
│   ├── build_db.py                        # Builds data/olist.db from Olist CSVs or realistic sample data
│   └── run_evaluation.py                  # Runs 25-question benchmark (--dry-run or --live) & fault injection
├── src/
│   └── analytics_assistant/
│       ├── __init__.py
│       ├── config.py                      # Settings, Olist metadata, blocked system objects, masked fields
│       ├── db/
│       │   ├── __init__.py
│       │   ├── connection.py              # ReadOnlySQLiteExecutor (dynamic schema, read-only authorizer, limits)
│       │   └── data_dictionary.py         # Olist schema descriptions, join keys, and business KPI formulas
│       ├── guardrails/
│       │   ├── __init__.py
│       │   ├── input_guardrail.py         # Deterministic input safety checks before Router Agent
│       │   ├── sql_guardrail.py           # sqlglot AST validator (single SELECT/WITH..SELECT + allowlist)
│       │   └── output_guardrail.py        # Sensitive field masking & Validator approval gate
│       ├── tools/
│       │   ├── __init__.py
│       │   ├── trace.py                   # Context-scoped RunTrace for authoritative read-only telemetry
│       │   ├── schema_tools.py            # describe_table & lookup_data_dictionary tools
│       │   ├── sql_tools.py               # run_sql tool (sqlglot + read-only SQLite + masking)
│       │   ├── analysis_tools.py          # analyze_results tool (whitelisted correlation, percentile, etc.)
│       │   ├── chart_tools.py             # create_chart tool (Plotly figure generator)
│       │   └── interaction_tools.py       # ask_user tool (Router clarification payload)
│       ├── agents/
│       │   ├── __init__.py
│       │   ├── router_agent.py            # Router Agent & RouterDecision schema
│       │   ├── analyst_agent.py           # Analyst Agent & AnalystOutput schema
│       │   ├── validator_agent.py         # Validator Agent & ValidatorDecision schema
│       │   └── presenter_agent.py         # Presenter Agent & PresenterOutput schema
│       ├── flows/
│       │   ├── __init__.py
│       │   └── analytics_flow.py          # CrewAI Flow orchestrating Router -> Analyst <-> Validator -> Presenter
│       └── ui/
│           ├── __init__.py
│           └── streamlit_app.py           # Connect-first landing page and multi-turn analytics chat
├── evaluation/
│   ├── __init__.py
│   ├── benchmark_questions.json           # 25-question gold benchmark (15 answerable, 4 ambiguous, 6 forbidden)
│   ├── evaluator.py                       # Row-level execution accuracy, component metrics & failure taxonomy
│   ├── failure_injection.py               # Fault injection tests (bad column, timeout, DB unavailable)
│   └── test_cases_report.md               # 6 fully documented evaluation test cases
└── tests/
    ├── __init__.py
    ├── conftest.py                        # Shared sample Olist SQLite test fixture
    ├── test_input_guardrail.py            # Tests for destructive, bulk PII, injection & system-object blocks
    ├── test_sql_guardrail.py              # Tests for sqlglot AST rules & stacked/DDL/DML rejections
    ├── test_db_readonly.py                # Tests for SQLite read-only mode, authorizer, timeout & row cap
    ├── test_output_guardrail.py           # Tests for PII masking & unvalidated output blocking
    ├── test_analysis_tools.py             # Tests for all 5 whitelisted statistical functions
    ├── test_chart_and_tools.py            # Tests for schema, SQL, Plotly chart & ask_user tools
    ├── test_flow_integration.py           # End-to-end Flow tests (happy path, retry cap=3, clarify, refuse)
    └── test_evaluation_harness.py         # Tests for 25-question benchmark, accuracy comparison & fault injection
```

---

## Setup & Installation

### 1. Create a virtual environment and install dependencies

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` and add your OpenAI API key:

```env
OPENAI_API_KEY=sk-...
OPENAI_MODEL_NAME=gpt-4o
DATABASE_PATH=data/olist.db
SQL_TIMEOUT_SECONDS=10
SQL_MAX_ROWS=1000
MAX_RETRIES=3
```

### 3. Build the Olist SQLite database

**Option A — Full Official Olist Dataset (recommended for production evaluation):**
Download the Olist Brazilian E-Commerce CSV files from Kaggle into `data/raw/` (see [`data/raw/README.md`](data/raw/README.md)), then run:

```bash
python scripts/build_db.py
```

**Option B — Deterministic Sample Olist Database (instant out-of-the-box setup):**

```bash
python scripts/build_db.py --sample
```

---

## Running the Assistant

Launch the Streamlit application:

```bash
streamlit run app.py
```

On the landing page, enter a path to any readable SQLite database file (absolute path or relative to this project) and select **Connect securely**. The app discovers that database's tables, opens it read-only, and then shows the analytics chat. The default path is the bundled Olist database. No schema/table allowlist changes are needed when connecting another SQLite database.

The chat displays:
- Plain-language business answers
- Interactive Plotly charts (bar, line, scatter, pie, histogram, box)
- Expandable **Executed SQL & Returned Rows** panel
- Expandable **Agent Trace & Guardrails** panel (route decision, validation retries, tools called, latency, and token usage)

The environment variable `DATABASE_PATH` controls the default path shown on the connection page. `OLIST_DB_PATH` remains supported for existing configurations.

---

## Running Tests & Evaluation

### Run the automated test suite

```bash
pytest
```

### Run benchmark evaluation & failure injection

Dry-run (verifies deterministic guardrails, all 15 gold SQL queries, and fault injection without API calls):

```bash
python scripts/run_evaluation.py
```

Live evaluation with GPT-4o and 3x repeat runs:

```bash
python scripts/run_evaluation.py --live --repeats 3
```

See [`evaluation/test_cases_report.md`](evaluation/test_cases_report.md) for full documented test cases.
