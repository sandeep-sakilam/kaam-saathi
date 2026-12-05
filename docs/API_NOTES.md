# Google Gemini / ADK / Agent Search / Cloud Run: API notes (checked 2026-12-05)

These notes come from the official docs as they read on 2026-12-05. No API calls that need a key were made.
Code that is marked **[verified offline]** was run against the installed SDKs (google-genai 3.7.0, google-adk 2.16.0,
google-cloud-discoveryengine 0.20.8) to check types and fields. No network model calls were made.

## 0. Things that moved or were renamed (read this first)

- `ai.google.dev/gemini-api/docs/*` now returns a **301 redirect to `aistudio.google.com/docs/*`**. Add `.md` to any page URL to get clean markdown. Index: https://aistudio.google.com/llms.txt
- The Gemini docs now say: *"Use the **Interactions API** (`client.interactions`) as the default... `generateContent` is still supported... but is considered a legacy API."* The `generate_content` snippets below still work. The docs keep them under `?generate-content=true`.
- **Vertex AI is now "Gemini Enterprise Agent Platform"**, and **Agent Engine is now "Agent Runtime"**. The resource is still `reasoningEngines` and the Python module is still `vertexai.agent_engines`. Vertex AI Search is now called **"Agent Search"** in the docs, but the Python package is still `google-cloud-discoveryengine`. Cloud docs moved to `docs.cloud.google.com`.
- The ADK docs moved from `google.github.io/adk-docs` to **https://adk.dev** (index: https://adk.dev/llms.txt).
- google-genai env var: the new **`GOOGLE_GENAI_USE_ENTERPRISE=true`** sends calls to Agent Platform (Vertex). `GOOGLE_GENAI_USE_VERTEXAI` still works as a legacy alias. `genai.Client(enterprise=True, project=..., location=...)` works too, and `vertexai=` is now the legacy flag.
- Deprecated package: `google-generativeai`. Always use `google-genai`.

## 1. Package versions (PyPI, 2026-12-05)

| Package | Latest | Released | Python |
|---|---|---|---|
| google-genai | **3.7.0** | 2026-12-02 | >=3.11 |
| google-adk | **2.16.0** | 2026-12-03 | >=3.11 (needs `google-genai>=2.34,<4`) |
| google-cloud-discoveryengine | **0.20.8** | 2026-12-03 | >=3.10 |
| google-cloud-aiplatform | **2.11.0** | 2026-12-03 | >=3.10 |

**Dependency conflict:** `google-cloud-aiplatform 2.11.0` pins `google-genai<3.0.0`, and google-adk 2.16 needs `google-genai>=2.34`.
- To deploy to Agent Runtime with `aiplatform[agent_engines,adk]`, use **`google-genai==2.34.x`** in that environment. I checked the 2.34.0 wheel and it already has `send_context_update`, `thinking_level` and `proactive_video`.
- Or keep the FastAPI service on genai 3.7.0 and put the Agent Runtime deploy in a separate requirements set.

## 2. Model names (Gemini Developer API / AI Studio)

Sources: https://aistudio.google.com/docs/models.md, https://aistudio.google.com/docs/deprecations.md, https://aistudio.google.com/docs/choosing-a-model.md

| Use | Recommended model | Notes |
|---|---|---|
| **Live, native audio** | **`gemini-4-live`** (stable, released 2026-12-02) | 128K context (input limit 131,072). Has `thinking_level`, 2,000+ preset voices, proactive video and `send_context_update`. It replaces `gemini-3.8-live` and `gemini-3.8-live-extended-thinking`, which are still served and have no shutdown date. |
| Older Live models | `gemini-3.8-live`, `gemini-3.1-flash-live-preview`, `gemini-2.5-flash-native-audio-preview-12-2025` (shuts down 2027-03-31) | Google recommends moving to `gemini-4-live`. |
| **Half-cascade Live** | **None current.** `gemini-live-2.5-flash-preview` and `gemini-2.0-flash-live-001` were shut down on **2025-12-09**. | For a cascade, ADK `CascadeLive` uses STT `gemini-3.5-transcribe-live`, any text LLM, then TTS `gemini-3.8-flash(-lite)-tts` (https://adk.dev/live/models/index.md). |
| Live translate | `gemini-4-live-translate` | |
| **Text / general** | **`gemini-4-hydrogen`** (fast, cheap, free tier, $1.50/$7.50 per 1M tokens) | The docs use it as the default example. Others: `gemini-4-neon` and `gemini-4-carbon` (paid tier only), `gemini-3.8-flash`, and `gemini-3.5-flash-lite` (cheapest, $0.30/$2.50). |
| Deprecated text models | **`gemini-2.5-flash` is deprecated.** Since 2026-12-01 it routes to `gemini-3.5-flash-lite`. `gemini-2.5-pro` routes to `gemini-3.8-flash`. `gemini-4-argon` routes to `gemini-4-carbon` from 2026-12-15. | `gemini-2.5-flash-lite` is still served, but only to projects that used it before. |
| Rolling alias | `gemini-flash-latest` | The ADK quickstart uses it. |
| **Vision (image understanding)** | `gemini-4-hydrogen` | Every general-purpose model accepts images, audio, video and PDF. |
| **Embeddings** | **`gemini-embedding-2`** (GA 2026-04-22, multimodal) | `gemini-embedding-001` (text only) is still supported and shuts down 2028-05-14. `text-embedding-004` shut down 2026-01-14. `gemini-embedding-2-preview` has routed to `-2` since 2026-11-06. |
| **TTS** | **`gemini-3.8-flash-tts`** (quality) and **`gemini-3.8-flash-lite-tts`** (fast, cheap, for voice-agent cascades) | `gemini-2.5-flash-preview-tts` and `gemini-2.5-pro-preview-tts` shut down **2026-12-18**. `gemini-3.1-flash-tts-preview` is legacy. |

Agent Platform (Vertex) can lag behind AI Studio. For example, the ADK table lists `gemini-3.8-live` and `gemini-live-2.5-flash-native-audio` (GA) on Agent Platform, but `gemini-4-live` is not listed there yet. On Agent Platform, Live models **don't work at `location=global`**, so use a region such as `us-central1`.

## 3. Live API (google-genai, async)

Sources: https://aistudio.google.com/docs/live-api/get-started-sdk.md, .../live-api/capabilities.md, .../live-api/tools.md, .../live-api/session-management.md

### 3.1 Audio formats and limits
- **Input:** raw 16-bit PCM, little-endian, mono. The native rate is **16 kHz**, and the API resamples other rates. Set the MIME type to `audio/pcm;rate=16000`.
- **Output:** raw 16-bit PCM, little-endian, **24 kHz** (always).
- **Video:** individual JPEG or PNG frames sent through `send_realtime_input(video=...)`, **at most 1 frame per second**.
- **Session length without compression:** audio-only is **15 min**, audio plus video is **2 min**. With `context_window_compression` the session length is **unlimited**.
- **Connection length:** about **10 min**. The server sends `go_away` before it closes. Use session resumption to continue on a new connection. **Resumption handles stay valid for 2 h** after the last session ends.
- **Context window:** 128k tokens for native-audio models (32k for other Live models).
- **Response modality:** native-audio models support **AUDIO only**. To get text, use `output_audio_transcription`.
- **Auth:** server-to-server by default. Use ephemeral tokens if a browser connects directly.
- Docs examples use `http_options={"api_version": "v1beta"}`.

### 3.2 Connect and LiveConnectConfig **[verified offline: every field below exists in genai 3.7.0]**
```python
import asyncio
from google import genai
from google.genai import types

client = genai.Client(
    http_options={"api_version": "v1beta"}
)  # reads GEMINI_API_KEY / GOOGLE_API_KEY
MODEL = "gemini-4-live"


def find_jobs(skill: str, city: str) -> dict: ...


config = types.LiveConnectConfig(
    response_modalities=[types.Modality.AUDIO],  # or ["AUDIO"]
    system_instruction="You are a helpful job assistant. Reply in the user's language.",
    tools=[
        types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name="find_jobs",
                    description="Search jobs by skill and city.",
                    parameters_json_schema={
                        "type": "object",
                        "properties": {"skill": {"type": "string"}, "city": {"type": "string"}},
                        "required": ["skill", "city"],
                    },
                    behavior=types.Behavior.NON_BLOCKING,  # default on gemini-4-live; BLOCKING allowed only in default/MINIMAL thinking
                )
            ]
        )
    ],
    # Dict form also works: tools=[{"function_declarations": [{"name": "turn_on_the_lights"}]}, {"google_search": {}}]
    input_audio_transcription=types.AudioTranscriptionConfig(),  # {} also works; optional custom_vocabulary=[...] (<=1000 terms)
    output_audio_transcription=types.AudioTranscriptionConfig(),
    session_resumption=types.SessionResumptionConfig(handle=previous_handle_or_None),
    context_window_compression=types.ContextWindowCompressionConfig(
        sliding_window=types.SlidingWindow(),  # defaults; optional target_tokens=...
        # trigger_tokens=...,
    ),
    realtime_input_config=types.RealtimeInputConfig(
        automatic_activity_detection=types.AutomaticActivityDetection(
            disabled=False,  # default
            start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
            end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
            prefix_padding_ms=20,
            silence_duration_ms=500,  # docs: 500-800 ms recommended; the server default is about 800 ms
        ),
        # activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,  # or NO_INTERRUPTION
        # turn_coverage=types.TurnCoverage.TURN_INCLUDES_AUDIO_ACTIVITY_AND_ALL_VIDEO,  # default on 3.x/4 Live
    ),
    speech_config=types.SpeechConfig(
        voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Kore")
        ),
        language_code="en-IN",  # BCP-47. Supported on gemini-4-live and 3.8-live (not on 2.5).
    ),
    # thinking_config=types.ThinkingConfig(thinking_level="MINIMAL"),  # gemini-4-live: MINIMAL (default)/LOW/MEDIUM/HIGH; XHIGH not supported
    # media_resolution=types.MediaResolution.MEDIA_RESOLUTION_LOW,
    # proactivity=types.ProactivityConfig(proactive_audio=True, proactive_video=True),  # proactive audio is always on for 4-live
)


async def main():
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        ...


asyncio.run(main())
```
Other `LiveConnectConfig` fields in 3.7.0: `generation_config`, `temperature`, `top_p`, `top_k`, `max_output_tokens`, `seed`,
`safety_settings`, `history_config` (`initial_history_in_client_content`), `explicit_vad_signal`, `enable_affective_dialog` (2.5 only; **removed on 3.8/4**, leave it out), `translation_config`, `avatar_config`.

### 3.3 Sending
```python
# Audio chunk (raw PCM16 LE, 16 kHz mono)
await session.send_realtime_input(audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000"))
# Mic paused for more than 1 s (automatic VAD): flush cached audio
await session.send_realtime_input(audio_stream_end=True)
# Text (realtime path)
await session.send_realtime_input(text="Hello, how are you?")
# Image or video frame (JPEG/PNG, at most 1 fps)
await session.send_realtime_input(video=types.Blob(data=jpeg_bytes, mime_type="image/jpeg"))
# Manual VAD (automatic_activity_detection.disabled=True)
await session.send_realtime_input(activity_start=types.ActivityStart())
await session.send_realtime_input(activity_end=types.ActivityEnd())
# Ordered text turns / seeding history
await session.send_client_content(
    turns=[
        {"role": "user", "parts": [{"text": "What is the capital of France?"}]},
        {"role": "model", "parts": [{"text": "Paris"}]},
    ],
    turn_complete=False,
)
await session.send_client_content(
    turns={"role": "user", "parts": [{"text": "And Germany?"}]}, turn_complete=True
)
# gemini-4-live only: change instructions or tools mid-session
await session.send_context_update(system_instruction="Be concise.")
await session.send_context_update(tools=[...])  # tools=[] clears all tools
```
- Send **only one argument per `send_realtime_input` call**.
- On 3.x and 4 Live models, `send_client_content(turn_complete=True)` always interrupts any generation in progress. To seed history before streaming on 3.8/3.1, set `history_config.initial_history_in_client_content=True`.
- **Deprecated:** `session.send(...)` and `session.start_stream(...)`. Use `send_client_content`, `send_realtime_input` or `send_tool_response` instead.

### 3.4 Receiving (LiveServerMessage) **[fields verified offline]**
```python
async for (
    msg
) in session.receive():  # one model turn per iteration loop; call again for the next turn
    sc = msg.server_content
    if sc:
        if sc.model_turn:
            for (
                part
            ) in sc.model_turn.parts:  # handle ALL parts: one event can hold several parts (3.x/4)
                if part.inline_data:  # audio bytes, PCM16 24 kHz
                    play(part.inline_data.data)
        if sc.interrupted:  # barge-in: stop playback and clear the queue
            flush_playback()
        if sc.input_transcription:
            user_text(sc.input_transcription.text)
        if sc.output_transcription:
            model_text(sc.output_transcription.text)
        if sc.generation_complete:
            ...
        if sc.turn_complete:
            ...
        # With gemini-4-live at thinking_level LOW/MEDIUM/HIGH: check sc.interaction_status (IN_PROGRESS vs IDLE),
        # because turn_complete does not mean the model is idle.
    if msg.tool_call:
        responses = []
        for fc in msg.tool_call.function_calls:
            result = await dispatch(fc.name, **(fc.args or {}))
            responses.append(
                types.FunctionResponse(id=fc.id, name=fc.name, response={"result": result})
            )
        await session.send_tool_response(function_responses=responses)
    if msg.tool_call_cancellation:  # .ids of calls cancelled by an interruption
        cancel(msg.tool_call_cancellation.ids)
    if msg.session_resumption_update:
        u = (
            msg.session_resumption_update
        )  # fields: new_handle, resumable, last_consumed_client_message_index
        if u.resumable and u.new_handle:
            save_handle(u.new_handle)
    if msg.go_away is not None:
        log(msg.go_away.time_left)  # reconnect soon, passing the saved handle
    if msg.usage_metadata:
        log(msg.usage_metadata.total_token_count)
# Shortcuts: msg.data (concatenated inline audio bytes), msg.text
```
- Other `LiveServerContent` fields: `interim_input_transcription`, `turn_complete_reason`, `waiting_for_input`, `grounding_metadata`.
- Other `LiveServerMessage` fields: `setup_complete`, `voice_activity`, `voice_activity_detection_signal`.
- The Live API **does not handle tool calls automatically**. You must call `send_tool_response` yourself.
- For non-blocking functions you can add scheduling. The docs put it inside the response dict: `response={"result": "ok", "scheduling": "INTERRUPT"|"WHEN_IDLE"|"SILENT"}`. The SDK also has the field `types.FunctionResponse(..., scheduling=types.FunctionResponseScheduling.WHEN_IDLE)`. Scheduling is **not supported** when `thinking_level` is LOW, MEDIUM or HIGH.
- Live tool support on gemini-4-live: function calling and Google Search work. Maps, code execution and URL context do not.

## 4. Embeddings

Source: https://aistudio.google.com/docs/embeddings.md
- `gemini-embedding-2`: the default output is **3072** dimensions, and it uses MRL truncation. Recommended sizes are **768, 1536 or 3072**. Truncated sizes are auto-normalized (with `gemini-embedding-001` you must normalize them yourself). It accepts up to 8,192 input tokens, plus images (at most 6, PNG/JPEG), audio up to 180 s, video up to 120 s, and 1 PDF of up to 6 pages.
- **`task_type` is NOT supported on `gemini-embedding-2`.** Put the task in the text prefix instead:
  - Query: `task: search result | query: {text}` (other tasks: `question answering`, `fact checking`, `code retrieval`)
  - Document: `title: {title or "none"} | text: {text}`
  - Symmetric: `task: classification | query: ...`, `task: clustering | query: ...`, `task: sentence similarity | query: ...`
- `gemini-embedding-001` accepts `task_type` values: `SEMANTIC_SIMILARITY`, `CLASSIFICATION`, `CLUSTERING`, `RETRIEVAL_DOCUMENT`, `RETRIEVAL_QUERY`, `CODE_RETRIEVAL_QUERY`, `QUESTION_ANSWERING`, `FACT_VERIFICATION`.
- With embedding-2, a list of plain strings or parts in `contents` returns **one aggregated embedding**. Wrap each item in its own `types.Content` to get one embedding per item.
```python
from google import genai
from google.genai import types

client = genai.Client()

# gemini-embedding-2 (task in the text prefix)
r = client.models.embed_content(
    model="gemini-embedding-2",
    contents=[
        types.Content(parts=[types.Part.from_text(text=f"title: none | text: {d}")]) for d in docs
    ],
    config=types.EmbedContentConfig(output_dimensionality=768),
)
vectors = [e.values for e in r.embeddings]

# gemini-embedding-001 (task_type)
r = client.models.embed_content(
    model="gemini-embedding-001",
    contents=texts,
    config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT", output_dimensionality=768),
)
# async variant: await client.aio.models.embed_content(...)
```
`EmbedContentConfig` fields in 3.7.0: `task_type`, `title`, `output_dimensionality`, `mime_type`, `auto_truncate`, `document_ocr`, `audio_track_extraction`.

## 5. generate_content: image input and JSON output (legacy API, still supported)

Sources: https://aistudio.google.com/docs/image-understanding.md?generate-content=true, https://aistudio.google.com/docs/structured-output.md?generate-content=true, https://googleapis.github.io/python-genai/
```python
from pydantic import BaseModel
from google import genai
from google.genai import types


class Extract(BaseModel):
    skills: list[str]
    summary: str


client = genai.Client()
resp = await client.aio.models.generate_content(
    model="gemini-4-hydrogen",
    contents=[
        types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"),
        "Extract skills from this document.",
    ],
    config=types.GenerateContentConfig(
        response_mime_type="application/json",
        response_json_schema=Extract.model_json_schema(),  # current docs use this
        # response_schema=Extract,                          # still supported in the SDK (OpenAPI-subset Schema / Pydantic)
    ),
)
data = Extract.model_validate_json(
    resp.text
)  # with response_schema=<Pydantic>, resp.parsed also works
```
Inline request size is limited to **20 MB** in total. For larger files, use `client.files.upload(file=...)`.

The Interactions API equivalent (now the default per the docs):
```python
interaction = client.interactions.create(
    model="gemini-4-hydrogen",
    input=[
        {"type": "text", "text": "Caption this image."},
        {
            "type": "image",
            "data": base64.b64encode(image_bytes).decode(),
            "mime_type": "image/jpeg",
        },
    ],
    response_format={
        "type": "text",
        "mime_type": "application/json",
        "schema": Extract.model_json_schema(),
    },
)
interaction.output_text
```

## 6. TTS (generate_content)

Source: https://aistudio.google.com/docs/speech-generation.md?generate-content=true
- The `text` field is treated as a **verbatim transcript**. Put the delivery style in `speech_metadata.style`, and put inline vocal tags such as `<laugh>`, `<sigh>` or `<short pause>` in the text.
- **Output:** unary calls on 3.8 TTS return a **complete WAV file (RIFF header, 24 kHz, mono, 16-bit)**. Write the bytes straight to a `.wav` file and don't wrap them in a header yourself. Streaming chunks are **raw PCM at 24 kHz, mono, 16-bit**. To get headerless PCM from a unary call, use REST `responseFormat.audio.mimeType="AUDIO_L16"`; SDK support for this is still pending.
- **The 30 prebuilt voices:** Zephyr, Puck, Charon, Kore, Fenrir, Leda, Orus, Aoede, Callirrhoe, Autonoe, Enceladus, Iapetus, Umbriel, Algieba, Despina, Erinome, Algenib, Rasalgethi, Laomedeia, Achernar, Alnilam, Schedar, Gacrux, Pulcherrima, Achird, Zubenelgenubi, Vindemiatrix, Sadachbia, Sadaltager, Sulafat. More voices: `client.voices.list(type_=["prebuilt"])` (needs google-genai 2.25.0 or later).
```python
client = genai.Client(http_options={"api_version": "v1beta"})
resp = client.models.generate_content(
    model="gemini-3.8-flash-tts",  # or gemini-3.8-flash-lite-tts
    contents=[
        {
            "role": "user",
            "parts": [
                {
                    "text": "Have a wonderful day!",
                    "speech_metadata": {"style": "cheerful and friendly"},
                }
            ],
        }
    ],
    config={"response_modalities": ["AUDIO"], "speech_config": {"voice_config": {"voice": "Kore"}}},
    # the older form also works: {"voice_config": {"prebuilt_voice_config": {"voice_name": "Kore"}}}
)
wav_bytes = resp.candidates[0].content.parts[0].inline_data.data
# Multi-speaker: speech_config={"multi_speaker_voice_config": {"speaker_voice_configs": [
#   {"speaker": "Joe", "voice_config": {"prebuilt_voice_config": {"voice_name": "Puck"}}}, ...]}}
#   and set parts[i].speech_metadata.speaker on each part
# Streaming: client.models.generate_content_stream(...) returns raw PCM chunks
```

## 7. ADK (google-adk 2.16.0)

Sources: https://adk.dev/get-started/python/index.md, https://adk.dev/tools-custom/function-tools/index.md, https://adk.dev/deploy/agent-runtime/deploy/index.md

### 7.1 Agent and function tools
```python
# my_agent/agent.py
from google.adk.agents import (
    Agent,
)  # Agent is LlmAgent. The quickstart imports from google.adk.agents.llm_agent
from google.adk.tools import FunctionTool, ToolContext


def search_jobs(skill: str, city: str, limit: int = 5) -> dict:
    """Search open jobs. Args: skill: trade or skill. city: city name. limit: max results."""
    return {"status": "success", "jobs": [...]}


def remember(
    pref: str, tool_context: ToolContext
) -> dict:  # ToolContext is injected and hidden from the LLM
    tool_context.state["pref"] = pref
    return {"status": "ok"}


root_agent = Agent(
    model="gemini-4-hydrogen",  # quickstart uses "gemini-flash-latest"; a BaseLlm instance also works
    name="root_agent",
    description="Finds jobs.",
    instruction="Use search_jobs to answer.",
    tools=[
        search_jobs,
        FunctionTool(remember),
    ],  # plain functions are wrapped in FunctionTool automatically
)
```
- The schema is built from the function name, type hints, defaults and docstring. **The whole docstring becomes the tool description**, so describe the parameters inside it.
- A parameter is **optional only if it has a default**. `Optional[X]` without a default is still required.
- Return a dict, ideally with a `"status"` key. Any other return value is wrapped as `{"result": value}`.
- Pydantic model parameters are supported.
- Other LlmAgent fields include `output_schema`, `output_key`, `generate_content_config`, `sub_agents`, `before_model_callback`, `before_tool_callback` and `planner`.

### 7.2 How `adk web` / `adk run` find agents
Run `adk create my_agent` to generate this layout:
```
agents_dir/            <- run `adk web --port 8000` (or `adk run my_agent`) from HERE (the parent folder)
  my_agent/
    __init__.py        # contains: from . import agent
    agent.py           # defines root_agent
    .env               # GOOGLE_API_KEY=... (or GOOGLE_GENAI_USE_ENTERPRISE=TRUE, GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION)
```
The loader (`google/adk/cli/utils/agent_loader.py`) tries these in order:
1. `{name}.py` or `{name}/__init__.py`, looking for `app` (an `App`) first and then `root_agent`
2. `{name}/agent.py` with `root_agent`
3. `{name}/root_agent.yaml`

`adk web` is for development only.

### 7.3 Unit-testing without network: subclass BaseLlm with a fake **[verified offline with ADK 2.16.0]**
`BaseLlm` has one abstract method: `async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False) -> AsyncGenerator[LlmResponse, None]`.
ADK's own `google/adk/cli/agent_test_runner.py` uses the same `MockModel(BaseLlm)` pattern.
```python
from typing import AsyncGenerator
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types


class FakeLlm(BaseLlm):
    model: str = "fake"
    responses: list[LlmResponse] = []
    requests: list[LlmRequest] = []

    async def generate_content_async(
        self, llm_request, stream=False
    ) -> AsyncGenerator[LlmResponse, None]:
        self.requests.append(llm_request)
        yield self.responses[len(self.requests) - 1]


fake = FakeLlm(
    responses=[
        LlmResponse(
            content=types.Content(
                role="model",
                parts=[
                    types.Part.from_function_call(
                        name="search_jobs", args={"skill": "plumber", "city": "Pune"}
                    )
                ],
            )
        ),
        LlmResponse(content=types.Content(role="model", parts=[types.Part(text="Found 2 jobs.")])),
    ]
)
agent = root_agent.clone(update={"model": fake})  # or build Agent(model=fake, ...)


async def test_agent():
    runner = InMemoryRunner(agent=agent, app_name="test_app")
    s = await runner.session_service.create_session(app_name="test_app", user_id="u")
    events = [
        e
        async for e in runner.run_async(
            user_id="u",
            session_id=s.id,
            new_message=types.Content(role="user", parts=[types.Part(text="plumber jobs in Pune")]),
        )
    ]
    # events contain: the function_call, the function_response (the real tool ran), and the final text. len(fake.requests) == 2
```
- `InMemoryRunner(agent=..., app_name=..., plugins=..., app=...)`
- `Runner.run_async(*, user_id, session_id, new_message, state_delta=None, run_config=None, ...)`
- Use `event.is_final_response()` to find the final answer.
- The fake logs "Skipping missing token usage metadata". This message does no harm.
- `adk test` and `adk eval` also exist. See https://adk.dev/evaluate/index.md.

### 7.4 Deploy to Agent Runtime (formerly Agent Engine)
CLI (https://adk.dev/deploy/agent-runtime/deploy/index.md):
```bash
adk deploy agent_engine --project=$PROJECT_ID --region=us-central1 --display_name="My Agent" my_agent
# To redeploy to an existing instance, add --agent_engine_id=RESOURCE_ID
```
SDK (https://docs.cloud.google.com/gemini-enterprise-agent-platform/build/runtime/quickstart-adk, updated 2026-12-04):
```python
# pip install --upgrade "google-cloud-aiplatform[agent_engines,adk]>=1.112"
import vertexai
from vertexai import agent_engines, types

client = vertexai.Client(project="PROJECT_ID", location="us-central1")
app = agent_engines.AdkApp(agent=root_agent)
async for ev in app.async_stream_query(
    user_id="u1", message="hi"
):  # local test, in-memory sessions
    print(ev)
remote_agent = client.agent_engines.create(
    agent=app,
    config={
        "requirements": ["google-cloud-aiplatform[agent_engines,adk]"],
        "staging_bucket": "gs://BUCKET",
        "identity_type": types.IdentityType.AGENT_IDENTITY,
    },
)
async for ev in remote_agent.async_stream_query(user_id="u1", message="hi"):
    ...
remote_agent.delete(force=True)
```
- Before deploying, enable `aiplatform.googleapis.com` and `cloudresourcemanager.googleapis.com`.
- Resource name: `projects/P/locations/L/reasoningEngines/ID`.
- REST endpoint: `https://L-aiplatform.googleapis.com/v1/projects/P/locations/L/reasoningEngines/ID:query`.
- Watch the genai version conflict described in section 1.

### 7.5 Register in Gemini Enterprise
Source: https://docs.cloud.google.com/gemini/enterprise/docs/register-and-manage-an-adk-agent

**Prerequisites**
- Gemini Enterprise Admin role.
- Discovery Engine API enabled.
- An existing Gemini Enterprise app.
- The agent hosted on Agent Runtime.
- If the agent lives in a different project, grant cross-project permissions.
- Registration uses 1 unit of the daily agent-creation quota, which depends on licenses (429 `RESOURCE_EXHAUSTED` if exceeded).

**Console steps**
1. Open Cloud console, go to Gemini Enterprise, and select your app.
2. Click **Agents**, then **Add agent**, then **Custom agent via Agent Runtime**, and click **Add**.
3. Optional: add OAuth authorizations. Use the redirect URI `https://vertexaisearch.cloud.google.com/static/oauth/oauth.html`.
4. Click **Next**. Enter the Agent name and a description (an LLM uses the description to decide when to route to the agent).
5. Enter the resource path `projects/PROJECT_ID/locations/LOCATION/reasoningEngines/RESOURCE_ID`, then click **Create**.

**REST:**
```bash
curl -X POST -H "Authorization: Bearer $(gcloud auth print-access-token)" -H "Content-Type: application/json" \
 -H "X-Goog-User-Project: PROJECT_ID" \
 "https://ENDPOINT_LOCATION-discoveryengine.googleapis.com/v1alpha/projects/PROJECT_ID/locations/global/collections/default_collection/engines/APP_ID/assistants/default_assistant/agents" \
 -d '{"displayName":"DISPLAY_NAME","description":"DESCRIPTION",
      "adkAgentDefinition":{"provisionedReasoningEngine":{"reasoningEngine":"projects/PROJECT_ID/locations/RESOURCE_LOCATION/reasoningEngines/RESOURCE_ID"}}}'
# ENDPOINT_LOCATION: us | eu | global. Optional: "authorizationConfig":{"toolAuthorizations":["projects/PROJECT_NUMBER/locations/global/authorizations/AUTH_ID"]}
```
The Japanese version of the page also notes that the Discovery Engine service account needs the Vertex AI User and Vertex AI Viewer roles.

## 8. Vertex AI Search, now "Agent Search" (google-cloud-discoveryengine)

Sources: https://docs.cloud.google.com/generative-ai-app-builder/docs/create-data-store-es, .../prepare-data, .../preview-search-results

**JSONL for Cloud Storage import** (`data_schema="document"`). Each line is one document:
```json
{"id":"doc-2","structData":{"title":"test_doc_2","color_theme":"red"},"content":{"mimeType":"application/pdf","uri":"gs://bucket/doc2.pdf"}}
```
- `content` is optional for metadata-only documents.
- `jsonData` takes an escaped JSON string instead of `structData`.
- Structured-only data: use `data_schema="custom"`, with one plain JSON object per line (NDJSON) and an auto-detected or supplied schema.
- `data_schema` values: `document` (default), `custom`, `content`, `csv`.
- Limits: files under 2 GB, rows under 1 MB, at most 1,000 files per import.

```python
from google.cloud import discoveryengine_v1 as discoveryengine
from google.api_core.client_options import ClientOptions

opts = (
    ClientOptions(api_endpoint=f"{location}-discoveryengine.googleapis.com")
    if location != "global"
    else None
)

# Create a data store
ds_client = discoveryengine.DataStoreServiceClient(client_options=opts)
op = ds_client.create_data_store(
    request=discoveryengine.CreateDataStoreRequest(
        parent=ds_client.collection_path(
            project=project_id, location=location, collection="default_collection"
        ),
        data_store_id=data_store_id,
        data_store=discoveryengine.DataStore(
            display_name="Jobs",
            industry_vertical=discoveryengine.IndustryVertical.GENERIC,
            solution_types=[discoveryengine.SolutionType.SOLUTION_TYPE_SEARCH],
            content_config=discoveryengine.DataStore.ContentConfig.NO_CONTENT,  # structured only; CONTENT_REQUIRED if docs have files
        ),
    )
)
op.result()

# Import JSONL from GCS
doc_client = discoveryengine.DocumentServiceClient(client_options=opts)
op = doc_client.import_documents(
    request=discoveryengine.ImportDocumentsRequest(
        parent=doc_client.branch_path(
            project=project_id, location=location, data_store=data_store_id, branch="default_branch"
        ),
        gcs_source=discoveryengine.GcsSource(
            input_uris=["gs://bucket/jobs.jsonl"], data_schema="document"
        ),
        reconciliation_mode=discoveryengine.ImportDocumentsRequest.ReconciliationMode.INCREMENTAL,  # or FULL
    )
)
op.result()

# Search
from google.protobuf.json_format import MessageToDict

client = discoveryengine.SearchServiceClient(
    client_options=opts
)  # SearchServiceAsyncClient for FastAPI
serving_config = f"projects/{project_id}/locations/{location}/collections/default_collection/engines/{engine_id}/servingConfigs/default_config"
# Searching a data store directly also works: .../dataStores/{data_store_id}/servingConfigs/default_config
#   (helper: client.serving_config_path(project, location, data_store, serving_config))
pager = client.search(
    discoveryengine.SearchRequest(
        serving_config=serving_config,
        query="plumber pune",
        page_size=10,
        filter='city: ANY("Pune")',  # optional; fields must be marked filterable in the schema
        query_expansion_spec=discoveryengine.SearchRequest.QueryExpansionSpec(
            condition=discoveryengine.SearchRequest.QueryExpansionSpec.Condition.AUTO
        ),
        spell_correction_spec=discoveryengine.SearchRequest.SpellCorrectionSpec(
            mode=discoveryengine.SearchRequest.SpellCorrectionSpec.Mode.AUTO
        ),
    )
)
for result in pager:  # SearchResponse.SearchResult
    doc = result.document  # .id, .struct_data, .derived_struct_data
    data = MessageToDict(doc._pb.struct_data)  # plain dict, including nested values
```
- **[verified offline]** `doc.struct_data` is a proto-plus `MapComposite` (a protobuf Struct). `dict(doc.struct_data)` only converts the top level, because nested objects stay `MapComposite`. Use `MessageToDict(doc._pb.struct_data)` to convert everything.
- For website or unstructured results, snippets and links come back in `derived_struct_data`.
- `content_search_spec` (snippets and summaries) applies only to unstructured data.

## 9. Cloud Run (FastAPI with WebSockets)

Sources: https://docs.cloud.google.com/run/docs/triggering/websockets, .../configuring/session-affinity, .../configuring/request-timeout, .../configuring/services/secrets, .../configuring/min-instances, .../deploying-source-code, .../continuous-deployment

- **WebSockets:** supported with no extra setup. Each WebSocket is a long HTTP request and is **subject to the request timeout: default 5 min, max 60 min (3600 s)**.
  - Clients must be able to reconnect.
  - Session affinity is **best effort**, so keep shared state outside the instance (Redis/Memorystore Pub/Sub, Firestore).
  - Any instance with an open WebSocket is active and billed on instance-based billing.
  - Concurrency can go up to 1,000 per instance. Raise it above the default if your app can handle the load.
- **Secrets:** `--set-secrets=ENV=SECRET:VERSION` replaces every existing secret mapping. `--update-secrets` adds to or changes the existing ones. `VERSION` can be `latest` or a number. You can mount a file with `/path=SECRET:VERSION`. The service account needs `roles/secretmanager.secretAccessor`.
- **Min instances:** `--min-instances N` is the revision-level setting. `--min N` is the service-level setting (`default` clears it).

**Deploy from source:**
- If the folder has a Dockerfile, it is used. Otherwise Google Cloud buildpacks build the image with Cloud Build into Artifact Registry.
- For Python, include `requirements.txt`, and set the start command with a Procfile, Dockerfile or entrypoint, for example `uvicorn main:app --host 0.0.0.0 --port $PORT`.
- Enable the Cloud Build API first.

```bash
gcloud run deploy kaam-api --source . --region us-central1 \
  --allow-unauthenticated \
  --timeout=3600 \
  --session-affinity \
  --min-instances=1 \
  --concurrency=80 \
  --set-secrets=GEMINI_API_KEY=gemini-api-key:latest \
  --set-env-vars=GOOGLE_CLOUD_PROJECT=PROJECT_ID
```

**Continuous deployment from GitHub (console):**
1. In Cloud Run, click **Connect repository** (for an existing service: open the service, go to the **Source** tab, and click **Connect to repo**).
2. Choose **Cloud Build**, which uses the Cloud Build GitHub app, or **Developer Connect**, which also supports GitLab and Bitbucket.
3. Pick the repository and a branch regex.
4. Choose the build type: Dockerfile with its source location, or buildpacks with a build context and an optional entrypoint (example: `gunicorn -p :8080 main:app`).
5. Click **Save**. This creates a Cloud Build trigger that runs on every push to the branch.

Roles needed: Cloud Build Editor, plus the Cloud Build Service Account role.

## 10. Deprecations and gotchas summary
- `gemini-2.5-flash`: deprecated, routes to `gemini-3.5-flash-lite` since 2026-12-01.
- `gemini-2.5-pro`: routes to `gemini-3.8-flash`.
- `gemini-4-argon`: routes to `gemini-4-carbon` from 2026-12-15.
- 2.5 TTS previews: shut down 2026-12-18.
- `gemini-2.5-flash-native-audio-preview-12-2025`: shuts down 2027-03-31.
- Half-cascade Live models (`gemini-live-2.5-flash-preview`, `gemini-2.0-flash-live-001`): shut down 2025-12-09.
- `text-embedding-004` and `embedding-001`: shut down.
- `task_type` does not work with `gemini-embedding-2`. Use the text prefixes from section 4.
- Live API: `session.send()` and `start_stream()` are deprecated. `enable_affective_dialog` is removed on 3.8/4 Live. `proactive_audio=False` is an error on 3.8/4 Live. On 4 Live, `thinking_budget` and `XHIGH` are not supported.
- `generateContent` is labelled legacy; the docs now recommend `client.interactions.create(...)`.
- `google-generativeai` is deprecated. Use `google-genai`.
- `GOOGLE_GENAI_USE_VERTEXAI` is now legacy. Use `GOOGLE_GENAI_USE_ENTERPRISE`.
- Product renames: Vertex AI is now Agent Platform, Agent Engine is now Agent Runtime, and Vertex AI Search is now Agent Search (the APIs and packages are unchanged).
