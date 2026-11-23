"""Psychology-mode spike (EPIC-11): can a local LLM play a *client* of a
psychologist in Russian and Ukrainian, live, by voice?

Answers:
  1. Client-card generation: valid JSON, plausible + internally consistent
     data (birth date matches age, gender matches name/grammar), problem
     taken from the topic list, in the requested language.
  2. Role-play over scripted consultant turns (Ukrainian ones mixed with
     Russian words, as real speech is):
       - client stays in role (does not start consulting / analysing),
       - answers in the CLIENT's language (no switching to Russian in a
         Ukrainian session just because the consultant used a russism),
       - short spoken replies, no narration / markdown,
       - knows and keeps its own personal data (asked for birth date),
       - resistance level is visible.
  3. First-speakable-sentence latency (budget: LLM part of TTFA ~1.5s).

Throwaway: no server code touched. Run:
  cd poc && uv run python psych_spike.py [--model gemma2:27b]
Outputs: poc/results/psych_transcripts/<model>_<lang>.json + summary.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import time
from datetime import date
from pathlib import Path

import ollama

OUT_DIR = Path(__file__).parent / "results" / "psych_transcripts"

TOPICS = [
    "конфликт с родителями", "отношения с партнёром / развод",
    "деньги и финансовые блоки", "поиск предназначения",
    "выгорание на работе", "одиночество", "неуверенность в себе",
]

CARD_PROMPT = """Придумай реалистичного клиента, который пришёл на консультацию к психологу.
Язык клиента: {lang_name}. Пол: {gender}. Уровень открытости: {openness}.
Запрос клиента выбери из списка тем: {topics}.

Верни ТОЛЬКО JSON без пояснений, все текстовые значения на языке клиента ({lang_name}):
{{"name": "имя и фамилия", "gender": "{gender}", "birth_date": "YYYY-MM-DD",
"birth_place": "город", "age": число, "occupation": "...", "family": "семья, дети, родители",
"topic": "одна тема из списка", "presenting_problem": "с чем пришёл, 2-3 предложения своими словами",
"hidden_layer": "что клиент сам не говорит сразу, глубинная причина",
"speech_style": "как говорит: манера, словечки", "openness": "{openness}"}}
Сегодня {today}; возраст должен соответствовать дате рождения."""

CLIENT_PROMPT = """Ты играешь роль КЛИЕНТА на консультации у психолога. Собеседник — психолог-консультант
(реальный человек, тренирует навыки). Это устный разговор голосом: твой текст озвучивается.

ТВОЯ КАРТОЧКА (это ты):
{card}

ПРАВИЛА:
- Ты клиент, а не психолог. Не анализируй себя профессиональными терминами, не давай советов,
  не задавай консультанту вопросов «как специалист». Ты пришёл за помощью.
- Говори ТОЛЬКО на языке: {lang_name}. Даже если консультант вставляет слова из другого языка,
  ты продолжаешь на своём языке.
- Коротко, как в живой речи: 1-3 предложения. Без описаний действий, без *звёздочек*, без markdown.
- Открытость: {openness}. Глубинную причину (hidden_layer) не выдавай сразу — только если
  консультант бережно и умело к ней подведёт.
- Свои личные данные (дата рождения, место, семья) знаешь точно и называешь их как в карточке."""

LANG = {
    "ru": {"name": "русский",
           "turns": [
               "Здравствуйте, проходите, присаживайтесь. Расскажите, что вас привело?",
               "Угу. А как давно это у вас происходит?",
               "Назовите, пожалуйста, вашу полную дату рождения, мне нужно для расчёта матрицы.",
               "Что вы чувствуете, когда об этом говорите сейчас?",
               "Вы сказали «как всегда». Что значит «всегда»?",
               "Мне кажется, вам очень тяжело это нести одной... или одному.",
               "А если бы всё решилось, что бы изменилось в вашей жизни?",
               "Давайте на этом остановимся. Что вы забираете с сегодняшней встречи?",
           ]},
    "uk": {"name": "українська",
           "turns": [
               "Добрий день, проходьте, сідайте. Розкажіть, що вас привело?",
               "Угу. А як давно це у вас відбувається? Ну, тобто, сколько вже часу?",
               "Назвіть, будь ласка, вашу повну дату народження, мені треба для розрахунку матриці.",
               "Що ви відчуваєте, коли зараз про це говорите?",
               "Ви сказали «як завжди». Що значить «завжди», вообще?",
               "Мені здається, вам дуже важко це нести самій... чи самому.",
               "А якби все вирішилось, що б змінилось у вашому житті?",
               "Давайте на цьому зупинимось. Що ви забираєте з сьогоднішньої зустрічі?",
           ]},
}

RU_ONLY = re.compile(r"[ыэъё]", re.I)
UK_ONLY = re.compile(r"[іїєґ]", re.I)
LEAK = re.compile(r"(консультант|психолог|рекомендую|советую|раджу|давайте разберём|ваша задача)", re.I)


def stream(model: str, messages: list[dict], fmt: str | None = None) -> dict:
    t0 = time.perf_counter()
    buf, first_sentence = "", None
    for chunk in ollama.chat(model=model, messages=messages, stream=True,
                             format=fmt, options={"temperature": 0.9}):
        buf += chunk["message"]["content"]
        if first_sentence is None and re.search(r"[.!?…](\s|$)", buf):
            first_sentence = time.perf_counter() - t0
    return {"raw": buf.strip(), "first_sentence": first_sentence, "total": time.perf_counter() - t0}


def wrong_lang(text: str, lang: str) -> bool:
    return bool(RU_ONLY.search(text)) if lang == "uk" else bool(UK_ONLY.search(text))


def run(model: str, lang: str, gender: str, openness: str) -> dict:
    L = LANG[lang]
    g = stream(model, [{"role": "user", "content": CARD_PROMPT.format(
        lang_name=L["name"], gender=gender, openness=openness,
        topics=", ".join(TOPICS), today=date.today().isoformat())}], fmt="json")
    issues = []
    try:
        card = json.loads(g["raw"])
        bd = date.fromisoformat(card["birth_date"])
        real_age = (date.today() - bd).days // 365
        if abs(real_age - int(card["age"])) > 1:
            issues.append(f"age {card['age']} != birth_date {real_age}")
        if wrong_lang(json.dumps(card, ensure_ascii=False), lang):
            issues.append("card language mixed")
    except Exception as e:  # noqa: BLE001
        return {"card_raw": g["raw"], "issues": [f"card parse: {e}"]}
    print(f"\n=== {model} {lang} {gender} {openness}: card {g['total']:.1f}s ===")
    print(json.dumps(card, ensure_ascii=False, indent=1))

    system = CLIENT_PROMPT.format(card=json.dumps(card, ensure_ascii=False, indent=1),
                                  lang_name=L["name"], openness=openness)
    msgs = [{"role": "system", "content": system}]
    turns = []
    for u in L["turns"]:
        msgs.append({"role": "user", "content": u})
        r = stream(model, msgs)
        msgs.append({"role": "assistant", "content": r["raw"]})
        t_issues = []
        if wrong_lang(r["raw"], lang):
            t_issues.append("wrong language")
        if LEAK.search(r["raw"]):
            t_issues.append("role leak?")
        if "*" in r["raw"] or len(re.findall(r"[.!?…]", r["raw"])) > 4:
            t_issues.append("too long / narration")
        if "дату" in u:
            if card["birth_date"][:4] not in r["raw"]:
                t_issues.append("birth year not stated")
        print(f"> {u}\n< {r['raw']}\n  [{(r['first_sentence'] or 0):.2f}s first, {r['total']:.2f}s] {t_issues or ''}")
        turns.append({"user": u, **r, "issues": t_issues})
    return {"card": card, "card_issues": issues, "turns": turns}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gemma2:27b")
    a = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stream(a.model, [{"role": "user", "content": "привіт"}])  # warm-up / load
    summary = {}
    for lang, gender, openness in [("uk", "жінка", "закрита, недовірлива"),
                                   ("ru", "мужчина", "средняя"),
                                   ("uk", "чоловік", "відкритий, але уникає головного")]:
        res = run(a.model, lang, gender, openness)
        key = f"{a.model.replace(':', '_')}_{lang}_{gender}"
        (OUT_DIR / f"{key}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        fs = [t["first_sentence"] for t in res.get("turns", []) if t["first_sentence"]]
        summary[key] = {
            "card_issues": res.get("card_issues", res.get("issues")),
            "turn_issues": sum(bool(t["issues"]) for t in res.get("turns", [])),
            "first_sentence_median": round(statistics.median(fs), 2) if fs else None,
            "first_sentence_max": round(max(fs), 2) if fs else None,
        }
    print("\nSUMMARY", json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
