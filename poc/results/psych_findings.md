# EPIC-11 spike: psychology mode in RU/UK (2026-11-20)

Scripts: `poc/psych_spike.py` (LLM client role), `poc/psych_tts_stt_spike.py`
(Piper RU/UK + whisper). Transcripts: `results/psych_transcripts/`, audio:
`results/psych_audio/`.

## Verdict: GO on the current stack (gemma2:27b + whisper large-v3-turbo + Piper)

No new models needed -> same RAM footprint as English mode. The menu-bar
switch is still wanted (separate config/DB/voices/STT language), but it is
NOT about swapping models in RAM for now.

## LLM (gemma2:27b) as client — 3 runs x 8 consultant turns
- Ukrainian is clean: 0 switches to Russian, even when the consultant says
  "сколько", "вообще". Stays a client (no consulting / jargon leak).
- Birth date given correctly from the card every time.
- First sentence: median ~1.65s (English 1:1 ~1.5s); FIRST turn 4.1-4.8s
  (cold prefill of the long system prompt) -> pre-warm the prompt while the
  card is shown to her.
- Problems found (fix in design, not blockers):
  1. Low card variety: 2 of 3 cards share birth date 1988-05-12, surname
     Петров, topic "конфлікт з батьками", same hidden layer. -> pick topic,
     gender, birth date, name, openness IN CODE (random), LLM only fills the
     narrative fields.
  2. Consistency slip: card age 38, client said "мені 35 років". -> put the
     code-computed age into the prompt explicitly; consider a fact check.
  3. Resistance barely visible: "закрита, недовірлива" opened up by turn 2.
     -> concrete behaviour rules per openness level (short answers, deflect,
     "не знаю", test the consultant) instead of an adjective.
  4. Sometimes 3 paragraphs -> hard sentence cap in code (like party cap).
- Card generation 15-20s -> spinner on "new client" (or generate the next
  client in the background after a session ends).

## TTS (Piper)
- ru_RU: irina (f), denis, dmitri, ruslan (m). uk_UA: ukrainian_tts with
  speakers lada, tetiana (f), mykyta (m); lada x_low is low quality, skip.
  -> 2 female / 4 male voices total; "random voice" picks from these.
- ~0.1-0.2s per sentence. uk_UA-ukrainian_tts needs LOWERCASE input
  (capital letters are missing phonemes and get dropped).
- Quality by ear: NOT yet judged — the user/wife must listen.

## STT (whisper large-v3-turbo), synthetic audio only
| clip | -l uk | -l ru | auto |
|---|---|---|---|
| pure RU | ok | ok | ok |
| pure UK | ok | ok | ok |
| UK + russisms | russisms ukrainianised ("вообще"->"общо") | WHOLE phrase translated to Russian | = uk |
| RU + "тобто" | garbled into UK | ok | ok |
- Forcing the wrong language is harmful (ru on UK speech rewrites it).
  -> use auto-detect per utterance (best of the three here).
- Risks left: auto on very short utterances ("угу", "так") may misdetect;
  synthetic voice != her real voice. Must re-check on real speech.

## 2026-11-23: Russian only; Russian TTS bake-off
- Decision: Russian only for the first release, Ukrainian deferred.
- Piper RU rejected by the user ("robotic").
- XTTS v2 (already in poc env), 58 built-in speakers speaking Russian, on
  MPS, model idle-alone: first sentence 1.3-1.7s synth (~4x realtime).
  Samples: `results/psych_audio/ru_bakeoff/xtts_*.wav` — awaiting listening.
  Not yet measured: TTS under contention with gemma2 generating, XTTS
  streaming mode (`inference_stream`) first-chunk latency, RAM (+~2GB).
- Silero v4_ru NOT run: torch.hub `trust_repo` executes code from GitHub;
  the auto-mode classifier blocked it -> needs the user's explicit OK.
