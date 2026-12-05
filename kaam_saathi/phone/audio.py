"""Telephone audio: G.711 mu-law at 8 kHz <-> 16-bit PCM at the rates Gemini Live uses.

Gemini Live takes PCM16 mono at 16 kHz and answers at 24 kHz; telephone media streams
(Twilio Media Streams and most SIP gateways) carry 8 kHz mu-law in 20 ms frames.
Implemented with numpy (the stdlib `audioop` module was removed in Python 3.13).
"""

from __future__ import annotations

import numpy as np

BIAS = 0x84
CLIP = 32635
TELEPHONE_RATE = 8000
LIVE_INPUT_RATE = 16000

# Decode table: every mu-law byte -> PCM16 sample (ITU-T G.711).
_codes = ~np.arange(256, dtype=np.int32) & 0xFF
_exponent = (_codes >> 4) & 0x07
_mantissa = _codes & 0x0F
_magnitude = (((_mantissa << 3) + BIAS) << _exponent) - BIAS
DECODE = np.where(_codes & 0x80, -_magnitude, _magnitude).astype(np.int16)


def ulaw_decode(data: bytes) -> np.ndarray:
    return DECODE[np.frombuffer(data, dtype=np.uint8)]


def ulaw_encode(pcm: np.ndarray) -> bytes:
    x = pcm.astype(np.int32)
    sign = np.where(x < 0, 0x80, 0)
    mag = np.minimum(np.abs(x), CLIP) + BIAS
    exponent = np.floor(np.log2(np.maximum(mag, 1))).astype(np.int32) - 7
    exponent = np.clip(exponent, 0, 7)
    mantissa = (mag >> (exponent + 3)) & 0x0F
    out = ~(sign | (exponent << 4) | mantissa) & 0xFF
    return out.astype(np.uint8).tobytes()


def resample(pcm: np.ndarray, src: int, dst: int) -> np.ndarray:
    """Linear-interpolation resampling with a short moving-average low-pass when going down."""
    if src == dst or pcm.size == 0:
        return pcm.astype(np.int16)
    x = pcm.astype(np.float32)
    if dst < src:
        width = max(1, round(src / dst))
        if width > 1:
            x = np.convolve(x, np.ones(width, dtype=np.float32) / width, mode="same").astype(
                np.float32
            )
    n_out = max(1, round(x.size * dst / src))
    t = np.linspace(0, x.size - 1, n_out, dtype=np.float32)
    y = np.interp(t, np.arange(x.size, dtype=np.float32), x)
    return np.clip(np.round(y), -32768, 32767).astype(np.int16)


def phone_to_live(ulaw: bytes) -> bytes:
    """8 kHz mu-law from the call -> PCM16 16 kHz for Gemini Live."""
    return resample(ulaw_decode(ulaw), TELEPHONE_RATE, LIVE_INPUT_RATE).tobytes()


def live_to_phone(pcm16: bytes, rate: int) -> bytes:
    """PCM16 reply audio at `rate` -> 8 kHz mu-law for the call."""
    samples = np.frombuffer(pcm16[: len(pcm16) - len(pcm16) % 2], dtype=np.int16)
    return ulaw_encode(resample(samples, rate, TELEPHONE_RATE))
