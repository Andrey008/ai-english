"""Random client generator (EPIC-11 STORY-11-03, ADR-0019 §5).

The spike (poc/results/psych_findings.md) showed the LLM repeats itself
when it picks the facts (same birth date, surname, topic in 2 of 3 cards),
so everything that can be random is chosen here, in code, from a seedable
`random.Random`. The LLM writes only the narrative fields, given the facts.
"""
from __future__ import annotations

import json
import logging
import random
import re
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import ollama

from app.presets import CharacterPreset
from app.psychology.card import OPENNESS_LEVELS, ClientCard
from app.psychology.names import CITIES, FEMALE_FIRST, MALE_FIRST, PATRONYMICS, SURNAMES, feminine_surname

logger = logging.getLogger("ai_english.psychology")

# How each openness level shows — used in the card prompt here and in the
# live client prompt (prompts.py).
OPENNESS_RU = {
    "open": "открыт(а), охотно рассказывает, но сам(а) не видит глубинной причины",
    "guarded": "насторожен(а), сначала присматривается к консультанту, раскрывается постепенно",
    "closed": "закрыт(а) и недоверчив(а), отвечает коротко, многое приходится вытягивать",
    "avoiding": "много говорит, но уходит от главного в побочные темы",
    "testing": "проверяет консультанта: сомневается в методе, спорит, задаёт колкие вопросы",
}


# The LLM made every client "говорит быстро, сбивчиво" (5 of 5): vary it in code.
SPEECH_TEMPO = [
    "говорит медленно, с долгими паузами", "говорит размеренно и обстоятельно",
    "говорит быстро и сбивчиво", "говорит тихо и коротко", "говорит громко и эмоционально",
    "говорит сухо и по делу", "говорит много и с подробностями",
]


class ClientGenerationError(RuntimeError):
    pass


@dataclass(frozen=True)
class ClientFacts:
    first_name: str
    patronymic: str
    last_name: str
    gender: str
    birth_date: date
    birth_time: str
    birth_place: str
    topic: str
    openness: str
    voice: str
    tempo: str = "обычный темп"

    def age(self, today: date) -> int:
        b = self.birth_date
        return today.year - b.year - ((today.month, today.day) < (b.month, b.day))


def pick_facts(cfg: dict[str, Any], rng: random.Random, today: date,
               taken_names: set[str] = frozenset()) -> ClientFacts:
    """The random part of a client. `taken_names` ("Имя Фамилия") are
    avoided so two clients in the list never share a name."""
    voices = cfg.get("voices") or {}
    genders = [g for g in ("female", "male") if voices.get(g)] or ["female", "male"]
    gender = rng.choice(genders)
    for _ in range(50):
        first = rng.choice(FEMALE_FIRST if gender == "female" else MALE_FIRST)
        last = rng.choice(SURNAMES)
        if gender == "female":
            last = feminine_surname(last)
        if f"{first} {last}" not in taken_names:
            break
    male_p, female_p = PATRONYMICS[rng.choice(sorted(PATRONYMICS))]
    age_min, age_max = int(cfg.get("age_min", 22)), int(cfg.get("age_max", 62))
    latest = today.replace(year=today.year - age_min)
    earliest = today.replace(year=today.year - age_max - 1) + timedelta(days=1)
    birth = earliest + timedelta(days=rng.randrange((latest - earliest).days + 1))
    topics = cfg.get("topics") or ["конфликт с родителями"]
    openness = [o for o in (cfg.get("openness") or OPENNESS_LEVELS) if o in OPENNESS_RU] or ["guarded"]
    return ClientFacts(
        first_name=first,
        patronymic=male_p if gender == "male" else female_p,
        last_name=last,
        gender=gender,
        birth_date=birth,
        birth_time=f"{rng.randrange(24):02d}:{rng.randrange(60):02d}",
        birth_place=rng.choice(CITIES),
        topic=rng.choice(topics),
        openness=rng.choice(openness),
        voice=rng.choice(voices.get(gender) or [""]),
        tempo=rng.choice(SPEECH_TEMPO),
    )


CARD_PROMPT = """Придумай реалистичного клиента, который пришёл на консультацию к психологу.
Факты о нём уже заданы, их не меняй:
- {full_name}, {gender_ru}, {age} лет (родил{ending}ся {birth_date}, {birth_place})
- запрос, с которым пришёл: {topic}
- поведение на консультации: {openness}

Допиши остальное. Верни ТОЛЬКО JSON с этими полями, всё по-русски:
{{"occupation": "кем работает, конкретно",
"family": "семья: партнёр, дети, родители — живы ли, где живут, какие отношения",
"presenting_problem": "как клиент сам формулирует проблему, 2-3 предложения от первого лица",
"hidden_layer": "глубинная причина, которую клиент сам не осознаёт или не говорит сразу, 1-2 предложения",
"speech_style": "манера речи: темп, характерные словечки, как держится"}}
Пиши живо и конкретно, без шаблонов и без психологических терминов в речи клиента.
Только русские слова, без английских вставок. Манера речи — {tempo}."""

NARRATIVE_FIELDS = ("occupation", "family", "presenting_problem", "hidden_layer", "speech_style")


def card_prompt(facts: ClientFacts, today: date) -> str:
    female = facts.gender == "female"
    return CARD_PROMPT.format(
        full_name=f"{facts.last_name} {facts.first_name} {facts.patronymic}",
        gender_ru="женщина" if female else "мужчина",
        ending="а" if female else "",
        age=facts.age(today),
        birth_date=facts.birth_date.strftime("%d.%m.%Y"),
        birth_place=facts.birth_place,
        topic=facts.topic,
        openness=OPENNESS_RU[facts.openness],
        tempo=facts.tempo,
    )


def build_card(facts: ClientFacts, narrative: dict[str, Any]) -> ClientCard:
    """Facts + the LLM's fields; raises ValidationError on a bad answer."""
    fields = {k: str(narrative.get(k) or "").strip() for k in NARRATIVE_FIELDS}
    return ClientCard(
        first_name=facts.first_name, patronymic=facts.patronymic, last_name=facts.last_name,
        gender=facts.gender, birth_date=facts.birth_date, birth_time=facts.birth_time,
        birth_place=facts.birth_place, topic=facts.topic, openness=facts.openness, **fields,
    )


_LATIN_WORD = re.compile(r"[A-Za-z]{3,}")


def has_latin(card: ClientCard) -> bool:
    return any(_LATIN_WORD.search(getattr(card, f)) for f in NARRATIVE_FIELDS)


def client_preset(card: ClientCard, voice: str) -> CharacterPreset:
    return CharacterPreset(
        id=f"client_{uuid.uuid4().hex[:12]}",
        name=card.first_name,
        gender=card.gender,
        accent="ru_RU",
        role_description=f"Клиент психолога: {card.topic}.",
        tts_voice_id=voice,
        tts_engine="xtts",
        temperature=0.8,
        correction_style="off",
        memory_enabled=True,
        session_mode="client",
        client_card=card,
    )


class ClientGenerator:
    def __init__(self, config: dict[str, Any]):
        self._cfg = config.get("psychology") or {}
        self._model = config["llm"]["model"]
        self._keep_alive = str(config["llm"].get("keep_alive", "1h"))
        self._client = ollama.AsyncClient()

    async def _narrative(self, prompt: str) -> dict[str, Any]:
        resp = await self._client.chat(
            model=self._model, keep_alive=self._keep_alive,
            messages=[{"role": "user", "content": prompt}],
            stream=False, format="json", options={"temperature": 0.9},
        )
        return json.loads(resp["message"]["content"])

    async def generate(self, taken_names: set[str], rng: random.Random | None = None,
                       today: date | None = None) -> CharacterPreset:
        rng = rng or random.Random()
        today = today or date.today()
        facts = pick_facts(self._cfg, rng, today, taken_names)
        prompt = card_prompt(facts, today)
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                card = build_card(facts, await self._narrative(prompt))
                if attempt == 0 and has_latin(card):
                    raise ValueError("English words in the card")  # TTS would read them oddly
                logger.info("client_generated", extra={"topic": facts.topic, "openness": facts.openness,
                                                       "attempt": attempt + 1})
                return client_preset(card, facts.voice)
            except (ValueError, KeyError, TypeError) as exc:  # JSONDecodeError, ValidationError are ValueErrors
                last_error = exc
                logger.warning("client_generation_retry", extra={"attempt": attempt + 1, "error": str(exc)})
            except Exception as exc:  # noqa: BLE001 — Ollama down etc.
                raise ClientGenerationError(f"LLM unavailable: {exc}") from exc
        raise ClientGenerationError(f"could not generate a client card: {last_error}")
