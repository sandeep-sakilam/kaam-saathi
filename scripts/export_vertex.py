"""Export the knowledge passages to JSONL for a Vertex AI Search data store (K13).

Each passage becomes one structured document (`data_schema="document"`) whose `structData`
holds the text, citation label, source, type, language, machine and safety flag, so search
results map back to the same passages and citations the app uses.

    uv run python scripts/export_vertex.py                     # write build/vertex/*.jsonl
    uv run python scripts/export_vertex.py --database-url "$DATABASE_URL"   # a real plant DB

Upload and import are steps for the owner (see docs/VERTEX_SEARCH.md). With --yes this script
can do them too: --upload gs://BUCKET/kaam-saathi/passages.jsonl copies the file with gcloud,
and --import-to DATA_STORE imports it (google-cloud-discoveryengine, Application Default
Credentials). Without --yes it only prints the commands.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kaam_saathi.db import Database  # noqa: E402
from kaam_saathi.demo.seed import seed_if_empty  # noqa: E402
from kaam_saathi.knowledge.service import KnowledgeService  # noqa: E402
from kaam_saathi.knowledge.vertex import document  # noqa: E402

DEFAULT_OUT = ROOT / "build" / "vertex" / "kaam-saathi-passages.jsonl"
DEFAULT_PROJECT = "gen-lang-client-0059985826"


def export(database_url: str, out: Path) -> dict[str, int]:
    db = Database(database_url)
    db.create_all()
    seed_if_empty(db)
    ks = KnowledgeService(db)
    ks.ensure_indexed()
    out.parent.mkdir(parents=True, exist_ok=True)
    ids: set[str] = set()
    with out.open("w", encoding="utf-8") as f:
        for chunk in ks.chunks:
            doc = document(chunk)
            if doc["id"] in ids:
                raise SystemExit(f"duplicate document id {doc['id']} (chunk {chunk.id})")
            ids.add(doc["id"])
            line = json.dumps(doc, ensure_ascii=False)
            if len(line.encode()) > 1_000_000:
                raise SystemExit(f"passage {chunk.id} is over the 1 MB row limit")
            f.write(line + "\n")
    sources = len({c.source_id for c in ks.chunks})
    return {"documents": len(ids), "sources": sources, "bytes": out.stat().st_size}


def import_documents(project: str, location: str, data_store: str, gcs_uri: str) -> str:
    from google.api_core.client_options import ClientOptions
    from google.cloud import discoveryengine_v1 as de

    opts = (
        ClientOptions(api_endpoint=f"{location}-discoveryengine.googleapis.com")
        if location != "global"
        else None
    )
    client = de.DocumentServiceClient(client_options=opts)
    parent = client.branch_path(
        project=project, location=location, data_store=data_store, branch="default_branch"
    )
    op = client.import_documents(
        request=de.ImportDocumentsRequest(
            parent=parent,
            gcs_source=de.GcsSource(input_uris=[gcs_uri], data_schema="document"),
            reconciliation_mode=de.ImportDocumentsRequest.ReconciliationMode.FULL,
        )
    )
    print(f"import started: {op.operation.name}; waiting (a few minutes)…")
    result = op.result(timeout=1800)
    errors = list(result.error_samples)
    return f"imported; {len(errors)} error samples" + (f": {errors[:3]}" if errors else "")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--database-url", default="sqlite://", help="default: the demo plant in memory")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--upload", default="", help="gs://BUCKET/path.jsonl to copy the file to")
    ap.add_argument("--import-to", default="", metavar="DATA_STORE", help="data store id")
    ap.add_argument("--project", default=DEFAULT_PROJECT)
    ap.add_argument("--location", default="global")
    ap.add_argument("--yes", action="store_true", help="really upload / import")
    args = ap.parse_args()

    stats = export(args.database_url, args.out)
    print(f"wrote {args.out}: {stats['documents']} passages from {stats['sources']} sources, "
          f"{stats['bytes'] / 1024:.0f} KB")  # fmt: skip

    gcs = args.upload or "gs://BUCKET/kaam-saathi/passages.jsonl"
    copy = ["gcloud", "storage", "cp", str(args.out), gcs]
    if args.upload and args.yes:
        subprocess.run(copy, check=True)
        print(f"uploaded to {gcs}")
    else:
        print("upload:  " + shlex.join(copy))
    if args.import_to and args.yes:
        if not args.upload:
            raise SystemExit("--import-to needs --upload gs://... (the file to import)")
        print(import_documents(args.project, args.location, args.import_to, args.upload))
    else:
        store = args.import_to or "kaam-saathi-passages"
        print(
            "import:  uv run python scripts/export_vertex.py "
            + f"--upload {gcs} --import-to {store} --project {args.project} "
            + f"--location {args.location} --yes"
        )


if __name__ == "__main__":
    main()
