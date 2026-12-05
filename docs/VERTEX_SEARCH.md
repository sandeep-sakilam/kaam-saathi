# Vertex AI Search for Kaam-Saathi

Kaam-Saathi searches its knowledge with one of three retrievers behind the same interface:

| `RETRIEVER` | What it is | Needs |
| --- | --- | --- |
| `lexical` | BM25 with error-code normalisation and the Hindi/Telugu/Tamil plant glossary | nothing (keyless default) |
| `hybrid` | BM25 + Gemini multilingual embeddings, reciprocal-rank fusion | `GEMINI_API_KEY` (default when set) |
| `vertex` | Vertex AI Search over the same passages | a data store, set up below |

Vertex AI Search (the docs now call it "Agent Search"; the API is still Discovery Engine) returns
document ids that map back to the app's own passages. Citations, the safety-first order and the
grounded-or-silent rule are therefore the same. The spoken query and its English rewrite are both
searched and fused. If a search fails or takes longer than 5 s, the app answers from the local
retriever and logs the failure. The app never needs Vertex AI Search to start.

The build session did not create or call any Google Cloud resource. Sandeep runs these steps.

## 1. Export the passages

```bash
uv run python scripts/export_vertex.py
```

This writes `build/vertex/kaam-saathi-passages.jsonl`: one structured document per passage
(`data_schema="document"`). For the demo plant that is 238 passages from 52 sources (about 210 KB).
Each line looks like this:

```json
{"id": "MAN-P301--3", "structData": {"chunk_id": "MAN-P301:3", "source_id": "MAN-P301", "type": "manual", "title": "...", "cite": "Manual P-301 §4.1", "anchor": "§4.1", "language": "en", "machine_id": "P-301", "safety": false, "tags": [], "text": "..."}}
```

To export a real plant's database instead of the demo data, add `--database-url "$DATABASE_URL"`.
Run the export again, and re-import, after uploading or deleting sources in `/admin`.

## 2. Create the data store and import (CLI)

```bash
export PROJECT=gen-lang-client-0059985826 LOCATION=global DATA_STORE=kaam-saathi-passages
gcloud config set project "$PROJECT"
gcloud services enable discoveryengine.googleapis.com storage.googleapis.com
gcloud storage buckets create "gs://${PROJECT}-kaam-saathi-search" --location=asia-south1 --uniform-bucket-level-access
```

Create a structured data store with the Discovery Engine REST API:

```bash
curl -sS -X POST \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "X-Goog-User-Project: $PROJECT" -H "Content-Type: application/json" \
  "https://discoveryengine.googleapis.com/v1/projects/$PROJECT/locations/$LOCATION/collections/default_collection/dataStores?dataStoreId=$DATA_STORE" \
  -d '{"displayName": "Kaam-Saathi passages", "industryVertical": "GENERIC", "solutionTypes": ["SOLUTION_TYPE_SEARCH"], "contentConfig": "NO_CONTENT"}'
```

Upload and import, which runs a full import and replaces the earlier documents:

```bash
uv run --extra vertex python scripts/export_vertex.py \
  --upload "gs://${PROJECT}-kaam-saathi-search/passages.jsonl" \
  --import-to "$DATA_STORE" --project "$PROJECT" --location "$LOCATION" --yes
```

Without `--yes` the script only prints these commands.

## 2b. The same in the console

1. Go to **AI Applications** (Agent Builder), open **Data stores**, and click **Create data store**.
2. Choose **Cloud Storage**, then **Structured data (JSONL)**. Pick the `passages.jsonl` file and choose **Full** import.
3. Set location `global` and name the data store `kaam-saathi-passages`.

## 3. Check the schema

In **Data stores → kaam-saathi-passages → Schema**:

- mark `text`, `title` and `cite` as **Searchable** and **Retrievable**;
- mark `chunk_id`, `source_id`, `type`, `language`, `machine_id`, `anchor`, `safety` and `tags` as **Retrievable**;
- `machine_id`, `type` and `language` can also be **Filterable**.

Auto-detection usually gets most of this right. The app needs `chunk_id` to be retrievable.

Wait until the import shows the document count. Then try a query in **Preview**, for example
`P-301 E-42 vibration`.

## 4. Point the app at it

Cloud Run's service account needs the **Discovery Engine Viewer** role:

```bash
export PROJECT_NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
gcloud projects add-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:$PROJECT_NUMBER-compute@developer.gserviceaccount.com" \
  --role=roles/discoveryengine.viewer
gcloud run services update kaam-saathi --region=asia-south1 \
  --update-env-vars=RETRIEVER=vertex,VERTEX_SEARCH_PROJECT=$PROJECT,VERTEX_SEARCH_LOCATION=$LOCATION,VERTEX_SEARCH_DATA_STORE=$DATA_STORE
```

`/api/status` then shows `"retriever": {"adapter": "vertex", "vertex": "data store kaam-saathi-passages (global)"}`.
You can compare the retrievers on any query:

```bash
curl -s "$URL/api/knowledge/search?q=P-301+E-42+vibration&retriever=vertex" | python3 -m json.tool | head -40
curl -s "$URL/api/knowledge/search?q=P-301+E-42+vibration&retriever=lexical" | python3 -m json.tool | head -40
```

To go back to the local retriever, run
`gcloud run services update kaam-saathi --region=asia-south1 --remove-env-vars=RETRIEVER`.

## 5. Evaluation

With the same variables set locally (and `gcloud auth application-default login`),
`make eval-live` (or `make eval` for the keyless run) adds a **Vertex AI Search** row to the
retrieval table, using the same 80 questions, hit@1, hit@3 and MRR, per language. Vertex
searches are Discovery Engine calls, not Gemini requests. Without a data store, the row says
"not run".

## Costs and limits

Vertex AI Search bills per 1,000 queries; each technician question makes one or two searches (spoken
and English rewrite). Rows must be under 1 MB; each passage here is under 2 KB.
