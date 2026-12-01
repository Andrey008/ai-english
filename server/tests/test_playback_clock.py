import asyncio
import time

from app.ws_session import PLAYBACK_TAIL_MARGIN_S, PCM_BYTES_PER_SECOND, PlaybackClock


def test_waits_for_audio_duration_plus_margin():
    clock = PlaybackClock()
    clock.add(PCM_BYTES_PER_SECOND // 5)  # 0.2s
    clock.add(PCM_BYTES_PER_SECOND // 5)  # back-to-back: 0.4s total
    started = time.monotonic()
    asyncio.run(clock.wait_drained())
    elapsed = time.monotonic() - started
    assert 0.4 + PLAYBACK_TAIL_MARGIN_S - 0.05 <= elapsed < 0.4 + PLAYBACK_TAIL_MARGIN_S + 0.2


def test_empty_clock_returns_immediately():
    started = time.monotonic()
    asyncio.run(PlaybackClock().wait_drained())
    assert time.monotonic() - started < 0.05


def test_records_gap_when_audio_arrives_after_playback_ran_out():
    clock = PlaybackClock()
    clock.begin_reply()
    clock.add(PCM_BYTES_PER_SECOND // 10)  # 0.1s, the first chunk never counts
    time.sleep(0.3)  # the phone runs dry ~0.2s before the next chunk
    clock.add(PCM_BYTES_PER_SECOND // 10)
    clock.add(PCM_BYTES_PER_SECOND // 10)  # back-to-back: no gap
    assert len(clock.gaps) == 1 and 0.15 <= clock.gaps[0] <= 0.35
    clock.begin_reply()
    assert clock.gaps == []
