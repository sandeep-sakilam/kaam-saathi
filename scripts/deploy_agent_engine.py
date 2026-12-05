#!/usr/bin/env python3
"""Deploy the Kaam-Saathi Desk ADK agent to Vertex AI Agent Engine (K14).

Run by the project owner, never by CI or the build session. It needs gcloud application
default credentials (`gcloud auth application-default login`) and the Vertex AI SDK:

  uv run --with "google-cloud-aiplatform[agent_engines,adk]==2.11.0" \\
      python scripts/deploy_agent_engine.py --staging-bucket gs://BUCKET --yes

It packages `kaam_saathi/` (the same knowledge engine, plant data and tools as the voice app)
and `agent/kaam_saathi_desk/`, creates (or with --update, updates) the Agent Engine
resource, and prints its resource path for Gemini Enterprise registration:

  projects/PROJECT_NUMBER/locations/REGION/reasoningEngines/RESOURCE_ID

No API key is uploaded: on Agent Engine the agent calls Gemini through Vertex AI with the
service identity. --dry-run builds the bundle and prints the configuration without calling
Google Cloud. Test the deployed agent before registering it:

  uv run --with "google-cloud-aiplatform[agent_engines,adk]==2.11.0" \\
      python scripts/deploy_agent_engine.py --ask RESOURCE_PATH
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import os
import shutil
import sys
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build" / "agent_engine"
PROJECT = "gen-lang-client-0059985826"
REGION = "asia-south1"
DISPLAY_NAME = "Kaam-Saathi Desk"
DESCRIPTION = (
    "Maintenance knowledge for engineers and managers: fault trends and fixes, pending "
    "approvals, spares below reorder level and SOP drafts, from the plant's manuals, SOPs, "
    "tickets, wiki and team chats."
)
SDK = "google-cloud-aiplatform[agent_engines,adk]==2.11.0"
# Agent Engine (Agent Runtime) regions, from the "agent locations" page of the Google Cloud docs.
SUPPORTED_REGIONS = (
    "us-east1 us-east4 us-west1 us-central1 europe-west1 europe-west2 europe-west3 "
    "europe-west4 europe-west6 europe-west8 europe-southwest1 asia-east1 asia-east2 "
    "asia-northeast1 asia-northeast3 asia-south1 asia-southeast1 asia-southeast2 "
    "australia-southeast2 me-west1 northamerica-northeast1 northamerica-northeast2 "
    "southamerica-east1"
).split()


def requirements() -> list[str]:
    """The app's runtime dependencies plus the SDK, pinned to the versions built locally."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    reqs = [d for d in project["dependencies"] if not d.lower().startswith(("uvicorn", "fastapi"))]
    reqs.append(SDK)
    for pkg in ("google-adk", "cloudpickle"):
        try:
            reqs.append(f"{pkg}=={md.version(pkg)}")
        except md.PackageNotFoundError:
            reqs.append(pkg)
    return reqs


def stage() -> list[str]:
    """Copy the code the agent imports into build/agent_engine (paths kept relative there)."""
    if BUILD.exists():
        shutil.rmtree(BUILD)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "static")
    shutil.copytree(ROOT / "kaam_saathi", BUILD / "kaam_saathi", ignore=ignore)
    shutil.copytree(ROOT / "agent" / "kaam_saathi_desk", BUILD / "kaam_saathi_desk", ignore=ignore)
    (BUILD / "agent").mkdir()
    shutil.copy(ROOT / "agent" / "instructions.md", BUILD / "agent" / "instructions.md")
    return ["kaam_saathi", "kaam_saathi_desk", "agent"]


def env_vars(args: argparse.Namespace) -> dict[str, str]:
    return {
        "GOOGLE_GENAI_USE_VERTEXAI": "TRUE",
        "GOOGLE_CLOUD_LOCATION": args.model_location,  # where the Gemini model is called
        "DESK_AGENT_MODEL": args.model,
        "DATABASE_URL": args.database_url,
        "SEED_DEMO": "true",
        "APP_ENV": "production",
        "LOG_FORMAT": "json",
    }


def config(args: argparse.Namespace, packages: list[str]) -> dict[str, Any]:
    return {
        "display_name": DISPLAY_NAME,
        "description": DESCRIPTION,
        "staging_bucket": args.staging_bucket,
        "requirements": requirements(),
        "extra_packages": packages,
        "env_vars": env_vars(args),
        "gcs_dir_name": "kaam-saathi-desk",
        "min_instances": 1,
        "max_instances": args.max_instances,
        "labels": {"app": "kaam-saathi", "component": "desk-agent"},
    }


def client_and_app(project: str, region: str, agent: Any) -> tuple[Any, Any, str]:
    """Current SDK (`agentplatform`, client.runtimes) or the older `vertexai` client."""
    try:
        import agentplatform  # type: ignore[import-not-found]
        from agentplatform.frameworks import AdkApp  # type: ignore[import-not-found]

        client = agentplatform.Client(project=project, location=region)
        return client.runtimes, AdkApp(agent=agent, enable_tracing=True), "agentplatform"
    except ImportError:
        import vertexai  # type: ignore[import-not-found]
        from vertexai import agent_engines  # type: ignore[import-not-found]

        client = vertexai.Client(project=project, location=region)
        app = agent_engines.AdkApp(agent=agent, enable_tracing=True)
        return client.agent_engines, app, "vertexai"


DESK_QUESTIONS = (
    "Which machines had the most E-42 faults this month and what fixed them?",
    "Summarise open approvals for Line 3",
    "Draft an SOP update from last week's captured fixes",
    "Which spares are below their reorder level for critical machines?",
)


def ask(project: str, region: str, resource: str, question: str) -> int:
    """Smoke test of the deployed agent (one Gemini call per model turn on Vertex AI)."""
    import asyncio

    try:
        import agentplatform

        remote = agentplatform.Client(project=project, location=region).runtimes.get(name=resource)
    except ImportError:
        import vertexai

        remote = vertexai.Client(project=project, location=region).agent_engines.get(name=resource)

    async def run() -> None:
        print(f"Q: {question}")
        async for event in remote.async_stream_query(message=question, user_id="desk-smoke"):
            for part in (event.get("content") or {}).get("parts") or []:
                if part.get("function_call"):
                    print(f"  [tool] {part['function_call'].get('name')}")
                elif part.get("text"):
                    print(part["text"], end="")
        print()

    asyncio.run(run())
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--project", default=os.environ.get("GOOGLE_CLOUD_PROJECT", PROJECT))
    ap.add_argument(
        "--region",
        default=os.environ.get("AGENT_ENGINE_REGION", REGION),
        help=f"Agent Engine region (default {REGION})",
    )
    ap.add_argument(
        "--staging-bucket",
        default=os.environ.get("AGENT_ENGINE_STAGING_BUCKET", ""),
        help="gs:// bucket for the upload (default gs://PROJECT-kaam-saathi-agent)",
    )
    ap.add_argument(
        "--model",
        default=os.environ.get("DESK_AGENT_MODEL", ""),
        help="Gemini model on Vertex AI (default: GEMINI_TEXT_MODEL from settings)",
    )
    ap.add_argument(
        "--model-location",
        default=os.environ.get("DESK_MODEL_LOCATION", "global"),
        help="Vertex AI location for model calls (default global)",
    )
    ap.add_argument(
        "--database-url",
        default="sqlite:////tmp/kaam_saathi_desk.db",
        help="plant database (default: the demo plant, seeded in the container)",
    )
    ap.add_argument("--max-instances", type=int, default=2)
    ap.add_argument(
        "--update",
        metavar="RESOURCE",
        default="",
        help="update this existing resource instead of creating a new one",
    )
    ap.add_argument(
        "--ask",
        metavar="RESOURCE",
        default="",
        help="send --question to an already deployed agent and print the answer",
    )
    ap.add_argument("--question", default=DESK_QUESTIONS[0])
    ap.add_argument("--dry-run", action="store_true", help="stage and print; no cloud calls")
    ap.add_argument("--yes", action="store_true", help="deploy without asking")
    args = ap.parse_args()

    if args.ask:
        return ask(args.project, args.region, args.ask, args.question)
    if args.region not in SUPPORTED_REGIONS:
        print(
            f"Agent Engine does not run in {args.region}; choose one of: "
            f"{', '.join(SUPPORTED_REGIONS)}"
        )
        return 2
    args.staging_bucket = args.staging_bucket or f"gs://{args.project}-kaam-saathi-agent"
    if not args.staging_bucket.startswith("gs://"):
        print("--staging-bucket must start with gs://")
        return 2
    if not args.model:
        sys.path.insert(0, str(ROOT))
        from kaam_saathi.settings import Settings

        args.model = Settings(_env_file=None).gemini_text_model  # type: ignore[call-arg]

    packages = stage()
    cfg = config(args, packages)
    shown = {k: v for k, v in cfg.items() if k != "requirements"}
    print(
        f"project {args.project}, region {args.region}, model {args.model} ({args.model_location})"
    )
    print(f"config: {shown}")
    print(f"requirements: {len(cfg['requirements'])} packages, staged in {BUILD.relative_to(ROOT)}")
    if args.dry_run:
        return 0
    if (
        not args.yes
        and input(f"Deploy '{DISPLAY_NAME}' to Agent Engine? [y/N] ").strip().lower() != "y"
    ):
        print("cancelled")
        return 1

    os.chdir(BUILD)  # extra_packages are relative to the working directory
    sys.path.insert(0, str(BUILD))
    os.environ["DESK_AGENT_MODEL"] = args.model
    from kaam_saathi_desk.agent import root_agent  # type: ignore[import-not-found]

    runtimes, app, sdk = client_and_app(args.project, args.region, root_agent)
    print(f"deploying with the {sdk} SDK (this takes several minutes)...")
    if args.update:
        remote = runtimes.update(name=args.update, agent=app, config=cfg)
    else:
        remote = runtimes.create(agent=app, config=cfg)
    name = remote.api_resource.name
    print("\nAgent Engine resource (reasoning engine) path:")
    print(name)
    print("\nNext: register it in Gemini Enterprise (docs/GEMINI_ENTERPRISE.md):")
    print(f"  REASONING_ENGINE={name} scripts/register_gemini_enterprise.sh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
