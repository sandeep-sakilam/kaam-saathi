"""One place that builds a `google-genai` client: Gemini API key, or Vertex AI.

With `GEMINI_VERTEX_PROJECT` set, every Gemini call (Live, text, vision, embeddings) goes
through Vertex AI in that project with Application Default Credentials (on Cloud Run, the
service account), billed to the project's Cloud Billing account. Otherwise the API key is used.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class VertexTarget:
    project: str
    location: str = "global"


def make_client(api_key: str, vertex: VertexTarget | None = None, api_version: str = "") -> Any:
    from google import genai

    if vertex is not None:
        return genai.Client(vertexai=True, project=vertex.project, location=vertex.location)
    if api_version:
        return genai.Client(api_key=api_key, http_options={"api_version": api_version})
    return genai.Client(api_key=api_key)
