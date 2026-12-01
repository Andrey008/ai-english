from datetime import datetime, timedelta, timezone

from app.psychology.timer import OVER_HINT, ConsultationTimer

T0 = datetime(2026, 11, 23, 10, 0, tzinfo=timezone.utc)


def at(minutes):
    return T0 + timedelta(minutes=minutes)


def test_phases_and_hints_once_each():
    timer = ConsultationTimer({"session_minutes": 45, "wrap_up_minutes": 5}, started_at=T0)
    assert timer.phase(at(10)) == "running" and timer.take_hint(at(10)) is None
    hint = timer.take_hint(at(41))
    assert "около 4 минут" in hint
    assert timer.take_hint(at(42)) is None
    assert timer.take_hint(at(46)) == OVER_HINT
    assert timer.take_hint(at(50)) is None
    assert timer.status(at(46)) == {"limit_s": 2700, "elapsed_s": 2760, "remaining_s": 0, "phase": "over"}


def test_jump_past_wrap_up_gives_only_the_goodbye():
    timer = ConsultationTimer({"session_minutes": 2, "wrap_up_minutes": 1}, started_at=T0)
    assert timer.take_hint(at(3)) == OVER_HINT
    assert timer.take_hint(at(4)) is None
