"""WAV helpers for speech providers (Gemini TTS returns WAV or raw 16-bit PCM at 24 kHz)."""

import io
import wave


def ensure_wav(data: bytes, sample_rate: int = 24000, channels: int = 1) -> bytes:
    if data[:4] == b"RIFF":
        return data
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(data)
    return buf.getvalue()


def wav_duration(data: bytes) -> float:
    with wave.open(io.BytesIO(data)) as w:
        return w.getnframes() / w.getframerate()
