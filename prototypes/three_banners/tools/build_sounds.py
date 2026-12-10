"""Synthesize the original first-season cues as short mono PCM clips."""

from array import array
from math import exp, pi, sin
from pathlib import Path
from random import Random
import wave

RATE = 22050
OUT = Path(__file__).resolve().parents[1] / "assets" / "audio"


def add_hit(samples: list[float], at: float, frequency: float, amplitude: float,
            decay: float, grit: float, rng: Random) -> None:
    start = int(at * RATE)
    for index in range(min(len(samples) - start, int(decay * 7 * RATE))):
        t = index / RATE
        attack = min(1.0, t / 0.004)
        pulse = sin(2 * pi * frequency * t) + 0.24 * sin(2 * pi * frequency * 2.79 * t)
        noise = rng.uniform(-1.0, 1.0) * grit * exp(-t / (decay * 0.41))
        samples[start + index] += amplitude * attack * (pulse * exp(-t / decay) + noise)


def save(name: str, duration: float, hits: tuple, seed: int) -> None:
    samples = [0.0] * int(duration * RATE)
    rng = Random(seed)
    for hit in hits:
        add_hit(samples, *hit, rng)
    peak = max(1.0, max(map(abs, samples)) / 0.76)
    output = array("h", (int(value / peak * 32767) for value in samples))
    with wave.open(str(OUT / f"{name}.wav"), "wb") as file:
        file.setparams((1, 2, RATE, len(output), "NONE", "PCM"))
        file.writeframes(output.tobytes())


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    sounds = [
        ("cart_roll", 0.61, ((0.02, 73, 0.23, 0.062, 0.70), (0.20, 118, 0.16, 0.05, 0.51),
                            (0.385, 82, 0.21, 0.06, 0.62))),
        ("wood_work", 0.72, ((0.03, 136, 0.49, 0.035, 0.54), (0.31, 164, 0.36, 0.04, 0.52))),
        ("ferry_gate", 0.63, ((0.03, 62, 0.54, 0.098, 0.52), (0.13, 218, 0.21, 0.065, 0.23))),
        ("unload", 0.59, ((0.02, 81, 0.28, 0.072, 0.64), (0.18, 65, 0.36, 0.065, 0.40))),
        ("delivery", 1.04, ((0.03, 392, 0.26, 0.16, 0.09), (0.16, 523, 0.34, 0.174, 0.055),
                           (0.34, 659, 0.24, 0.20, 0.03))),
        ("road_denied", 0.55, ((0.02, 285, 0.31, 0.071, 0.13), (0.16, 193, 0.38, 0.084, 0.17))),
        ("low_supply", 0.83, ((0.02, 152, 0.31, 0.084, 0.03), (0.29, 152, 0.28, 0.094, 0.04))),
        ("works_open", 0.98, ((0.02, 330, 0.28, 0.105, 0.18), (0.21, 495, 0.22, 0.158, 0.055),
                             (0.37, 740, 0.20, 0.161, 0.037))),
    ]
    for index, (name, duration, hits) in enumerate(sounds):
        save(name, duration, hits, 87 + index)


if __name__ == "__main__":
    main()
