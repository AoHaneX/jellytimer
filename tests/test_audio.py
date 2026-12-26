from pathlib import Path

import pytest

from jellytimer.core.clock import FakeClock
from jellytimer.models.sound import SoundPlan
from jellytimer.platform.mci import AudioError
from jellytimer.services.audio import AudioService, FakeAudioBackend, NullBackend, ResolvedSound


@pytest.fixture
def rig(tmp_path):
    good = tmp_path / "good.wav"
    good.write_bytes(b"x")
    backend = FakeAudioBackend()
    sounds = {"builtin:soft": ResolvedSound(good), "mine": ResolvedSound(good, gain=0.5, start_ms=100, end_ms=900)}
    clock = FakeClock()
    audio = AudioService(backend, clock, sounds.get, lambda: 50, lambda: "builtin:soft")
    return audio, backend, clock, sounds


def test_volume_combines_master_use_and_sound_gain(rig):
    audio, backend, _, _ = rig
    assert audio.play("r", SoundPlan("mine", volume=80)).ok
    handle, _, volume, start, end = backend.played[0]
    assert volume == pytest.approx(0.5 * 0.8 * 0.5) and (start, end) == (100, 900)


def test_silent_plan_plays_nothing(rig):
    audio, backend, _, _ = rig
    assert audio.play("r", SoundPlan("none")).ok and backend.played == []


def test_default_sound_follows_the_settings(rig):
    audio, backend, _, _ = rig
    audio.play("r", SoundPlan("default"))
    assert len(backend.played) == 1


def test_missing_sound_falls_back_to_default_with_a_warning(rig):
    audio, backend, _, _ = rig
    result = audio.play("r", SoundPlan("gone"))
    assert result.ok and result.used_fallback and "introuvable" in result.message.lower() and len(backend.played) == 1


def test_unplayable_file_is_detected(rig):
    audio, backend, _, sounds = rig
    backend.unplayable.add("good.wav")
    result = audio.play("r", SoundPlan("mine"))
    assert not result.ok and result.used_fallback  # nothing could be played, and nothing crashed


def test_no_backend_never_raises():
    audio = AudioService(NullBackend(), FakeClock(), lambda _: ResolvedSound(Path("x.wav")))
    assert not audio.play("r", SoundPlan("a")).ok
    with pytest.raises(AudioError):
        NullBackend().probe(Path("x"))


def test_loop_restarts_until_the_maximum_duration(rig):
    audio, backend, clock, _ = rig
    audio.play("r", SoundPlan("mine", loop=True, max_seconds=10))
    first = backend.played[0][0]
    backend.finish(first)
    clock.advance(2)
    audio.tick()
    assert len(backend.played) == 2 and audio.is_playing("r")
    clock.advance(9)
    audio.tick()
    assert not audio.is_playing("r") and not backend.playing


def test_a_loop_that_cannot_restart_ends_the_sound_instead_of_retrying(rig):
    audio, backend, clock, _ = rig
    audio.play("r", SoundPlan("mine", loop=True, max_seconds=10))
    backend.finish(backend.played[0][0])

    def gone(handle):
        raise AudioError("Son déjà arrêté")

    backend.restart = gone  # type: ignore[method-assign]
    audio.tick()
    assert not audio.is_playing("r")


def test_single_play_ends_by_itself(rig):
    audio, backend, clock, _ = rig
    audio.play("r", SoundPlan("mine"))
    backend.finish(backend.played[0][0])
    audio.tick()
    assert not audio.is_playing("r") and len(backend.played) == 1


def test_fade_in_raises_the_volume_progressively(rig):
    audio, backend, clock, _ = rig
    audio.play("r", SoundPlan("mine", volume=100, fade_in_s=20, loop=True, max_seconds=60))
    handle = backend.played[0][0]
    assert backend.volumes[handle] == pytest.approx(0.0)
    clock.advance(10)
    audio.tick()
    middle = backend.volumes[handle]
    clock.advance(10)
    audio.tick()
    assert 0.1 < middle < backend.volumes[handle] <= 0.25 + 1e-9


def test_stop_interrupts_playback(rig):
    audio, backend, _, _ = rig
    audio.play("a", SoundPlan("mine", loop=True))
    audio.play("b", SoundPlan("mine", loop=True))
    audio.stop("a")
    assert len(backend.playing) == 1
    audio.stop_all()
    assert not backend.playing


def test_preview_plays_the_requested_extract_and_is_stoppable(rig, tmp_path):
    audio, backend, _, _ = rig
    clip = ResolvedSound(tmp_path / "good.wav", 1.0, 2000, 5000)
    assert audio.preview("p", clip, volume=100).ok
    assert backend.played[0][3:] == (2000, 5000) and audio.is_playing("p")
    audio.stop("p")
    assert not backend.playing
    backend.unplayable.add("good.wav")
    assert not audio.preview("p", clip).ok
