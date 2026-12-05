"""Factory noise: a synthetic noise track, SNR mixing, word error rate, and the live audio path.

Why SNR and not "85 dB": a sound level meter reading depends on where the microphone is. What
matters to recognition is how loud the voice is compared with the noise at the microphone. A
phone held near the mouth on a loud shop floor gives roughly 0 to 5 dB SNR; 20 dB is a quiet
corner. The track mixes motor hum (50 Hz mains and harmonics), compressor hiss (high-passed
noise), random impacts (decaying bursts) and low rumble.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import wave
from pathlib import Path
from typing import Any

import numpy as np

SR = 16_000
NOISE_WAV = Path(__file__).resolve().parents[2] / "eval" / "audio" / "factory_noise.wav"
SNRS_DB = (20, 10, 5, 0)


def factory_noise(seconds: float = 12.0, sr: int = SR, seed: int = 7) -> np.ndarray:
    """Float32 mono in [-1, 1]: hum + hiss + impacts + rumble, deterministic."""
    rng = np.random.default_rng(seed)
    n = int(seconds * sr)
    t = np.arange(n) / sr
    am = 1.0 + 0.15 * np.sin(2 * np.pi * 0.7 * t)  # slow load variation
    hum = sum(a * np.sin(2 * np.pi * f * t + p) for f, a, p in
              ((50, 0.5, 0.0), (100, 0.35, 0.4), (150, 0.2, 1.1), (300, 0.12, 2.0),
               (1450, 0.05, 0.3))) * am  # fmt: skip
    white = rng.standard_normal(n)
    hiss = np.diff(white, prepend=0.0)  # first difference: high-passed, compressor-like
    hiss = 0.35 * hiss / np.max(np.abs(hiss))
    rumble = np.convolve(rng.standard_normal(n), np.ones(400) / 400, mode="same")
    rumble = 0.4 * rumble / np.max(np.abs(rumble))
    impacts = np.zeros(n)
    for start in rng.integers(0, n - sr // 4, size=int(seconds * 1.5)):
        length = int(sr * rng.uniform(0.05, 0.2))
        env = np.exp(-np.linspace(0, 8, length))
        impacts[start : start + length] += rng.uniform(0.4, 1.0) * env * rng.standard_normal(length)
    mix = hum + hiss + rumble + 0.6 * impacts
    return (0.9 * mix / np.max(np.abs(mix))).astype(np.float32)


def write_wav(path: Path, audio: np.ndarray, sr: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path)) as w:
        sr, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
    if width != 2:
        raise ValueError(f"{path}: need 16-bit PCM")
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data / 32768.0, sr


def load_noise() -> np.ndarray:
    if NOISE_WAV.exists():
        return read_wav(NOISE_WAV)[0]
    return factory_noise()


def resample(audio: np.ndarray, sr_in: int, sr_out: int = SR) -> np.ndarray:
    if sr_in == sr_out:
        return audio
    n_out = int(len(audio) * sr_out / sr_in)
    x_old = np.linspace(0, 1, len(audio), endpoint=False)
    x_new = np.linspace(0, 1, n_out, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


def power(x: np.ndarray) -> float:
    return float(np.mean(np.square(x, dtype=np.float64)))


def mix_at_snr(speech: np.ndarray, noise: np.ndarray, snr_db: float) -> np.ndarray:
    """Speech plus noise scaled so that 10*log10(P_speech / P_noise) == snr_db."""
    reps = int(np.ceil(len(speech) / len(noise)))
    n = np.tile(noise, reps)[: len(speech)]
    scale = np.sqrt(power(speech) / (power(n) * 10 ** (snr_db / 10)))
    out = speech + scale * n
    peak = float(np.max(np.abs(out)))
    return (out / peak * 0.95 if peak > 0.95 else out).astype(np.float32)


def measured_snr(speech: np.ndarray, mixed: np.ndarray) -> float:
    """SNR of a mix, allowing for the peak normalisation applied by `mix_at_snr`."""
    gain = float(np.dot(mixed, speech) / max(np.dot(speech, speech), 1e-12))
    noise = mixed - gain * speech
    return float(10 * np.log10(power(gain * speech) / max(power(noise), 1e-12)))


_WORD = re.compile(r"[\w\-]+", re.UNICODE)


def _norm_words(text: str) -> list[str]:
    return [w.lower().replace("-", "") for w in _WORD.findall(text)]


def wer(ref: str, hyp: str) -> float:
    """Word error rate (substitutions + deletions + insertions) / reference words."""
    r, h = _norm_words(ref), _norm_words(hyp)
    if not r:
        return 0.0 if not h else 1.0
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev = cur
    return d[len(h)] / len(r)


# ------------------------------------------------------------------ live audio (Gemini)
def gemini_tts(client: Any, model: str, text: str, voice: str = "Kore") -> np.ndarray:
    """Clean speech for one query from Gemini text-to-speech, as 16 kHz float audio.

    The text is spoken verbatim; the delivery style goes in `speech_metadata` (docs/API_NOTES.md
    section 6). Unary calls return a WAV file (24 kHz); raw PCM is handled too."""
    import io

    resp = client.models.generate_content(
        model=model,
        contents=[
            {
                "role": "user",
                "parts": [
                    {
                        "text": text,
                        "speech_metadata": {"style": "a factory technician, normal pace, calm"},
                    }
                ],
            }
        ],
        config={
            "response_modalities": ["AUDIO"],
            "speech_config": {"voice_config": {"prebuilt_voice_config": {"voice_name": voice}}},
        },
    )
    data: bytes = resp.candidates[0].content.parts[0].inline_data.data
    if data[:4] == b"RIFF":
        with wave.open(io.BytesIO(data)) as w:
            sr = w.getframerate()
            raw = w.readframes(w.getnframes())
    else:
        sr, raw = 24_000, data
    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    return resample(pcm, sr, SR)


async def live_transcribe(client: Any, model: str, audio: np.ndarray, timeout_s: float = 30) -> str:
    """Send 16 kHz audio through a Gemini Live session and return its input transcription."""
    from google.genai import types

    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        system_instruction="Listen. Reply with one short word only.",
    )
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    parts: list[str] = []
    async with client.aio.live.connect(model=model, config=config) as session:
        for i in range(0, len(pcm), 3200):  # 100 ms chunks
            await session.send_realtime_input(
                audio=types.Blob(data=pcm[i : i + 3200], mime_type=f"audio/pcm;rate={SR}")
            )
            await asyncio.sleep(0.02)
        await session.send_realtime_input(audio_stream_end=True)

        async def read() -> None:
            async for msg in session.receive():
                sc = msg.server_content
                if sc and sc.input_transcription and sc.input_transcription.text:
                    parts.append(sc.input_transcription.text)
                if sc and sc.turn_complete:
                    return

        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(read(), timeout_s)
    return "".join(parts).strip()
