"""Soundtrack: original procedural music (no licensing), voice-over placement and mixing.

Licensed tracks can replace the procedural ones: put `<style>.wav` (44.1 kHz) in VIDEO_MUSIC_DIR and it
is used instead (looped and trimmed to length).
"""

import io
import os
import subprocess
import tempfile
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

SR = 44100
MUSIC_DIR = Path(os.environ.get("VIDEO_MUSIC_DIR", Path(__file__).parent / "music"))

# style -> (bpm, root MIDI note, chord progression as scale degrees, drums)
STYLES = {
    "upbeat": (112, 57, [0, 7, 9, 5], "beat"),  # A minor-ish pop loop
    "calm": (76, 60, [0, 5, 9, 7], "none"),
    "festive": (100, 62, [0, 5, 7, 5], "kebero"),  # pentatonic bells over a hand-drum pattern
}
MAJOR = [0, 2, 4, 5, 7, 9, 11]
PENTATONIC = [0, 2, 4, 7, 9]


def _midi(n: float) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def _env(n: int, attack: float, release: float) -> np.ndarray:
    a = max(1, int(attack * SR))
    r = max(1, int(release * SR))
    e = np.ones(n, np.float32)
    e[:a] = np.linspace(0, 1, a, dtype=np.float32)[: min(a, n)]
    e[-r:] *= np.linspace(1, 0, r, dtype=np.float32)[-min(r, n) :]
    return e


def _tone(freq: float, seconds: float, harmonics: tuple[float, ...] = (1, 0.5, 0.25)) -> np.ndarray:
    t = np.arange(int(seconds * SR), dtype=np.float32) / SR
    out = np.zeros_like(t)
    for k, amp in enumerate(harmonics, start=1):
        out += amp * np.sin(2 * np.pi * freq * k * t)
    return out / sum(harmonics)


def _chord_root(root: int, degree: int) -> int:
    return root + degree


@lru_cache(maxsize=16)
def procedural(style: str, seconds: float) -> np.ndarray:
    """Stereo float32 music, deterministic for a style and length."""
    bpm, root, progression, drums = STYLES[style]
    beat = 60 / bpm
    bar = beat * 4
    n = int(seconds * SR)
    mix = np.zeros(n, np.float32)
    rng = np.random.default_rng(7)

    bars = int(np.ceil(seconds / bar))
    for b in range(bars):
        start = int(b * bar * SR)
        chord_root = _chord_root(root, progression[b % len(progression)])
        length = min(int(bar * SR), n - start)
        if length <= 0:
            break
        pad = sum(_tone(_midi(chord_root + iv), bar, (1, 0.3)) for iv in (0, 4, 7, 12)) / 4
        mix[start : start + length] += 0.22 * pad[:length] * _env(length, 0.25, 0.4)
        bass = _tone(_midi(chord_root - 12), bar, (1, 0.6, 0.2))
        mix[start : start + length] += 0.28 * bass[:length] * _env(length, 0.02, 0.3)
        if style == "festive" or style == "calm":
            scale = PENTATONIC if style == "festive" else MAJOR
            for step in range(8):
                s = start + int(step * beat / 2 * SR)
                note = chord_root + 12 + scale[(step * 2 + b) % len(scale)]
                dur = beat * (0.45 if style == "festive" else 0.9)
                ln = min(int(dur * SR), n - s)
                if ln <= 0:
                    continue
                bell = _tone(_midi(note), dur, (1, 0.4, 0.15, 0.08)) * np.exp(
                    -np.arange(int(dur * SR)) / (SR * 0.25)
                )
                mix[s : s + ln] += (0.16 if style == "festive" else 0.09) * bell[:ln]

    beats = int(seconds / beat) + 1
    for i in range(beats):
        s = int(i * beat * SR)
        if drums == "beat":
            ln = min(int(0.25 * SR), n - s)
            if ln > 0:
                t = np.arange(ln) / SR
                kick = np.sin(2 * np.pi * (50 + 90 * np.exp(-t * 30)) * t) * np.exp(-t * 14)
                mix[s : s + ln] += 0.5 * kick
            for half in (0.5,):
                hs = int((i + half) * beat * SR)
                hl = min(int(0.05 * SR), n - hs)
                if hl > 0:
                    mix[hs : hs + hl] += 0.06 * rng.standard_normal(hl) * np.exp(-np.arange(hl) / (SR * 0.01))
        elif drums == "kebero":
            for off, pitch, amp in ((0, 110, 0.45), (0.5, 160, 0.25), (0.75, 160, 0.2)):
                hs = int((i + off) * beat * SR)
                hl = min(int(0.2 * SR), n - hs)
                if hl > 0:
                    t = np.arange(hl) / SR
                    mix[hs : hs + hl] += amp * np.sin(2 * np.pi * pitch * t) * np.exp(-t * 22)

    mix /= max(1e-6, float(np.abs(mix).max())) / 0.8
    stereo = np.stack([mix, np.roll(mix, int(0.012 * SR))], axis=1)  # a little width
    return stereo.astype(np.float32)


def music(style: str, seconds: float) -> np.ndarray | None:
    if style == "none":
        return None
    custom = MUSIC_DIR / f"{style}.wav"
    if custom.exists():
        track = read_wav(custom.read_bytes())
        reps = int(np.ceil(seconds * SR / len(track)))
        return np.tile(track, (reps, 1))[: int(seconds * SR)]
    return procedural(style, round(seconds, 2)).copy()


def read_wav(data: bytes) -> np.ndarray:
    """Any 16-bit PCM WAV -> float32 stereo at 44.1 kHz."""
    with wave.open(io.BytesIO(data)) as w:
        rate, channels = w.getframerate(), w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
    pcm = pcm.reshape(-1, channels)
    if channels == 1:
        pcm = np.repeat(pcm, 2, axis=1)
    if rate != SR:
        src = np.arange(len(pcm)) / rate
        dst = np.arange(int(len(pcm) * SR / rate)) / SR
        pcm = np.stack([np.interp(dst, src, pcm[:, c]) for c in range(2)], axis=1).astype(np.float32)
    return pcm[:, :2]


def fit_voice(data: bytes, max_seconds: float) -> np.ndarray:
    """The voice-over as float32 stereo; sped up (pitch kept, at most 1.25x) or cut with a fade to fit."""
    voice = read_wav(data)
    length = len(voice) / SR
    if length > max_seconds and length <= max_seconds * 1.25:
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "in.wav", Path(d) / "out.wav"
            src.write_bytes(data)
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-loglevel",
                    "error",
                    "-i",
                    str(src),
                    "-filter:a",
                    f"atempo={length / max_seconds:.4f}",
                    str(dst),
                ],
                check=True,
                timeout=60,
            )
            voice = read_wav(dst.read_bytes())
    limit = int(max_seconds * SR)
    if len(voice) > limit:
        voice = voice[:limit]
        fade = min(len(voice), int(0.3 * SR))
        voice[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return voice


def mix(
    seconds: float, music_track: np.ndarray | None, voice: np.ndarray | None, voice_start: float = 0.35
) -> bytes:
    """Music ducked under the voice, faded out at the end -> 16-bit stereo WAV bytes."""
    n = int(seconds * SR)
    out = np.zeros((n, 2), np.float32)
    voice_on = np.zeros(n, np.float32)
    if voice is not None:
        s = int(voice_start * SR)
        ln = min(len(voice), n - s)
        out[s : s + ln] += voice[:ln] * 1.0
        voice_on[s : s + ln] = 1
    if music_track is not None:
        track = music_track[:n]
        # Smooth ducking: 0.55 alone, 0.16 under speech, 0.25 s transitions.
        k = int(0.25 * SR)
        smooth = np.convolve(voice_on, np.ones(k) / k, mode="same") if voice is not None else voice_on
        gain = 0.55 - 0.39 * np.clip(smooth, 0, 1)
        out[: len(track)] += track * gain[: len(track), None]
    fade = int(min(0.7, seconds / 4) * SR)
    out[-fade:] *= np.linspace(1, 0, fade)[:, None]
    peak = float(np.abs(out).max())
    if peak > 0.98:
        out *= 0.98 / peak
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((out * 32767).astype("<i2").tobytes())
    return buf.getvalue()
