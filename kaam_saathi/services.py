"""Adapter wiring: picks real or mock adapters from settings and holds them for the app."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from typing import Any

from kaam_saathi.bus import EventBus
from kaam_saathi.cmms.db_cmms import DbCmms
from kaam_saathi.cmms.interface import Cmms
from kaam_saathi.cmms.rest_cmms import RestCmms
from kaam_saathi.cmms.tools import AgentTools
from kaam_saathi.db import Database
from kaam_saathi.gemini.text import GeminiText, MockText, TextModel
from kaam_saathi.guards import LiveGuard
from kaam_saathi.knowledge.embeddings import Embedder, GeminiEmbedder, MockEmbedder
from kaam_saathi.knowledge.service import KnowledgeService
from kaam_saathi.knowledge.vertex import DiscoveryEngineSearch, VertexSearchRetriever
from kaam_saathi.live import instructions
from kaam_saathi.live.adapter import LiveAdapter
from kaam_saathi.live.bridge import BridgeContext, BridgeLimits
from kaam_saathi.live.mock_live import MockLiveAdapter
from kaam_saathi.settings import Settings
from kaam_saathi.vision import GeminiVision, MachineRef, MockVision, Reading, VisionReader

log = logging.getLogger(__name__)


@dataclass
class Services:
    settings: Settings
    db: Database
    text: TextModel
    embedder: Embedder | None
    knowledge: KnowledgeService
    bus: EventBus
    cmms: Cmms
    tools: AgentTools
    extra: dict[str, Any] = field(default_factory=dict)
    # Live sessions open right now (id -> info), kept by the bridges; read by the console.
    active_sessions: dict[str, dict[str, Any]] = field(default_factory=dict)
    guard: LiveGuard = field(default_factory=LiveGuard)

    def mock_live(self) -> LiveAdapter:
        return MockLiveAdapter(self.settings.scripted_word_delay)

    def live_adapter(self, want_live: bool = True) -> LiveAdapter:
        """Gemini Live when a key is set and live is wanted, else the scripted mock."""
        s = self.settings
        if want_live and s.gemini_key_set:
            from kaam_saathi.live.gemini_live import GeminiLiveAdapter

            return GeminiLiveAdapter(
                s.gemini_api_key,
                s.gemini_live_model,
                voice=s.gemini_live_voice,
                tool_behavior=s.live_tool_behavior,
                language_code=s.live_language_code,
                vertex=s.gemini_live_vertex,
            )
        return self.mock_live()

    def vision(self) -> VisionReader:
        """Photo reader (K09): Gemini when a key is set, else the demo-photo mock."""
        reader: VisionReader | None = self.extra.get("vision")
        if reader is None:
            machines = [
                MachineRef(m.id, m.name, m.model, m.oem, list(m.error_codes))
                for m in self.cmms.list_machines()
            ]
            if self.text.is_mock:
                reader = MockVision(machines)
            else:
                reader = GeminiVision(self.text, machines)
            self.extra["vision"] = reader
        return reader

    async def read_image(self, data: bytes, mime_type: str) -> Reading:
        return await self.vision().read(data, mime_type)

    def system_instruction(self) -> str:
        return instructions.render(self.cmms.list_machines())

    def bridge_context(self) -> BridgeContext:
        from kaam_saathi.cmms.tools import TOOL_SPECS

        return BridgeContext(
            tools_call=self.tools.call,
            db_session=self.db.session,
            subscribe=self.bus.subscribe,
            system_instruction=self.system_instruction,
            tool_specs=TOOL_SPECS,
            fallback_adapter=self.mock_live,
            publish=self.bus.publish,
            active=self.active_sessions,
            read_image=self.read_image,
        )

    def bridge_limits(self) -> BridgeLimits:
        return BridgeLimits(
            max_session_s=self.settings.session_max_seconds,
            idle_s=self.settings.session_idle_seconds,
        )

    def adapters(self) -> dict[str, dict[str, str]]:
        """Which adapters are real or mock (no secrets), for /api/status."""
        s = self.settings
        return {
            "gemini": {
                "status": "configured" if s.gemini_key_set else "key not set",
                "mode": s.mode,
                "backend": "vertex-ai" if s.gemini_vertex else "api-key",
            },
            "live": {
                "adapter": "gemini-live" if s.gemini_key_set else "mock-live",
                "model": s.gemini_live_model if s.gemini_key_set else "scripted-demo",
                "instructions_version": instructions.version(),
            },
            "text_model": {
                "adapter": "mock" if self.text.is_mock else "gemini",
                "model": self.text.name,
            },
            "embeddings": {
                "adapter": (
                    "none"
                    if self.embedder is None
                    else ("mock" if isinstance(self.embedder, MockEmbedder) else "gemini")
                ),
                "model": self.embedder.name if self.embedder else "",
            },
            "retriever": {
                "adapter": self.knowledge.retriever_name,
                "vertex": (
                    f"data store {s.vertex_search_data_store} ({s.vertex_search_location})"
                    if s.vertex_configured
                    else "not configured"
                ),
            },
            "vision": {
                "adapter": "mock" if self.text.is_mock else "gemini",
                "model": "demo photos only" if self.text.is_mock else self.text.name,
            },
            "cmms": {"adapter": self.cmms.name},
            "database": {"adapter": self.db.dialect},
        }

    def caps(self) -> dict[str, Any]:
        """Public-link caps and current usage (for /api/status)."""
        g = self.guard
        return {
            "live_max_concurrent": g.max_concurrent,
            "live_sessions_per_ip_hour": g.per_ip_per_hour,
            "session_max_seconds": g.session_max_seconds,
            "live_daily_minutes": g.daily_minutes,
            "live_active": g.active(),
            "live_minutes_used_today": round(g.used_seconds() / 60, 1),
        }


def vertex_retriever(settings: Settings, knowledge: KnowledgeService) -> VertexSearchRetriever:
    """Vertex AI Search over the exported passages, falling back to the local index."""
    search = DiscoveryEngineSearch(
        settings.vertex_search_project,
        settings.vertex_search_location,
        settings.vertex_search_data_store,
        settings.vertex_search_engine,
    )
    local = "hybrid" if knowledge.embedder is not None else "lexical"
    return VertexSearchRetriever(
        search, chunks=lambda: knowledge.chunks, fallback=lambda: knowledge.retriever(local)
    )


def build_services(settings: Settings, db: Database) -> Services:
    text: TextModel
    embedder: Embedder | None
    if settings.gemini_key_set:
        text = GeminiText(
            settings.gemini_api_key, settings.gemini_text_model, settings.gemini_vertex
        )
        embedder = GeminiEmbedder(
            settings.gemini_api_key,
            settings.gemini_embedding_model,
            settings.embedding_dim,
            settings.gemini_vertex,
        )
        dense_threshold = settings.dense_threshold
    else:
        text = MockText()
        embedder = MockEmbedder() if settings.retriever == "hybrid" else None
        dense_threshold = 1.1  # mock vectors are not semantic: never "relevant" on their own
    knowledge = KnowledgeService(
        db, embedder=embedder, retriever=settings.retriever_name, dense_threshold=dense_threshold
    )
    if settings.vertex_configured:
        knowledge.vertex = vertex_retriever(settings, knowledge)
    cmms: Cmms
    if settings.cmms_adapter == "rest" and settings.cmms_base_url:
        cmms = RestCmms(settings.cmms_base_url, settings.cmms_api_token)
    else:
        cmms = DbCmms(db)
    bus = EventBus()
    tools = AgentTools(db, cmms, knowledge, bus)
    return Services(
        settings=settings,
        db=db,
        text=text,
        embedder=embedder,
        knowledge=knowledge,
        bus=bus,
        cmms=cmms,
        tools=tools,
        guard=LiveGuard(
            max_concurrent=settings.live_max_concurrent,
            per_ip_per_hour=settings.live_sessions_per_ip_hour,
            daily_minutes=settings.live_daily_minutes,
            session_max_seconds=settings.session_max_seconds,
        ),
    )


def start_indexing(services: Services, background: bool = True) -> None:
    """Chunk unindexed sources now; compute embeddings (network) in the background."""
    services.knowledge.ensure_indexed()
    if services.embedder is None:
        return

    def embed() -> None:
        try:
            n = services.knowledge.embed_missing()
            if n:
                log.info("embedded %d chunks with %s", n, services.embedder.name)  # type: ignore[union-attr]
        except Exception as exc:
            log.warning("embedding failed, lexical retrieval only for now: %s", exc)

    if background:
        threading.Thread(target=embed, name="embed-chunks", daemon=True).start()
    else:
        embed()
