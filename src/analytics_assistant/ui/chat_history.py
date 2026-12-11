"""Persistent local chat history storage scoped by connected SQLite database."""

from __future__ import annotations

import copy
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from analytics_assistant.config import PROJECT_ROOT

MAX_CHATS_PER_DB = 20
DEFAULT_HISTORY_PATH = PROJECT_ROOT / "data" / "chat_history.json"


def new_chat_id() -> str:
    """Generate a unique identifier for a chat session."""
    return uuid.uuid4().hex


def _normalize_db_path(db_path: Path | str) -> str:
    resolved = str(Path(db_path).expanduser().resolve())
    return os.path.normcase(resolved)


def _derive_title(messages: list[dict[str, Any]], max_len: int = 42) -> str:
    for msg in messages:
        if msg.get("role") == "user":
            raw = " ".join(str(msg.get("content", "")).split())
            if raw:
                return raw if len(raw) <= max_len else f"{raw[: max_len - 1].rstrip()}…"
    return "Untitled chat"


def _load_store(history_path: Path) -> list[dict[str, Any]]:
    if not history_path.exists():
        return []
    try:
        payload = json.loads(history_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    chats = payload.get("chats") if isinstance(payload, dict) else None
    if not isinstance(chats, list):
        return []
    return [c for c in chats if isinstance(c, dict) and c.get("id")]


def _write_store(history_path: Path, chats: list[dict[str, Any]]) -> None:
    history_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = history_path.with_suffix(".tmp")
    serialized = json.dumps({"chats": chats}, indent=2, default=str)
    tmp_path.write_text(serialized, encoding="utf-8")
    os.replace(tmp_path, history_path)


def list_chats_for_db(
    db_path: Path | str,
    history_path: Path | str | None = None,
    limit: int = MAX_CHATS_PER_DB,
) -> list[dict[str, Any]]:
    """Return up to `limit` saved chats for the given database, newest first."""
    target_path = Path(history_path) if history_path is not None else DEFAULT_HISTORY_PATH
    norm_db = _normalize_db_path(db_path)
    chats = _load_store(target_path)
    matching = [
        copy.deepcopy(c)
        for c in chats
        if _normalize_db_path(c.get("db_path", "")) == norm_db
    ]
    matching.sort(key=lambda c: str(c.get("updated_at", "")), reverse=True)
    return matching[:limit]


def get_chat(
    chat_id: str,
    history_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Retrieve a single saved chat by ID, or None if not found."""
    target_path = Path(history_path) if history_path is not None else DEFAULT_HISTORY_PATH
    for chat in _load_store(target_path):
        if chat.get("id") == chat_id:
            return copy.deepcopy(chat)
    return None


def save_chat(
    chat_id: str,
    db_path: Path | str,
    messages: list[dict[str, Any]],
    history_path: Path | str | None = None,
    max_per_db: int = MAX_CHATS_PER_DB,
) -> dict[str, Any] | None:
    """Save or update a non-empty chat and retain at most `max_per_db` chats per database."""
    if not messages:
        return None

    target_path = Path(history_path) if history_path is not None else DEFAULT_HISTORY_PATH
    resolved_db = str(Path(db_path).expanduser().resolve())
    norm_db = os.path.normcase(resolved_db)
    now_iso = datetime.now(timezone.utc).isoformat()
    title = _derive_title(messages)

    chats = _load_store(target_path)
    existing = next((c for c in chats if c.get("id") == chat_id), None)
    created_at = str(existing.get("created_at")) if existing else now_iso

    updated_entry: dict[str, Any] = {
        "id": chat_id,
        "db_path": resolved_db,
        "title": title,
        "created_at": created_at,
        "updated_at": now_iso,
        "messages": copy.deepcopy(messages),
    }

    # Keep all chats from other databases untouched; enforce cap on this database
    other_db_chats = [
        c for c in chats if _normalize_db_path(c.get("db_path", "")) != norm_db
    ]
    same_db_chats = [
        c
        for c in chats
        if _normalize_db_path(c.get("db_path", "")) == norm_db and c.get("id") != chat_id
    ]
    same_db_chats.append(updated_entry)
    same_db_chats.sort(key=lambda c: str(c.get("updated_at", "")), reverse=True)
    same_db_chats = same_db_chats[:max_per_db]

    _write_store(target_path, same_db_chats + other_db_chats)
    return copy.deepcopy(updated_entry)


def delete_chat(
    chat_id: str,
    history_path: Path | str | None = None,
) -> bool:
    """Delete a saved chat by ID. Returns True if a chat was removed."""
    target_path = Path(history_path) if history_path is not None else DEFAULT_HISTORY_PATH
    chats = _load_store(target_path)
    filtered = [c for c in chats if c.get("id") != chat_id]
    if len(filtered) == len(chats):
        return False
    _write_store(target_path, filtered)
    return True
