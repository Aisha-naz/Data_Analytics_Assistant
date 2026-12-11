"""Unit and UI tests for persistent sidebar chat history (max 20 per database)."""

from __future__ import annotations

import time
from pathlib import Path

from analytics_assistant.ui.chat_history import (
    MAX_CHATS_PER_DB,
    delete_chat,
    get_chat,
    list_chats_for_db,
    new_chat_id,
    save_chat,
)


def _sample_messages(question: str, answer: str = "42 orders") -> list[dict]:
    return [
        {"role": "user", "content": question},
        {
            "role": "assistant",
            "content": answer,
            "route_decision": "proceed",
            "clarification_options": [],
            "executed_sql": "SELECT COUNT(*) AS cnt FROM orders",
            "rows": [{"cnt": 42}],
            "truncated": False,
            "chart_json": '{"data": [], "layout": {}}',
            "charts": [{"chart_type": "bar", "title": "Orders", "chart_json": "{}"}],
            "trace": {"route_decision": "proceed", "attempts": 1},
        },
    ]


def test_save_restore_update_and_delete_chat(tmp_path: Path) -> None:
    history_file = tmp_path / "chat_history.json"
    db_a = tmp_path / "db_a.db"

    # Empty conversation is not persisted
    assert save_chat("empty_1", db_a, [], history_path=history_file) is None
    assert list_chats_for_db(db_a, history_path=history_file) == []

    cid = new_chat_id()
    msgs = _sample_messages("How many orders are in the database?")
    saved = save_chat(cid, db_a, msgs, history_path=history_file)
    assert saved is not None
    assert saved["title"] == "How many orders are in the database?"

    loaded = get_chat(cid, history_path=history_file)
    assert loaded is not None
    assert loaded["messages"] == msgs
    assert loaded["messages"][1]["charts"] == msgs[1]["charts"]
    assert loaded["messages"][1]["executed_sql"] == "SELECT COUNT(*) AS cnt FROM orders"

    # Updating the same chat ID appends messages without duplicating entries
    msgs_turn2 = msgs + _sample_messages("Break it down by status", "delivered: 40")
    save_chat(cid, db_a, msgs_turn2, history_path=history_file)
    all_for_db = list_chats_for_db(db_a, history_path=history_file)
    assert len(all_for_db) == 1
    assert len(all_for_db[0]["messages"]) == 4

    # Deleting removes only that chat
    assert delete_chat(cid, history_path=history_file) is True
    assert delete_chat(cid, history_path=history_file) is False
    assert list_chats_for_db(db_a, history_path=history_file) == []


def test_cap_20_chats_per_db_and_db_isolation(tmp_path: Path) -> None:
    history_file = tmp_path / "chat_history.json"
    db_a = tmp_path / "a.db"
    db_b = tmp_path / "b.db"

    other_id = "chat_b_1"
    save_chat(other_id, db_b, _sample_messages("Question for DB B"), history_path=history_file)

    for idx in range(25):
        time.sleep(0.002)
        save_chat(
            f"chat_a_{idx}",
            db_a,
            _sample_messages(f"Question {idx} for DB A"),
            history_path=history_file,
        )

    chats_a = list_chats_for_db(db_a, history_path=history_file)
    chats_b = list_chats_for_db(db_b, history_path=history_file)

    assert len(chats_a) == MAX_CHATS_PER_DB == 20
    # Most recent 20 chats (5..24) remain, oldest (0..4) evicted
    returned_ids = [c["id"] for c in chats_a]
    assert returned_ids[0] == "chat_a_24"
    assert "chat_a_0" not in returned_ids
    assert "chat_a_4" not in returned_ids
    assert "chat_a_5" in returned_ids

    # DB B history remains strictly isolated and untouched
    assert len(chats_b) == 1
    assert chats_b[0]["id"] == other_id


def test_streamlit_sidebar_history_new_chat_and_delete(
    sample_db_path: Path, tmp_path: Path, monkeypatch
) -> None:
    from streamlit.testing.v1 import AppTest

    from analytics_assistant.ui import chat_history

    history_file = tmp_path / "ui_chat_history.json"
    monkeypatch.setattr(chat_history, "DEFAULT_HISTORY_PATH", history_file)

    chat_1_id = "ui_chat_1"
    chat_2_id = "ui_chat_2"
    save_chat(
        chat_1_id,
        sample_db_path,
        _sample_messages("First saved question", "First answer"),
        history_path=history_file,
    )
    time.sleep(0.002)
    save_chat(
        chat_2_id,
        sample_db_path,
        _sample_messages("Second saved question", "Second answer"),
        history_path=history_file,
    )

    app_path = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=15)
    at.session_state["database_connected"] = True
    at.session_state["active_database_path"] = str(sample_db_path.resolve())
    at.session_state["database_tables"] = ["orders", "order_items", "order_payments"]
    at.session_state["current_chat_id"] = chat_2_id
    at.session_state["messages"] = _sample_messages("Second saved question", "Second answer")
    at.run()

    assert not at.exception

    # Schema expander should NOT appear in the sidebar
    expander_labels = [e.label for e in at.sidebar.expander]
    assert not any("schema" in lbl.lower() for lbl in expander_labels)
    assert "Example prompts" in expander_labels

    # Sidebar should have New chat button, both saved chats, and delete buttons
    sidebar_keys = [b.key for b in at.sidebar.button]
    assert "new_chat_button" in sidebar_keys
    assert f"open_chat_{chat_1_id}" in sidebar_keys
    assert f"open_chat_{chat_2_id}" in sidebar_keys
    assert f"delete_chat_{chat_1_id}" in sidebar_keys
    assert f"delete_chat_{chat_2_id}" in sidebar_keys

    # Clicking chat 1 restores chat 1's messages
    at.sidebar.button(key=f"open_chat_{chat_1_id}").click().run()
    assert at.session_state["current_chat_id"] == chat_1_id
    assert at.session_state["messages"][0]["content"] == "First saved question"

    # Clicking New chat saves current chat and opens a fresh empty chat
    at.sidebar.button(key="new_chat_button").click().run()
    assert at.session_state["messages"] == []
    assert at.session_state["current_chat_id"] not in {chat_1_id, chat_2_id}

    # Deleting chat 1 removes it from sidebar and disk
    at.sidebar.button(key=f"delete_chat_{chat_1_id}").click().run()
    remaining_keys = [b.key for b in at.sidebar.button]
    assert f"open_chat_{chat_1_id}" not in remaining_keys
    assert f"open_chat_{chat_2_id}" in remaining_keys
