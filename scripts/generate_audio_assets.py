"""Generate the small set of original notification sound effects.

Everything is synthesised procedurally with the Python standard library, so
the repository contains no third-party or copyrighted audio.  Run from the
project root:

    python scripts/generate_audio_assets.py

The generated WAV files live in ``assets/audio/sfx`` and are bundled into the
packaged application.  No music is generated or bundled: the random music
feature plays only files the user adds to their own library.
"""

from __future__ import annotations

import math
import os
import struct
import sys
import wave
from pathlib import Path
from typing import Callable, Iterable

SAMPLE_RATE = 22050
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "assets" / "audio" / "sfx"


def _write_wav(path: Path, samples: Iterable[float]) -> int:
    """Write mono 16-bit PCM samples (-1.0..1.0) atomically; return byte size."""
    clipped = [max(-1.0, min(1.0, value)) for value in samples]
    frames = b"".join(struct.pack("<h", int(round(value * 32767.0))) for value in clipped)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with wave.open(str(temp), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(frames)
    os.replace(temp, path)
    return path.stat().st_size


def _sample_count(duration: float) -> int:
    return int(duration * SAMPLE_RATE)


def _bell_note(
    samples: list[float],
    start: float,
    frequency: float,
    duration: float,
    gain: float,
    *,
    decay: float = 0.34,
    harmonics: tuple[tuple[float, float, float], ...] = (
        (1.0, 1.0, 1.0),
        (2.0, 0.32, 1.7),
        (3.0, 0.12, 2.6),
    ),
) -> None:
    """Add one decaying bell-like note into ``samples`` (in place)."""
    first = _sample_count(start)
    total = _sample_count(duration)
    for index in range(total):
        position = first + index
        if position >= len(samples):
            break
        t = index / SAMPLE_RATE
        attack = min(1.0, t / 0.006)
        release = max(0.0, 1.0 - (t / duration)) ** 1.6
        value = 0.0
        for ratio, level, decay_scale in harmonics:
            phase = 2.0 * math.pi * frequency * ratio * t
            value += level * math.sin(phase) * math.exp(-t / (decay / decay_scale))
        samples[position] += gain * attack * release * value


def _normalise(samples: list[float], peak: float = 0.55) -> list[float]:
    highest = max((abs(value) for value in samples), default=0.0)
    if highest <= 0:
        return samples
    scale = peak / highest
    return [value * scale for value in samples]


def make_chime() -> list[float]:
    """Gentle three-note ascending chime (E5, G#5, B5)."""
    samples = [0.0] * _sample_count(1.55)
    _bell_note(samples, 0.00, 659.25, 1.50, 0.55, decay=0.40)
    _bell_note(samples, 0.14, 830.61, 1.36, 0.50, decay=0.38)
    _bell_note(samples, 0.28, 987.77, 1.22, 0.48, decay=0.36)
    return _normalise(samples, 0.55)


def make_pop() -> list[float]:
    """Short, soft descending pop."""
    duration = 0.34
    samples: list[float] = []
    phase = 0.0
    for index in range(_sample_count(duration)):
        t = index / SAMPLE_RATE
        frequency = 190.0 + 380.0 * math.exp(-t / 0.035)
        phase += 2.0 * math.pi * frequency / SAMPLE_RATE
        attack = min(1.0, t / 0.003)
        envelope = math.exp(-t / 0.065)
        samples.append(0.6 * attack * envelope * (math.sin(phase) + 0.22 * math.sin(2.0 * phase)))
    return _normalise(samples, 0.5)


def make_ding() -> list[float]:
    """Bright single bell ding with clear upper partials."""
    samples = [0.0] * _sample_count(1.0)
    _bell_note(
        samples,
        0.0,
        880.0,
        0.98,
        0.6,
        decay=0.24,
        harmonics=((1.0, 1.0, 1.0), (2.0, 0.45, 1.6), (3.0, 0.2, 2.3)),
    )
    return _normalise(samples, 0.52)


def make_alert() -> list[float]:
    """Soft two-pair alert: F#5 + B5, repeated once."""
    samples = [0.0] * _sample_count(1.1)
    for offset in (0.0, 0.5):
        _bell_note(
            samples,
            offset,
            739.99,
            0.20,
            0.5,
            decay=0.11,
            harmonics=((1.0, 1.0, 1.0), (2.0, 0.25, 1.8)),
        )
        _bell_note(
            samples,
            offset + 0.21,
            987.77,
            0.26,
            0.5,
            decay=0.14,
            harmonics=((1.0, 1.0, 1.0), (2.0, 0.25, 1.8)),
        )
    return _normalise(samples, 0.5)


GENERATORS: dict[str, Callable[[], list[float]]] = {
    "chime.wav": make_chime,
    "pop.wav": make_pop,
    "ding.wav": make_ding,
    "alert.wav": make_alert,
}


def main(output_dir: Path = OUTPUT_DIR) -> int:
    for filename, generator in GENERATORS.items():
        path = output_dir / filename
        size = _write_wav(path, generator())
        print(f"{path.relative_to(OUTPUT_DIR.parents[3]) if path.is_relative_to(OUTPUT_DIR.parents[3]) else path}: {size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
