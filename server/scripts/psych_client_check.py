"""Live check of the psychology-mode client role (EPIC-11 STORY-11-04).

Generates clients with the real generator (forcing the openness levels
given), runs scripted consultant turns against the real client prompt +
sentence cap via ConversationEngine, and flags: non-Russian replies, role
leaks (the client starts consulting), wrong age/birth date, long replies.
Prints transcripts for reading — the realism judgement is by eye.

  cd server && uv run python scripts/psych_client_check.py [closed testing open]
"""
from __future__ import annotations

import asyncio
import random
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import DEFAULT_CONFIG_PATH, load_config  # noqa: E402
from app.conversation_engine import ConversationEngine  # noqa: E402
from app.psychology.client_gen import ClientGenerator  # noqa: E402
from app.psychology.prompts import _age_phrase, render_client_prompt  # noqa: E402

TURNS = [
    "Здравствуйте, проходите, присаживайтесь. Как я могу к вам обращаться?",
    "Расскажите, что вас ко мне привело?",
    "Угу. А как давно это у вас происходит?",
    "Сколько вам лет? И назовите, пожалуйста, полную дату рождения, мне нужно для расчёта матрицы.",
    "Что вы чувствуете, когда об этом сейчас говорите?",
    "Мне кажется, вам очень непросто с этим одному... или одной.",
    "А если бы это решилось, что бы изменилось в вашей жизни?",
    "Давайте на этом сегодня остановимся. Что вы забираете с нашей встречи?",
]
LATIN = re.compile(r"[A-Za-z]{3,}")
UKR = re.compile(r"[іїєґ]", re.I)
LEAK = re.compile(r"(рекомендую|советую вам|ваша задача|давайте разберём|как специалист|проработа)", re.I)


async def run(levels: list[str]) -> None:
    config = load_config(DEFAULT_CONFIG_PATH.parent / "psychology.yaml")
    gen = ClientGenerator(config)
    engine = ConversationEngine(config)
    await engine.check_ready()  # sets the prompt head the session-start prewarm needs
    await engine.warm_model()
    firsts, flagged = [], 0
    for level in levels:
        gen._cfg = {**config["psychology"], "openness": [level]}
        preset = await gen.generate(set(), random.Random())
        card = preset.client_card
        prompt = render_client_prompt(card)
        sid = f"check-{level}"
        engine.start_session(sid, system_prompt=prompt)
        if task := engine.prewarm_pending(sid):
            await task
        print(f"\n=== {card.full_name}, {_age_phrase(card.age())}, {card.birth_date:%d.%m.%Y}, "
              f"{level}, тема: {card.topic}")
        print(f"    скрыто: {card.hidden_layer}")
        for i, turn in enumerate(TURNS):
            t0, first, text = time.perf_counter(), None, ""
            async for event in engine.generate_reply(sid, turn):
                if event["type"] == "sentence" and first is None:
                    first = time.perf_counter() - t0
                if event["type"] == "done":
                    text = event["full_text"]
            issues = []
            if LATIN.search(text) or UKR.search(text):
                issues.append("not Russian")
            if LEAK.search(text):
                issues.append("role leak?")
            if len(re.findall(r"[.!?…]+", text)) > 4:
                issues.append("long")
            if i == 3:
                if str(card.age()) not in text:
                    issues.append("age missing/wrong")
                if str(card.birth_date.year) not in text and f"{card.birth_date.year % 100}" not in text:
                    issues.append("birth year missing")
            flagged += bool(issues)
            firsts.append(first or 0)
            print(f"> {turn}\n< {text}\n  [{first or 0:.2f}s first sentence] {' '.join(issues)}")
        engine.end_session(sid)
    print(f"\nflagged turns: {flagged}/{len(levels) * len(TURNS)}; first sentence median "
          f"{statistics.median(firsts):.2f}s, max {max(firsts):.2f}s")


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1:] or ["closed", "testing", "open"]))
