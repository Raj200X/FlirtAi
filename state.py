"""Persistent cooldown and message history tracking per target username."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class StateStore:
    """Tracks when we last messaged each target to enforce safe cooldowns."""

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"targets": {}}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"targets": {}}

    def save(self) -> None:
        self.path.write_text(
            json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def hours_since_last_sent(self, username: str) -> float | None:
        entry = self.data.get("targets", {}).get(username)
        if not entry or not entry.get("last_sent_at"):
            return None
        last_dt = datetime.fromisoformat(entry["last_sent_at"])
        delta = _utc_now() - last_dt
        return delta.total_seconds() / 3600.0

    def record_sent(self, username: str, message: str) -> None:
        targets = self.data.setdefault("targets", {})
        entry = targets.setdefault(username, {"count": 0})
        entry["last_sent_at"] = _utc_now().isoformat()
        entry["last_message"] = message
        entry["count"] = entry.get("count", 0) + 1
        self.save()
