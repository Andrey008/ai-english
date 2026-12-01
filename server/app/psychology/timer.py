"""Consultation length (EPIC-11 STORY-11-05, decision 14): ~45 minutes,
soft end. Nothing is cut: at T-wrap_up the client is told (in a hidden
note on the consultant's next turn) that time is nearly up; at T it is
told to answer briefly and say goodbye. The app shows its own countdown
from `limit_s`/`elapsed_s` in `session_ready`.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

WRAP_UP_HINT = (
    "[Сообщение от приложения, не от психолога: до конца консультации осталось около {minutes} минут. "
    "Продолжай как обычно, новых больших тем сам(а) не открывай.]"
)
OVER_HINT = (
    "[Сообщение от приложения, не от психолога: время консультации вышло. Коротко ответь на последние "
    "слова консультанта и мягко скажи, что время, кажется, закончилось, — попрощайся по-человечески.]"
)


class ConsultationTimer:
    def __init__(self, cfg: dict[str, Any], started_at: datetime | None = None):
        self.limit_s = int(float(cfg.get("session_minutes", 45)) * 60)
        self.wrap_up_s = int(float(cfg.get("wrap_up_minutes", 5)) * 60)
        self.started_at = started_at or datetime.now(timezone.utc)
        self._told: set[str] = set()

    def elapsed_s(self, now: datetime | None = None) -> int:
        return max(0, int(((now or datetime.now(timezone.utc)) - self.started_at).total_seconds()))

    def phase(self, now: datetime | None = None) -> str:
        elapsed = self.elapsed_s(now)
        if elapsed >= self.limit_s:
            return "over"
        if elapsed >= self.limit_s - self.wrap_up_s:
            return "wrap_up"
        return "running"

    def status(self, now: datetime | None = None) -> dict:
        elapsed = self.elapsed_s(now)
        return {"limit_s": self.limit_s, "elapsed_s": elapsed,
                "remaining_s": max(0, self.limit_s - elapsed), "phase": self.phase(now)}

    def take_hint(self, now: datetime | None = None) -> str | None:
        """The note to add to this turn's LLM input, once per phase."""
        phase = self.phase(now)
        if phase == "running" or phase in self._told:
            return None
        self._told.add(phase)
        if phase == "wrap_up":
            minutes = max(1, round((self.limit_s - self.elapsed_s(now)) / 60))
            return WRAP_UP_HINT.format(minutes=minutes)
        self._told.add("wrap_up")  # jumped straight past it: only the goodbye
        return OVER_HINT
