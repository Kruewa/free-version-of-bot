"""Persistent view state store — views survive bot restarts via SQLite."""
from __future__ import annotations

import random
import string
from typing import Any

from core_db import view_store_put, view_store_remove, view_store_get, view_store_get_all, view_store_get_by_type


def generate_id() -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=12))


def put(view_id: str, view_type: str, state: dict[str, Any], message_id: int | None = None) -> None:
    view_store_put(view_id, view_type, state, message_id)


def remove(view_id: str) -> None:
    view_store_remove(view_id)


def get(view_id: str) -> dict[str, Any] | None:
    return view_store_get(view_id)


def get_all() -> dict[str, dict[str, Any]]:
    return view_store_get_all()


def get_by_type(view_type: str) -> list[tuple[str, dict[str, Any]]]:
    return view_store_get_by_type(view_type)
