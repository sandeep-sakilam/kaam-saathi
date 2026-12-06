# Kaam-Saathi Desk in Gemini Enterprise

Technicians talk to Kaam-Saathi by voice on the floor. Engineers, maintenance managers and supervisors use the **same knowledge and plant data** from their desk, through **Kaam-Saathi Desk**:

- built with the Agent Development Kit (ADK);
- ready to deploy on Vertex AI Agent Engine;
- ready to register in Gemini Enterprise.

| Piece | Where |
| --- | --- |
| ADK agent (`root_agent`) | `agent/kaam_saathi_desk/agent.py` |
| Desk reports the tools call | `kaam_saathi/desk.py` (same database, knowledge engine and CMMS tools as the voice agent) |
| Deploy to Agent Engine | `scripts/deploy_agent_engine.py` |
| Register in Gemini Enterprise | `scripts/register_gemini_enterprise.sh` |
| Tests (mocked model, ADK runner) | `tests/test_desk_agent.py` |

## What the desk agent can do

The six tools are read-only:
- `search_plant_knowledge`: manuals, SOPs, tickets, wiki and chats in four languages, with safety passages first.
- `fault_trends`
- `machine_history`
- `open_approvals`
- `spares_below_reorder`
- `recent_fixes`

Raising work orders, reserving parts and approving stay with the technician's spoken two-step confirmation and the supervisor console. Every answer cites its sources: ticket numbers, work orders and manual sections.

### Demo questions

1. "Which machines had the most E-42 faults this month and what fixed them?"
   - Calls `fault_trends(code="E-42", days=30)`.
   - The answer gives the 30-day count and the 90-day comparison (P-301 on Line 3).
   - It lists the fixes from the closed work orders and their tickets, for example Ticket #1219: pump–motor misalignment after reinstallation.
2. "Summarise open approvals for Line 3"
   - Calls `open_approvals(line="Line 3")`.
   - The demo plant starts with none.
   - An approval raised in the technician app appears here only when the desk agent reads the same database as the app:
     - **locally:** `adk web` and `make dev`, run from the repository root, both use `data/kaam_saathi.db`;
     - **deployed:** both point at the same Cloud SQL database (`--database-url`).
   - To create one: in the technician app, run the E-42 example, then "Check spares" and "Work order", then say yes. The seal kit needs approval.
3. "Draft an SOP update from last week's captured fixes"
   - Calls `recent_fixes(days=7)`, then `search_plant_knowledge` for the current SOP.
   - It writes a "Draft for review" that keeps the safety steps and lists the tickets it is based on.
   - When nothing closed in the last 7 days, the tool returns the latest fixes, and the agent says so.
4. "Which spares are below their reorder level for critical machines?"
   - Calls `spares_below_reorder(criticality="A")`.
   - Out-of-stock parts come first, then those with the longest lead time.

## 1. Run it locally with `adk web`

```bash
uv sync --all-extras
uv run adk web agent
```

Open http://localhost:8000 and pick **kaam_saathi_desk**.
- The agent reads `GEMINI_API_KEY` from `.env` (as the app does), or `GOOGLE_API_KEY`.
- The model is `DESK_AGENT_MODEL`, else `GEMINI_TEXT_MODEL`.
- The data is the app's database (`DATABASE_URL`), seeded with the demo plant when empty.

Tests use a mocked model and no network:

```bash
uv run pytest tests/test_desk_agent.py
```

## 2. Deploy to Vertex AI Agent Engine

Project `gen-lang-client-0059985826`, region `asia-south1` (Mumbai, a supported Agent Engine region, next to the Cloud Run service).

```bash
export PROJECT_ID=gen-lang-client-0059985826
export REGION=asia-south1
```

```bash
gcloud auth login
```

```bash
gcloud auth application-default login
```

```bash
gcloud config set project "$PROJECT_ID"
```

```bash
gcloud services enable aiplatform.googleapis.com storage.googleapis.com discoveryengine.googleapis.com
```

```bash
gcloud storage buckets create "gs://${PROJECT_ID}-kaam-saathi-agent" --location="$REGION" --uniform-bucket-level-access
```

Optional: build the bundle and print the configuration without calling Google Cloud:

```bash
uv run python scripts/deploy_agent_engine.py --dry-run
```

Deploy (takes several minutes):

```bash
uv run --with "google-cloud-aiplatform[agent_engines,adk]==2.11.0" python scripts/deploy_agent_engine.py --yes
```

It prints the **reasoning engine resource path**. Keep it:

```
projects/PROJECT_NUMBER/locations/asia-south1/reasoningEngines/RESOURCE_ID
```

What the script does:
- **Bundle:** it packages `kaam_saathi/` and `agent/kaam_saathi_desk/`. The requirements are the app's dependencies plus `google-cloud-aiplatform[agent_engines,adk]`, with `google-adk` and `cloudpickle` pinned to your local versions.
- **Model calls:** the agent calls Gemini through Vertex AI (`GOOGLE_GENAI_USE_VERTEXAI=TRUE`) with the service identity. No API key is uploaded.
- **Model choice:**
  - `--model` sets the model. The default is `GEMINI_TEXT_MODEL`; use a model name that Vertex AI serves.
  - `--model-location` sets where the model is called (default `global`).
- **Data:** the deployed agent uses the bundled demo plant (SQLite, seeded at start).
  - To read the production Cloud SQL database instead, pass `--database-url`. The Agent Engine runtime needs network access to that database; see the Agent Engine private networking docs.
- **Redeploy:** add `--update RESOURCE_PATH`.
- **SDK:** it uses the current SDK (`agentplatform.Client(...).runtimes.create`) and falls back to the older `vertexai.Client(...).agent_engines.create`.

Test the deployed agent before registering it (one Vertex AI model call per turn):

```bash
uv run --with "google-cloud-aiplatform[agent_engines,adk]==2.11.0" python scripts/deploy_agent_engine.py --ask "projects/PROJECT_NUMBER/locations/asia-south1/reasoningEngines/RESOURCE_ID"
```

In the console it appears under Vertex AI → Agent Engine. Newer consoles call it Agent Runtime, under Gemini Enterprise Agent Platform.

## 3. IAM roles

| Who | Role | Why |
| --- | --- | --- |
| You (the person deploying) | Vertex AI User (`roles/aiplatform.user`) and Storage Admin on the staging bucket | Create the Agent Engine resource and upload the bundle |
| You (the person registering) | Gemini Enterprise Admin (`roles/discoveryengine.agentspaceAdmin`) | Create the app and register agents |
| **Discovery Engine service agent** `service-PROJECT_NUMBER@gcp-sa-discoveryengine.iam.gserviceaccount.com` | **Vertex AI User** (`roles/aiplatform.user`) and **Vertex AI Viewer** (`roles/aiplatform.viewer`) | Gemini Enterprise calls the agent on Agent Engine as this identity |
| Agent Engine service identity (Vertex AI Reasoning Engine service agent) | Vertex AI User (default) | The agent calls Gemini on Vertex AI |

The registration script grants the two service-agent roles. To do it by hand:

```bash
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
```

```bash
gcloud beta services identity create --service=discoveryengine.googleapis.com --project "$PROJECT_ID"
```

```bash
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:service-${PROJECT_NUMBER}@gcp-sa-discoveryengine.iam.gserviceaccount.com" --role=roles/aiplatform.user --condition=None
```

```bash
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:service-${PROJECT_NUMBER}@gcp-sa-discoveryengine.iam.gserviceaccount.com" --role=roles/aiplatform.viewer --condition=None
```

## 4. Register in Gemini Enterprise

Use the app **Kaam-Saathi Desk** (app ID `kaam-saathi-desk`), location **global**.

**Create the app** (once). In the Google Cloud console: Gemini Enterprise → Apps → Create app.
- App name: Kaam-Saathi Desk.
- App ID: kaam-saathi-desk.
- Multi-region: global.

You can instead let the script try to create it by REST (`CREATE_APP=1`). Some app types need a data store first; if the REST call fails, use the console.

**Register the agent** with the Discovery Engine REST API:

```bash
REASONING_ENGINE="projects/PROJECT_NUMBER/locations/asia-south1/reasoningEngines/RESOURCE_ID" scripts/register_gemini_enterprise.sh
```

The script runs these steps; each is safe to repeat:
1. Enables the APIs.
2. Grants the IAM roles above.
3. Checks that the app exists.
4. Posts to:
   ```
   POST https://discoveryengine.googleapis.com/v1alpha/projects/PROJECT_ID/locations/global/collections/default_collection/engines/kaam-saathi-desk/assistants/default_assistant/agents
   ```
   with this body:
   ```json
   {
     "displayName": "Kaam-Saathi Desk",
     "description": "Maintenance knowledge for engineers and managers: ...",
     "adkAgentDefinition": {
       "provisionedReasoningEngine": {
         "reasoningEngine": "projects/PROJECT_NUMBER/locations/asia-south1/reasoningEngines/RESOURCE_ID"
       }
     }
   }
   ```
   and the headers `Authorization: Bearer <gcloud token>` and `X-Goog-User-Project: PROJECT_ID`.

It skips registration when an agent already points at the same engine. Each registration uses one unit of the daily agent-creation quota; over quota, the API returns HTTP 429.

**Or in the console:** Apps → Kaam-Saathi Desk → Agents → Add agent → Custom agent via Agent Engine (newer consoles say "Custom agent via Agent Runtime").
- Agent name: Kaam-Saathi Desk.
- Description: as above.
- Agent Engine resource path: the path printed by the deploy script.

**Check:**

```bash
curl -s -H "Authorization: Bearer $(gcloud auth print-access-token)" -H "X-Goog-User-Project: $PROJECT_ID" "https://discoveryengine.googleapis.com/v1alpha/projects/$PROJECT_ID/locations/global/collections/default_collection/engines/kaam-saathi-desk/assistants/default_assistant/agents"
```

Then open the app's web URL (Gemini Enterprise → Apps → Kaam-Saathi Desk → Integration), choose **Kaam-Saathi Desk** from the agents list, and ask the four demo questions.

## If the account lacks access

- **No Gemini Enterprise licence or app:**
  - The agent still runs on Agent Engine. Show it with `--ask` (step 2), with `adk web` locally, or in the Agent Engine playground in the console.
  - Describe it as "built with ADK, deployed on Vertex AI Agent Engine, ready to register in Gemini Enterprise".
- **`PERMISSION_DENIED` when registering:**
  - Ask an admin for Gemini Enterprise Admin.
  - Check the two service-agent roles.
- **The agent errors in Gemini Enterprise but works with `--ask`:** this is almost always the missing Vertex AI User or Vertex AI Viewer role on the Discovery Engine service agent.
- **Location mismatch:** a `global` app accepts an agent in any region (`asia-south1` is fine). A `us` or `eu` app accepts only agents in that multi-region's regions.
- **Model not found on Vertex AI:** redeploy with `--update RESOURCE_PATH --model <a model Vertex AI serves in --model-location>`.

## How to show it in the demo

About 40 seconds after the voice demo, in Gemini Enterprise (or `adk web` if it is not registered):
1. Ask "Which machines had the most E-42 faults this month and what fixed them?" The answer is cited from the same tickets the technician heard.
2. Ask "Which spares are below their reorder level for critical machines?"
3. If the desk agent shares the app's database (see question 2 above), ask "Summarise open approvals for Line 3". The seal-kit approval the technician just raised appears, with its reason.

Until registration has been confirmed working, the deck and posts say "built with ADK, deployed on Vertex AI Agent Engine, ready to register in Gemini Enterprise". Build the deck with `GE_REGISTERED_CONFIRMED=1` only after you have seen the agent answer inside Gemini Enterprise.
