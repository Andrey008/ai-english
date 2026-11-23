"""EPIC-11 STORY-11-03: random client facts, card validation, visibility."""
from __future__ import annotations

import asyncio
import random
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import app.main as main
from app.config import DEFAULT_CONFIG_PATH, load_config
from app.psychology.card import public_view
from app.psychology.client_gen import (
    OPENNESS_RU, ClientGenerator, build_card, card_prompt, client_preset, pick_facts,
)
from app.psychology.names import feminine_surname

TODAY = date(2026, 11, 23)
CFG = load_config(DEFAULT_CONFIG_PATH.parent / "psychology.yaml")["psychology"]
NARRATIVE = {
    "occupation": "бухгалтер в строительной фирме",
    "family": "замужем, сын 12 лет, мама живёт рядом",
    "presenting_problem": "Мама каждый день звонит и указывает, как мне жить.",
    "hidden_layer": "Боится, что без одобрения мамы её никто не будет любить.",
    "speech_style": "говорит быстро, часто «ну вот», извиняется",
}


def test_facts_are_random_but_reproducible_and_valid():
    a = pick_facts(CFG, random.Random(1), TODAY)
    assert a == pick_facts(CFG, random.Random(1), TODAY)
    facts = [pick_facts(CFG, random.Random(seed), TODAY) for seed in range(200)]
    assert all(CFG["age_min"] <= f.age(TODAY) <= CFG["age_max"] for f in facts)
    assert all(f.topic in CFG["topics"] for f in facts)
    assert all(f.openness in OPENNESS_RU for f in facts)
    assert all(f.voice in CFG["voices"][f.gender] for f in facts)
    assert len({f.birth_date for f in facts}) > 150
    assert {f.gender for f in facts} == {"female", "male"}
    assert len({f.topic for f in facts}) == len(CFG["topics"])
    women = [f for f in facts if f.gender == "female"]
    assert all(f.patronymic.endswith("на") for f in women)
    assert all(f.patronymic.endswith("ич") for f in facts if f.gender == "male")


def test_taken_names_are_avoided():
    first = pick_facts(CFG, random.Random(5), TODAY)
    again = pick_facts(CFG, random.Random(5), TODAY, {f"{first.first_name} {first.last_name}"})
    assert (again.first_name, again.last_name) != (first.first_name, first.last_name)


def test_feminine_surname():
    assert feminine_surname("Иванов") == "Иванова"
    assert feminine_surname("Ильин") == "Ильина"
    assert feminine_surname("Островский") == "Островская"
    assert feminine_surname("Шевчук") == "Шевчук"


def test_card_prompt_states_the_code_computed_age():
    facts = pick_facts(CFG, random.Random(3), TODAY)
    prompt = card_prompt(facts, TODAY)
    assert f"{facts.age(TODAY)} лет" in prompt
    assert facts.topic in prompt and OPENNESS_RU[facts.openness] in prompt


def test_build_card_rejects_empty_narrative():
    facts = pick_facts(CFG, random.Random(3), TODAY)
    card = build_card(facts, NARRATIVE)
    assert card.age(TODAY) == facts.age(TODAY)
    with pytest.raises(ValidationError):
        build_card(facts, {**NARRATIVE, "hidden_layer": ""})


def test_public_view_hides_the_card_until_unlocked():
    card = build_card(pick_facts(CFG, random.Random(3), TODAY), NARRATIVE)
    locked = public_view(card, unlocked=False, today=TODAY)
    assert set(locked) == {"name", "full_name", "age", "gender", "unlocked"}
    assert public_view(card, unlocked=True, today=TODAY)["card"]["hidden_layer"] == NARRATIVE["hidden_layer"]


class FakeGenerator(ClientGenerator):
    def __init__(self):  # no Ollama
        self.seed = 0

    async def generate(self, taken_names, rng=None, today=None):
        self.seed += 1
        facts = pick_facts(CFG, random.Random(self.seed), TODAY, taken_names)
        return client_preset(build_card(facts, NARRATIVE), facts.voice)


@pytest.fixture
def psych_client(monkeypatch, tmp_path):
    config = load_config(DEFAULT_CONFIG_PATH.parent / "psychology.yaml")
    config["security"] = {"auth_required": False}
    config["persistence"] = {"db_path": str(tmp_path / "p.db")}
    config["presets"] = {"dir": str(tmp_path / "clients")}
    monkeypatch.setattr(main, "get_config", lambda: config)
    app = main.create_app()
    app.state.client_generator = FakeGenerator()
    asyncio.run(app.state.db.start())
    yield app, TestClient(app)
    asyncio.run(app.state.db.stop())


def test_clients_routes(psych_client):
    app, client = psych_client
    created = client.post("/clients").json()
    assert created["unlocked"] is False and "card" not in created and created["sessions"] == 0
    cid = created["id"]
    assert [c["id"] for c in client.get("/clients").json()] == [cid]
    assert client.get("/characters").status_code == 404  # would leak the card

    async def finished_session():
        await app.state.db.create_session("s1", character_id=cid)
        await app.state.db.end_session("s1")
    asyncio.run(finished_session())
    view = client.get(f"/clients/{cid}").json()
    assert view["unlocked"] is True and view["sessions"] == 1
    assert view["card"]["topic"] in CFG["topics"]

    assert client.delete(f"/clients/{cid}").status_code == 204
    assert client.get(f"/clients/{cid}").status_code == 404


def test_clients_routes_absent_in_english_mode(monkeypatch, tmp_path):
    config = load_config(DEFAULT_CONFIG_PATH)
    config["security"] = {"auth_required": False}
    monkeypatch.setattr(main, "get_config", lambda: config)
    assert TestClient(main.create_app()).get("/clients").status_code == 404


def test_latin_words_trigger_one_retry():
    from app.psychology.client_gen import has_latin

    class Scripted(ClientGenerator):
        def __init__(self, answers):
            self._cfg, self.answers = CFG, list(answers)

        async def _narrative(self, prompt):
            return self.answers.pop(0)

    english = {**NARRATIVE, "presenting_problem": "Работа, deadlines, всё это… не могу больше."}
    assert has_latin(build_card(pick_facts(CFG, random.Random(1), TODAY), english))
    gen = Scripted([english, NARRATIVE])
    preset = asyncio.run(gen.generate(set(), random.Random(1), TODAY))
    assert preset.client_card.presenting_problem == NARRATIVE["presenting_problem"]
    # Still Latin on the retry: accepted rather than failing the request.
    preset = asyncio.run(Scripted([english, english]).generate(set(), random.Random(1), TODAY))
    assert "deadlines" in preset.client_card.presenting_problem
