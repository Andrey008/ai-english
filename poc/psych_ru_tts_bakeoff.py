"""EPIC-11: Russian TTS bake-off (Piper RU rejected as robotic). Same client
lines through XTTS v2 built-in speakers; timings printed, wavs in
results/psych_audio/ru_bakeoff/ for listening.

Silero is NOT here: it loads via torch.hub with trust_repo (runs code from
GitHub) — needs the user's explicit OK first."""
import os
import time
from pathlib import Path

os.environ.setdefault("COQUI_TOS_AGREED", "1")
import soundfile as sf  # noqa: E402
import torch  # noqa: E402

OUT = Path(__file__).parent / "results/psych_audio/ru_bakeoff"
LINES = [
    "Здравствуйте. Честно говоря, я даже не знаю, с чего начать.",
    "Мама звонит мне каждый день и спрашивает, почему я до сих пор не вышла замуж. Я уже устала оправдываться.",
    "Ну... наверное, я просто боюсь, что она разочаруется во мне.",
]
SPEAKERS = ["Ana Florence", "Daisy Studious", "Sofia Hellen", "Tammie Ema",
            "Damien Black", "Viktor Eka", "Andrew Chipper"]


def main() -> None:
    from TTS.api import TTS
    OUT.mkdir(parents=True, exist_ok=True)
    tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
    dev = "cpu"
    if torch.backends.mps.is_available():
        try:
            tts.to("mps")
            tts.tts(text="Проверка.", speaker=SPEAKERS[0], language="ru")
            dev = "mps"
        except Exception as e:  # noqa: BLE001
            print("mps failed, using cpu:", e)
            tts.to("cpu")
    print("xtts device", dev, "| built-in speakers:", len(tts.speakers))
    for spk in SPEAKERS:
        t0 = time.perf_counter()
        wav = tts.tts(text=LINES[0], speaker=spk, language="ru")
        first = time.perf_counter() - t0
        parts = [wav] + [tts.tts(text=line, speaker=spk, language="ru") for line in LINES[1:]]
        full = [s for p in parts for s in p]
        sf.write(OUT / f"xtts_{spk.replace(' ', '_')}.wav", full, 24000)
        print(f"xtts {spk:15s}: first sentence {first:.2f}s for {len(wav)/24000:.1f}s of audio")


if __name__ == "__main__":
    main()
