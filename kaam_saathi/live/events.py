"""Normalised events between a live model session (Gemini or mock) and the bridge."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AudioOut:
    data: bytes  # PCM16 mono at the adapter's output rate


@dataclass
class TextOut:
    """Reply text chunk. From Gemini: output transcription; from the mock: the reply itself."""

    text: str
    speak: bool = False  # mock: the browser should speak it with speech synthesis
    language: str | None = None


@dataclass
class InputTranscript:
    text: str
    final: bool = False
    language: str | None = None


@dataclass
class FunctionCall:
    id: str
    name: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolCall:
    calls: list[FunctionCall]


@dataclass
class ToolCallCancelled:
    ids: list[str]


@dataclass
class Interrupted:
    pass


@dataclass
class TurnComplete:
    pass


@dataclass
class ResumptionHandle:
    handle: str


@dataclass
class GoAway:
    time_left_s: float | None = None


@dataclass
class Usage:
    total_tokens: int


@dataclass
class LiveError:
    message: str
    fatal: bool = False


LiveEvent = (
    AudioOut
    | TextOut
    | InputTranscript
    | ToolCall
    | ToolCallCancelled
    | Interrupted
    | TurnComplete
    | ResumptionHandle
    | GoAway
    | Usage
    | LiveError
)
