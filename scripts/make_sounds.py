"""Generate the bundled notification sounds (pure Python, no dependency, deterministic).

Run:  python scripts/make_sounds.py
The sounds are original, generated from sine and noise formulas: released under CC0 1.0 (see ASSETS.md).
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

RATE = 44100
OUT = Path(__file__).resolve().parents[1] / "src" / "jellytimer" / "assets" / "sounds"


def silence(seconds: float) -> list[float]:
    return [0.0] * int(RATE * seconds)


def mix(into: list[float], samples: list[float], at: float, gain: float = 1.0) -> None:
    start = int(at * RATE)
    if start + len(samples) > len(into):
        into.extend([0.0] * (start + len(samples) - len(into)))
    for i, value in enumerate(samples):
        into[start + i] += value * gain


def tone(
    freq: float,
    seconds: float,
    decay: float,
    attack: float = 0.01,
    partials: tuple[tuple[float, float], ...] = ((1, 1),),
) -> list[float]:
    count = int(RATE * seconds)
    out = []
    for i in range(count):
        t = i / RATE
        envelope = min(1.0, t / attack) * math.exp(-t * decay)
        out.append(envelope * sum(a * math.sin(2 * math.pi * freq * ratio * t) for ratio, a in partials))
    return out


def save(name: str, samples: list[float]) -> None:
    peak = max(abs(s) for s in samples) or 1.0
    fade = int(0.01 * RATE)
    for i in range(fade):  # avoid clicks at both ends
        samples[i] *= i / fade
        samples[-1 - i] *= i / fade
    OUT.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s / peak * 0.8)) * 32767)) for s in samples))


def soft() -> list[float]:
    out = silence(1.8)
    mix(out, tone(659.25, 1.2, 3.0, 0.02), 0.0)
    mix(out, tone(880.0, 1.4, 2.6, 0.02), 0.28, 0.9)
    return out


def bell() -> list[float]:
    partials = ((1.0, 1.0), (2.76, 0.6), (5.4, 0.35), (8.93, 0.2))
    return tone(587.33, 3.2, 1.5, 0.003, partials)


def aquatic() -> list[float]:
    rng = random.Random(7)
    out = silence(2.8)
    for at in (0.0, 0.35, 0.62, 1.1, 1.45, 1.9):
        start, end, length = rng.uniform(280, 420), rng.uniform(800, 1200), 0.12
        phase, samples = 0.0, []
        for i in range(int(RATE * length)):
            t = i / RATE
            freq = start + (end - start) * (t / length)
            phase += 2 * math.pi * freq / RATE
            samples.append(math.sin(phase) * math.exp(-t * 16) * min(1.0, t / 0.004))
        mix(out, samples, at, rng.uniform(0.6, 1.0))
    mix(out, tone(196.0, 2.8, 1.2, 0.2), 0.0, 0.25)
    return out


def sunrise() -> list[float]:
    out = silence(4.5)
    for k, freq in enumerate((523.25, 659.25, 783.99, 1046.5, 1318.5)):
        mix(out, tone(freq, 2.4, 1.4, 0.05, ((1, 1), (2, 0.25))), k * 0.5, 0.45 + k * 0.12)
    return out


def clock() -> list[float]:
    """Eight ticks and tocks, half a second apart: about as long as the mascot's clock animation. Not a library sound."""
    rng = random.Random(3)
    out = silence(4.0)
    for k in range(8):
        freq = 2300.0 if k % 2 == 0 else 1700.0
        click = [(rng.random() * 2 - 1) * math.exp(-i / RATE * 900) for i in range(int(RATE * 0.02))]
        mix(out, click, k * 0.5, 0.5)
        mix(out, tone(freq, 0.06, 60, 0.001), k * 0.5)
    return out


if __name__ == "__main__":
    for sound_name, builder in {
        "soft": soft,
        "bell": bell,
        "aquatic": aquatic,
        "sunrise": sunrise,
        "clock": clock,
    }.items():
        save(sound_name, builder())
        print("written", sound_name)
