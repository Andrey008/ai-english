"""End-to-end check of psychology mode against a running server (EPIC-11).

POST /clients -> WS session with that client -> consultant turns spoken
by a Piper Russian voice (real STT -> LLM -> XTTS) -> session_end ->
the card unlocks and the transcript is readable. Turn latency comes from
the server's `ws_turn_timing` log lines. To exercise the soft end
quickly, start the server with a short session, e.g.
  AI_ENGLISH__PSYCHOLOGY__SESSION_MINUTES=1.5 AI_ENGLISH__PSYCHOLOGY__WRAP_UP_MINUTES=1

  uv run python scripts/psych_e2e_check.py --base http://127.0.0.1:8001 [--at 0 35 95]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
import wave
from pathlib import Path

import httpx
import numpy as np
import torch
import torchaudio.functional as F
import websockets
from _auth import auth_headers
from piper.voice import PiperVoice

ROOT = Path(__file__).resolve().parent.parent.parent
VOICE = ROOT / "poc" / "voices" / "ru_RU-denis-medium.onnx"
OUT_DIR = Path(__file__).resolve().parent / "ws_test_output" / "psych"
RATE = 16000
CHUNK_MS = 100
TURNS = [
    "Здравствуйте, проходите, присаживайтесь. Расскажите, что вас ко мне привело?",
    "Понимаю. А что вы чувствуете, когда об этом говорите?",
    "Спасибо, что поделились. Как вы сейчас себя чувствуете?",
]


def speak(voice: PiperVoice, text: str) -> bytes:
    parts = [(c.audio_int16_bytes, c.sample_rate) for c in voice.synthesize(text)]
    pcm = b"".join(p for p, _ in parts)
    x = torch.from_numpy(np.frombuffer(pcm, dtype=np.int16).astype(np.float32))
    y = F.resample(x, parts[0][1], RATE)
    return y.round().clamp(-32768, 32767).to(torch.int16).numpy().tobytes()


async def main(base: str, at: list[float], client_id: str | None = None, turns: list[str] = TURNS) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    voice = PiperVoice.load(str(VOICE))
    async with httpx.AsyncClient(base_url=base, headers=auth_headers(), timeout=120) as http:
        t = time.perf_counter()
        if client_id:  # a follow-up session with an existing client (series)
            client = (await http.get(f"/clients/{client_id}")).raise_for_status().json()
        else:
            client = (await http.post("/clients")).raise_for_status().json()
            print(f"client in {time.perf_counter() - t:.1f}s: {client}")
            assert "card" not in client, "card must stay hidden before the first session"

        url = base.replace("http", "ws") + "/ws/session"
        session_id, replies, state = None, [], asyncio.Event()
        audio = bytearray()
        async with websockets.connect(url, max_size=None, additional_headers=auth_headers()) as ws:
            await ws.send(json.dumps({"type": "session_start", "proto_version": 1, "character_id": client["id"]}))
            t0 = time.monotonic()

            async def reader():
                nonlocal session_id
                async for raw in ws:
                    if isinstance(raw, bytes):
                        audio.extend(raw)
                        continue
                    ev = json.loads(raw)
                    if ev["type"] == "session_ready":
                        session_id = ev["session_id"]
                        print("ready:", ev.get("consultation"))
                    elif ev["type"] == "session_state" and ev["state"] == "listening":
                        state.set()
                    elif ev["type"] in ("transcript_final", "consultation_time", "error"):
                        print(f"  [{ev['type']}] {ev}")
                    elif ev["type"] == "response_text_chunk":
                        replies.append(ev["text"])
                        print(f"  < {ev['text']}")
                    elif ev["type"] == "session_ended":
                        return

            read_task = asyncio.create_task(reader())
            await asyncio.wait_for(state.wait(), 120)
            silence = b"\x00\x00" * int(RATE * 0.1)
            for i, text in enumerate(turns):
                wait = (at[i] if i < len(at) else 0) - (time.monotonic() - t0)
                while wait > 0:  # keep the mic stream alive like a phone does
                    await ws.send(silence)
                    await asyncio.sleep(0.1)
                    wait -= 0.1
                print(f"> [{time.monotonic() - t0:.0f}s] {text}")
                state.clear()
                pcm = speak(voice, text) + b"\x00\x00" * int(RATE * 1.5)
                step = int(RATE * CHUNK_MS / 1000) * 2
                for j in range(0, len(pcm), step):
                    await ws.send(pcm[j:j + step])
                    await asyncio.sleep(CHUNK_MS / 1000)
                while not state.is_set():
                    await ws.send(silence)
                    await asyncio.sleep(0.1)
            await ws.send(json.dumps({"type": "session_end"}))
            await asyncio.wait_for(read_task, 60)

        with wave.open(str(OUT_DIR / "client_reply.wav"), "wb") as wf:
            wf.setnchannels(1), wf.setsampwidth(2), wf.setframerate(RATE)
            wf.writeframes(bytes(audio))
        print(f"client audio: {len(audio) / 2 / RATE:.1f}s -> {OUT_DIR / 'client_reply.wav'}")

        view = (await http.get(f"/clients/{client['id']}")).raise_for_status().json()
        print("after session: unlocked =", view["unlocked"], "| sessions =", view["sessions"])
        assert view["unlocked"] and "hidden_layer" in view["card"]
        conv = (await http.get(f"/conversations/{session_id}")).raise_for_status().json()
        print("transcript turns:", len(conv["transcript"]))
        for turn in conv["transcript"]:
            print(f"  {turn['role']}: {turn['text']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8001")
    ap.add_argument("--at", type=float, nargs="*", default=[0, 35, 95],
                    help="seconds after session start to begin each consultant turn")
    ap.add_argument("--client", help="existing client id: a follow-up session")
    a = ap.parse_args()
    follow_up = ["Здравствуйте, рад вас снова видеть. Как вы прожили эту неделю после нашей встречи?",
                 "Что вам вспоминалось из того, о чём мы говорили в прошлый раз?"]
    asyncio.run(main(a.base, a.at, a.client, follow_up if a.client else TURNS))
