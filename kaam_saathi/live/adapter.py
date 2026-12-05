"""Live model adapter interface: one implementation talks to the Gemini Live API, one is a
scripted mock that calls the same tools (tests, keyless demo)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from kaam_saathi.live.events import LiveEvent


@dataclass
class LiveConfig:
    session_id: str
    system_instruction: str
    tools: list[dict[str, Any]]
    language_hint: str | None = None
    voice: str | None = None
    resumption_handle: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class LiveSession(Protocol):
    output_rate: int  # Hz of AudioOut chunks (0 when the adapter returns no audio)

    async def send_audio(self, pcm16: bytes) -> None: ...

    async def send_audio_end(self) -> None: ...

    async def send_text(self, text: str) -> None: ...

    async def send_image(self, data: bytes, mime_type: str) -> None: ...

    async def send_notice(self, text: str) -> None:
        """A system notice (e.g. supervisor decision) the model should relay to the user."""
        ...

    async def send_tool_responses(self, responses: list[tuple[str, str, dict[str, Any]]]) -> None:
        """(call id, function name, result) for each call of a ToolCall event."""
        ...

    async def interrupt(self) -> None:
        """Client-side barge-in (the mock uses it; Gemini detects barge-in from audio)."""
        ...

    def events(self) -> AsyncIterator[LiveEvent]: ...

    async def close(self) -> None: ...


class LiveAdapter(Protocol):
    name: str
    model: str
    is_mock: bool

    async def connect(self, config: LiveConfig) -> LiveSession: ...
