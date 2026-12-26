"""Loudness envelope of a sound file, for the clip editor ("where is there sound?").

WAV is read with the standard ``wave`` module; MP3, FLAC and OGG Vorbis are decoded by ``miniaudio`` (MIT, small).
Other formats (M4A, AAC, WMA) return ``None`` and the editor shows a plain timeline. shortcut: a decoded file is held
in memory at 8 kHz mono (about 1 MB per minute), fine for sounds, upgrade to streaming for hour-long files.
"""

from __future__ import annotations

import sys
import wave
from array import array
from collections.abc import Sequence
from pathlib import Path

import miniaudio

DECODE_RATE = 8000  # enough for a loudness envelope, and keeps the decoded copy small
MAX_SAMPLES_PER_BUCKET = 3000  # a bucket is sampled, not read sample by sample: long files stay fast


def _bucket_peak(data: bytes, width: int) -> int:
    """Largest absolute sample of one bucket (all channels), subsampled when the bucket is big."""
    samples: Sequence[int]
    if width == 1:
        samples = [b - 128 for b in data]
    elif width in (2, 4):
        arr = array("h" if width == 2 else "i")
        arr.frombytes(data[: len(data) - len(data) % arr.itemsize])
        if sys.byteorder == "big":
            arr.byteswap()
        samples = arr
    else:  # 24-bit: assemble the samples by hand
        samples = [int.from_bytes(data[i : i + 3], "little", signed=True) for i in range(0, len(data) - 2, 3)]
    step = max(1, len(samples) // MAX_SAMPLES_PER_BUCKET)
    chosen = samples[::step]
    return max((abs(s) for s in chosen), default=0)


def _loudest(samples: Sequence[int]) -> int:
    step = max(1, len(samples) // MAX_SAMPLES_PER_BUCKET)
    return max((abs(s) for s in samples[::step]), default=0)


def _decode(path: Path) -> Sequence[int] | None:
    """Samples (signed 16-bit, mono, ``DECODE_RATE``) of an MP3, FLAC, OGG or odd WAV file, None if unreadable."""
    try:
        # Bytes, not decode_file(path): the C side of miniaudio cannot open a path with accents (C:\Users\Hélène).
        decoded = miniaudio.decode(
            path.read_bytes(), output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=DECODE_RATE
        )
    except (miniaudio.MiniaudioError, OSError):
        return None
    return decoded.samples


def duration_ms(path: Path) -> int:
    """Length of a sound file (WAV, MP3, FLAC, OGG), 0 if it cannot be read."""
    try:
        with wave.open(str(path), "rb") as wav:
            return int(wav.getnframes() * 1000 / max(1, wav.getframerate()))
    except (wave.Error, EOFError, OSError):
        pass
    samples = _decode(path)
    return len(samples) * 1000 // DECODE_RATE if samples else 0


def decoded_peaks(path: Path, buckets: int) -> list[float] | None:
    samples = _decode(path)
    if not samples:
        return None
    per_bucket = max(1, len(samples) // buckets)
    values = [min(1.0, _loudest(samples[i : i + per_bucket]) / 32768) for i in range(0, len(samples), per_bucket)]
    return values[:buckets] or None


def peaks(path: Path, buckets: int = 300) -> list[float] | None:
    """``buckets`` values between 0 and 1 (loudest sample of each slice of the file), or None if unreadable."""
    values = _wav_peaks(path, buckets)
    return values if values is not None else decoded_peaks(path, buckets)


def _wav_peaks(path: Path, buckets: int) -> list[float] | None:
    try:
        with wave.open(str(path), "rb") as wav:
            frames, width = wav.getnframes(), wav.getsampwidth()
            if frames <= 0 or width not in (1, 2, 3, 4):
                return None
            full_scale = float(128 if width == 1 else 1 << (8 * width - 1))
            per_bucket = max(1, frames // buckets)
            values: list[float] = []
            for _ in range(buckets):
                data = wav.readframes(per_bucket)
                if not data:
                    break
                values.append(min(1.0, _bucket_peak(data, width) / full_scale))
    except (wave.Error, EOFError, OSError):
        return None
    return values or None
