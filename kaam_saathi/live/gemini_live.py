"""Gemini Live API adapter (google-genai async Live client).

Audio in: 16-bit PCM, 16 kHz, mono (`audio/pcm;rate=16000`). Audio out: 16-bit PCM, 24 kHz.
Native-audio Live models answer in AUDIO only; text comes from output transcription.
Session resumption handles and context-window compression keep long sessions alive;
the server's `go_away` tells us to reconnect with the latest handle.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from typing import Any

from kaam_saathi.gemini.client import VertexTarget, make_client
from kaam_saathi.live.adapter import LiveConfig
from kaam_saathi.live.events import (
    AudioOut,
    FunctionCall,
    GoAway,
    InputTranscript,
    Interrupted,
    LiveError,
    LiveEvent,
    ResumptionHandle,
    TextOut,
    ToolCall,
    ToolCallCancelled,
    TurnComplete,
    Usage,
)

log = logging.getLogger(__name__)

INPUT_MIME = "audio/pcm;rate=16000"
OUTPUT_RATE = 24000


def build_config(config: LiveConfig, voice: str, tool_behavior: str, language_code: str) -> Any:
    from google.genai import types

    declarations = []
    for spec in config.tools:
        kwargs: dict[str, Any] = {
            "name": spec["name"],
            "description": spec["description"],
            "parameters_json_schema": spec["parameters"],
        }
        if tool_behavior:
            kwargs["behavior"] = types.Behavior(tool_behavior)
        declarations.append(types.FunctionDeclaration(**kwargs))
    speech: dict[str, Any] = {
        "voice_config": types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=config.voice or voice)
        )
    }
    if language_code:
        speech["language_code"] = language_code
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=config.system_instruction,
        tools=[types.Tool(function_declarations=declarations)],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        session_resumption=types.SessionResumptionConfig(handle=config.resumption_handle),
        context_window_compression=types.ContextWindowCompressionConfig(
            sliding_window=types.SlidingWindow()
        ),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                disabled=False,
                # Factory floors are loud: be less eager to treat noise as speech.
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                prefix_padding_ms=100,
                silence_duration_ms=700,
            )
        ),
        speech_config=types.SpeechConfig(**speech),
    )


class GeminiLiveSession:
    output_rate = OUTPUT_RATE

    def __init__(self, stack: contextlib.AsyncExitStack, session: Any) -> None:
        self._stack = stack
        self._session = session
        self._closed = False

    async def send_audio(self, pcm16: bytes) -> None:
        from google.genai import types

        await self._session.send_realtime_input(audio=types.Blob(data=pcm16, mime_type=INPUT_MIME))

    async def send_audio_end(self) -> None:
        await self._session.send_realtime_input(audio_stream_end=True)

    async def send_text(self, text: str) -> None:
        await self._session.send_realtime_input(text=text)

    async def send_image(self, data: bytes, mime_type: str) -> None:
        from google.genai import types

        await self._session.send_realtime_input(video=types.Blob(data=data, mime_type=mime_type))

    async def send_notice(self, text: str) -> None:
        await self._session.send_realtime_input(text=f"[System notice, not from the user] {text}")

    async def send_tool_responses(self, responses: list[tuple[str, str, dict[str, Any]]]) -> None:
        from google.genai import types

        await self._session.send_tool_response(
            function_responses=[
                types.FunctionResponse(id=cid, name=name, response=result)
                for cid, name, result in responses
            ]
        )

    async def interrupt(self) -> None:
        # Barge-in is detected by the Live API's voice activity detection.
        return None

    async def events(self) -> AsyncIterator[LiveEvent]:
        try:
            while not self._closed:
                async for msg in self._session.receive():
                    for event in self._map(msg):
                        yield event
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # connection dropped, quota, etc.
            if not self._closed:
                yield LiveError(f"{type(exc).__name__}: {exc}", fatal=True)

    @staticmethod
    def _map(msg: Any) -> list[LiveEvent]:
        out: list[LiveEvent] = []
        sc = getattr(msg, "server_content", None)
        if sc is not None:
            if sc.model_turn and sc.model_turn.parts:
                for part in sc.model_turn.parts:
                    if part.inline_data and part.inline_data.data:
                        out.append(AudioOut(part.inline_data.data))
            if sc.input_transcription and sc.input_transcription.text:
                tr = sc.input_transcription
                out.append(
                    InputTranscript(tr.text, bool(tr.finished), getattr(tr, "language_code", None))
                )
            if sc.output_transcription and sc.output_transcription.text:
                out.append(TextOut(sc.output_transcription.text))
            if sc.interrupted:
                out.append(Interrupted())
            if sc.turn_complete:
                out.append(TurnComplete())
        if getattr(msg, "tool_call", None) and msg.tool_call.function_calls:
            out.append(
                ToolCall(
                    [
                        FunctionCall(fc.id or "", fc.name or "", dict(fc.args or {}))
                        for fc in msg.tool_call.function_calls
                    ]
                )
            )
        if getattr(msg, "tool_call_cancellation", None):
            out.append(ToolCallCancelled(list(msg.tool_call_cancellation.ids or [])))
        upd = getattr(msg, "session_resumption_update", None)
        if upd is not None and upd.resumable and upd.new_handle:
            out.append(ResumptionHandle(upd.new_handle))
        if getattr(msg, "go_away", None) is not None:
            left = msg.go_away.time_left
            seconds = left.total_seconds() if hasattr(left, "total_seconds") else None
            out.append(GoAway(seconds))
        usage = getattr(msg, "usage_metadata", None)
        if usage is not None and usage.total_token_count:
            out.append(Usage(int(usage.total_token_count)))
        return out

    async def close(self) -> None:
        self._closed = True
        with contextlib.suppress(Exception):
            await self._stack.aclose()


class GeminiLiveAdapter:
    name = "gemini-live"
    is_mock = False

    def __init__(
        self,
        api_key: str,
        model: str,
        voice: str = "Kore",
        tool_behavior: str = "BLOCKING",
        language_code: str = "",
        api_version: str = "v1beta",
        vertex: VertexTarget | None = None,
    ) -> None:
        # Vertex AI picks its own API version for Live; the key path pins v1beta.
        self.client = make_client(api_key, vertex, "" if vertex else api_version)
        self.model = model
        self.voice = voice
        self.tool_behavior = tool_behavior
        self.language_code = language_code

    async def connect(self, config: LiveConfig) -> GeminiLiveSession:
        stack = contextlib.AsyncExitStack()
        live_config = build_config(config, self.voice, self.tool_behavior, self.language_code)
        session = await stack.enter_async_context(
            self.client.aio.live.connect(model=self.model, config=live_config)
        )
        return GeminiLiveSession(stack, session)
