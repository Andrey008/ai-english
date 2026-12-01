"""The client card: who the generated client is (EPIC-11 STORY-11-03).

Random facts are chosen in code (`client_gen.py`), the narrative fields
by the LLM. Before the client's first finished session the consultant sees
only name, age and gender (EPIC-11 decision 16) — `public_view`.
"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

OPENNESS_LEVELS = ("open", "guarded", "closed", "avoiding", "testing")


class ClientCard(BaseModel):
    # Fixed in code.
    first_name: str
    patronymic: str
    last_name: str
    gender: str  # "male" | "female"
    birth_date: date
    birth_time: str  # "HH:MM"
    birth_place: str
    topic: str
    openness: str
    # Written by the LLM.
    occupation: str = Field(min_length=2)
    family: str = Field(min_length=2)
    presenting_problem: str = Field(min_length=10)
    hidden_layer: str = Field(min_length=10)
    speech_style: str = Field(min_length=2)

    @property
    def full_name(self) -> str:
        return f"{self.last_name} {self.first_name} {self.patronymic}"

    def age(self, today: date | None = None) -> int:
        today = today or date.today()
        b = self.birth_date
        return today.year - b.year - ((today.month, today.day) < (b.month, b.day))


def public_view(card: ClientCard, unlocked: bool, today: date | None = None) -> dict:
    """What the consultant may see: name/age/gender until the first finished
    session, the whole card after."""
    view = {"name": card.first_name, "full_name": card.full_name, "age": card.age(today),
            "gender": card.gender, "unlocked": unlocked}
    if unlocked:
        view["card"] = card.model_dump(mode="json")
    return view
