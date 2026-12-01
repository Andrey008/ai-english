"""EPIC-11 STORY-11-04: client prompt, reply cap, Russian memory/wrap-up."""
from __future__ import annotations

import asyncio
import random
from datetime import date

from app.character_memory import CharacterMemoryService
from app.conversation_engine import ConversationEngine
from app.psychology.client_gen import build_card, client_preset, pick_facts
from app.psychology.prompts import OPENNESS_RULES, _age_phrase, render_client_prompt
from app.ws_session import compose_system_prompt
from tests.test_psych_clients import CFG, NARRATIVE, TODAY


def card(seed=3):
    return build_card(pick_facts(CFG, random.Random(seed), TODAY), NARRATIVE)


def test_age_phrase():
    assert [_age_phrase(n) for n in (21, 22, 25, 31, 34, 38, 41, 44, 111, 112)] == [
        "21 год", "22 года", "25 лет", "31 год", "34 года", "38 лет", "41 год", "44 года", "111 лет", "112 лет"]


def test_client_prompt_has_the_facts_and_behaviour():
    c = card()
    prompt = render_client_prompt(c, today=TODAY)
    assert _age_phrase(c.age(TODAY)) in prompt
    assert c.birth_date.strftime("%d.%m.%Y") in prompt and c.birth_place in prompt
    assert c.hidden_layer in prompt and OPENNESS_RULES[c.openness] in prompt
    assert "ПРОШЛЫХ ВСТРЕЧАХ" not in prompt
    assert "ПРОШЛЫХ ВСТРЕЧАХ" in render_client_prompt(c, "Говорили о маме.", today=TODAY)


def test_compose_uses_the_client_template_without_english_addenda():
    preset = client_preset(card(), "Sofia Hellen")
    prompt = compose_system_prompt(preset, None, "B1", "Говорили о маме.")
    assert prompt.startswith("Ты — ")
    assert "English" not in prompt and "Говорили о маме." in prompt


class FakeOllama:
    def __init__(self, text):
        self.text, self.calls = text, []

    async def chat(self, model, messages, stream=False, think=None, options=None, keep_alive=None):
        self.calls.append(messages[-1]["content"])
        if stream:
            return self._stream()
        return {"message": {"content": "Мама и границы\n\nзаметки"}}

    async def _stream(self):
        for word in self.text.split(" "):
            yield {"message": {"content": word + " "}}


def run_reply(engine, text="здравствуйте"):
    async def go():
        engine.start_session("s", system_prompt="P")
        out = [e async for e in engine.generate_reply("s", text)]
        return out, engine._histories["s"]
    return asyncio.run(go())


def test_reply_is_capped_and_history_matches_what_was_said():
    engine = ConversationEngine({"llm": {"model": "m", "max_reply_sentences": 2, "reply_prewarm": False}})
    engine._client = FakeOllama("Раз. Два. Три. Четыре.")
    events, history = run_reply(engine)
    assert [e["text"] for e in events if e["type"] == "sentence"] == ["Раз.", "Два."]
    assert events[-1] == {"type": "done", "full_text": "Раз. Два."}
    assert history[-1] == {"role": "assistant", "content": "Раз. Два."}


def test_no_cap_by_default():
    engine = ConversationEngine({"llm": {"model": "m", "reply_prewarm": False}})
    engine._client = FakeOllama("Раз. Два. Три. Четыре.")
    events, _ = run_reply(engine)
    assert len([e for e in events if e["type"] == "sentence"]) == 4


def test_wrap_up_prompt_follows_the_mode():
    for mode, marker in (("psychology", "консультация закончилась"), ("english", "conversation is over")):
        engine = ConversationEngine({"mode": mode, "llm": {"model": "m"}})
        engine._client = fake = FakeOllama("")
        asyncio.run(engine.wrap_up("s", [{"role": "system", "content": "P"}], with_notes=False))
        assert marker in fake.calls[-1]


class FakeDb:
    def __init__(self):
        self.saved = None

    async def get_transcript(self, session_id, since=None):
        return [{"role": "user", "text": "Что вас привело?"}, {"role": "assistant", "text": "Мама."}]

    async def get_character_memory(self, character_id):
        return None

    async def upsert_character_memory(self, character_id, summary):
        self.saved = summary


def test_client_memory_uses_the_russian_client_template():
    for mode, marker in (("psychology", "встречах с психологом"), ("english", "ongoing relationship")):
        service = CharacterMemoryService({"mode": mode, "llm": {"model": "m"}}, FakeDb())
        service._client = fake = FakeOllama("")
        asyncio.run(service.update_after_session("s", "c", "Анна"))
        assert marker in fake.calls[-1]


def test_split_early_yields_a_clause_and_keeps_history_whole():
    engine = ConversationEngine({"llm": {"model": "m", "max_reply_sentences": 2, "reply_prewarm": False}})
    engine._client = FakeOllama("Hi. When I was a kid in Kyiv, we built rafts every summer. Bye. Extra.")

    async def go():
        engine.start_session("s", system_prompt="P")
        return [e async for e in engine.generate_reply("s", "x", split_early=lambda: True)]
    events = asyncio.run(go())
    texts = [e["text"] for e in events if e["type"] == "sentence"]
    # the clause doesn't count towards the 2-sentence cap
    assert texts == ["Hi.", "When I was a kid in Kyiv,", "we built rafts every summer."]
    assert events[1].get("clause") and not events[2].get("clause")
    assert events[-1]["full_text"] == "Hi. When I was a kid in Kyiv, we built rafts every summer."


def test_early_clause_needs_enough_words():
    from app.conversation_engine import early_clause
    assert early_clause("Well, I think ") is None
    assert early_clause("Well, I think that it works, ") == len("Well, I think that it works, ")
