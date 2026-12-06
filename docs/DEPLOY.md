# Deploying Kaam-Saathi on Google Cloud Run

Who runs this: Sandeep, from a machine with `gcloud` logged in (or Cloud Shell). The build
session never deploys. Every command is copy-paste; set the variables in step 0 first.

The result is one public Cloud Run service with the technician app (`/`), the supervisor
console (`/console`), `/health`, `/api/status` and `/metrics`. Without `GEMINI_API_KEY` it runs the
scripted demo. With the key from Secret Manager it runs Gemini Live, capped for a public link:
5 concurrent live sessions, 15 per device per hour, 10 minutes each, plus a daily minute budget
(see the README).

## 0. Variables

```bash
export PROJECT=gen-lang-client-0059985826
export REGION=asia-south1            # Mumbai, closest to the Hyderabad demo plant
export SERVICE=kaam-saathi
export REPO_URL=https://github.com/sandeep-sakilam/kaam-saathi
gcloud config set project "$PROJECT"
export PROJECT_NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
export RUN_SA="$PROJECT_NUMBER-compute@developer.gserviceaccount.com"   # Cloud Run runtime identity
```

## 1. Project, credits and a budget alert

1. Check that billing is linked: `gcloud billing projects describe "$PROJECT"`. It should show `billingEnabled: true` with the account that holds the credits.
2. Create a budget alert. Go to Console → Billing → Budgets & alerts → Create budget, scope it to this project, and set alerts at 50%, 90% and 100%. With the CLI:

```bash
gcloud billing budgets create --billing-account=$(gcloud billing projects describe "$PROJECT" --format='value(billingAccountName.basename())') \
  --display-name="kaam-saathi" --budget-amount=50USD \
  --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0 \
  --filter-projects="projects/$PROJECT"
```

## 2. Enable the APIs

```bash
gcloud services enable run.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com \
  artifactregistry.googleapis.com aiplatform.googleapis.com
# Optional: Vertex AI Search / Gemini Enterprise, and Cloud SQL
gcloud services enable discoveryengine.googleapis.com sqladmin.googleapis.com
```

## 3. Store the Gemini API key in Secret Manager

Get the key from Google AI Studio (https://aistudio.google.com/app/apikey). Type it at the
hidden prompt, so it never lands in shell history or on screen:

```bash
read -rs -p "Gemini API key: " KEY && printf '%s' "$KEY" | \
  gcloud secrets create gemini-api-key --replication-policy=automatic --data-file=- ; unset KEY
gcloud secrets add-iam-policy-binding gemini-api-key \
  --member="serviceAccount:$RUN_SA" --role=roles/secretmanager.secretAccessor
```

To rotate the key later, use `gcloud secrets versions add gemini-api-key --data-file=-` the
same way. Cloud Run reads `latest` at each new revision.

### 3b. Or: Gemini through Vertex AI (Google Cloud credits)

The API key bills AI Studio (prepaid credits there). To bill the project's Cloud Billing
account instead, where Google Cloud credits apply, let the service call Vertex AI with its
own identity. No key is needed:

```bash
gcloud services enable aiplatform.googleapis.com
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$RUN_SA" \
  --role=roles/aiplatform.user --condition=None
gcloud run services update "$SERVICE" --region="$REGION" \
  --update-env-vars=GEMINI_VERTEX_PROJECT=$PROJECT,GEMINI_VERTEX_LOCATION=global
```

Set `GEMINI_LIVE_LOCATION` (for example `us-central1`) if the Live model is not served from
`global`, and the `GEMINI_*_MODEL` variables if Vertex AI names the models differently.
`/api/status` shows `"backend": "vertex-ai"`.

## 4. First deploy (sets every service option once)

This deploy builds from source with Cloud Build, using the Dockerfile and no BuildKit. It sets
every option for judging:

- `--allow-unauthenticated`: public link, no login wall.
- `--min-instances=1`: no cold start while judges try it.
- `--max-instances=1`: one instance, because the live-session caps are kept in memory. Session affinity keeps a browser on that instance.
- `--timeout=3600`: one hour, the Cloud Run maximum, so a WebSocket voice session is never cut by the request timeout. The app ends sessions itself after 10 minutes.
- `--no-cpu-throttling`: the CPU stays on between requests, so the WebSocket audio bridge keeps streaming.
- `--concurrency=40`: enough for 5 live and many scripted sessions on 1 vCPU.

```bash
git clone "$REPO_URL" kaam-saathi && cd kaam-saathi
gcloud run deploy "$SERVICE" --source . --region="$REGION" \
  --allow-unauthenticated --min-instances=1 --max-instances=1 --session-affinity \
  --timeout=3600 --no-cpu-throttling --concurrency=40 --cpu=1 --memory=1Gi \
  --set-env-vars=APP_ENV=production,LOG_FORMAT=json \
  --set-secrets=GEMINI_API_KEY=gemini-api-key:latest
export URL=$(gcloud run services describe "$SERVICE" --region="$REGION" --format='value(status.url)')
echo "$URL"
```

`--source .` builds the Dockerfile with Cloud Build and stores the image in the
`cloud-run-source-deploy` Artifact Registry repository. Answer **Y** if `gcloud` offers to
create it. A source deploy has no commit SHA, so `/health` shows `revision:<name>` until the
first build from the trigger in step 5.

Without Cloud SQL the app uses SQLite inside the container. The demo data is re-seeded at
every new revision or restart, which is fine for judging. For data that persists, see step 6.

Cost note: `--min-instances=1 --no-cpu-throttling` keeps one vCPU running all the time. After
judging, set `--min-instances=0` (or delete the service).

## 5. Continuous deployment from GitHub (every push to main)

1. In the Console, go to Cloud Run → `kaam-saathi` → **Set up continuous deployment**.
2. Connect GitHub with the Cloud Build GitHub App, pick `sandeep-sakilam/kaam-saathi`, branch `^main$`.
3. For **Build type**, choose **Dockerfile** (source location `/Dockerfile`) and save. This creates a Cloud Build trigger.
4. In Cloud Build → **Triggers**, edit that trigger:
   - **Configuration:** switch to "Cloud Build configuration file (YAML or JSON)".
   - **Location:** Repository, `cloudbuild.yaml`.
   - **Substitutions:** check that `_SERVICE_NAME` = `kaam-saathi` and `_DEPLOY_REGION` = `asia-south1`, matching your service.
   - Save.

   The repo's `cloudbuild.yaml` is the same build plus `--build-arg GIT_SHA=$COMMIT_SHA`, so `/health` shows the commit. With the plain Dockerfile build, it shows `revision:<name>` instead, and `smoke_deploy.sh` flags it.
5. Run the trigger once (**Run** → branch `main`) and watch it in Cloud Build → History.

The deploy step only replaces the image. The options from step 4 (secrets, scaling, timeout,
affinity, Cloud SQL) stay. The Dockerfile has no BuildKit-only syntax, so Cloud Build's default
docker builder works; CI builds with `DOCKER_BUILDKIT=0` so this cannot regress.

If the trigger's service account cannot deploy, give it the two roles below. The console
normally grants them when you set up continuous deployment.

```bash
CB_SA=$(gcloud builds triggers list --region=global --format='value(serviceAccount)' | head -1)
CB_SA=${CB_SA:-serviceAccounts/$PROJECT_NUMBER-compute@developer.gserviceaccount.com}; CB_SA=${CB_SA##*/}
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$CB_SA" --role=roles/run.admin
gcloud iam service-accounts add-iam-policy-binding "$RUN_SA" \
  --member="serviceAccount:$CB_SA" --role=roles/iam.serviceAccountUser
```

## 6. Optional: Cloud SQL for PostgreSQL

Use this for data that survives restarts. The test suite runs on PostgreSQL in CI. Tables are
created and seeded on startup.

```bash
gcloud sql instances create ks-db --database-version=POSTGRES_16 --edition=enterprise \
  --tier=db-f1-micro --region="$REGION" --storage-size=10 --no-backup
gcloud sql databases create kaam --instance=ks-db
DBPASS=$(openssl rand -hex 16)
gcloud sql users create kaam --instance=ks-db --password="$DBPASS"
CONN=$(gcloud sql instances describe ks-db --format='value(connectionName)')
# The URL holds the password, so it goes to Secret Manager, not an env var.
printf 'postgresql+psycopg://kaam:%s@/kaam?host=/cloudsql/%s' "$DBPASS" "$CONN" | \
  gcloud secrets create database-url --replication-policy=automatic --data-file=- ; unset DBPASS
gcloud secrets add-iam-policy-binding database-url \
  --member="serviceAccount:$RUN_SA" --role=roles/secretmanager.secretAccessor
gcloud projects add-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:$RUN_SA" --role=roles/cloudsql.client
gcloud run services update "$SERVICE" --region="$REGION" --add-cloudsql-instances="$CONN" \
  --update-secrets=DATABASE_URL=database-url:latest
```

`/api/status` then shows `"database": {"adapter": "postgresql"}`. To go back to SQLite, run
`gcloud run services update "$SERVICE" --region="$REGION" --remove-secrets=DATABASE_URL`.

## 7. Smoke tests

Run them from the repo checkout, with `uv` installed (https://docs.astral.sh/uv/).

```bash
uv sync
scripts/smoke_deploy.sh "$URL"
```

The script checks:

- health;
- that the SHA matches the tip of `main` on GitHub;
- `/api/status`, with no secrets in it;
- every page, with no login wall and the build SHA in the footer;
- the WebSocket handshake;
- one scripted voice turn over the socket.

It ends with `SMOKE DEPLOY: PASS`.

Then run one real Gemini Live session through the deployed app. It uses about four Live turns:

```bash
uv run python scripts/smoke_live.py "$URL"
```

It prints each turn's tool calls, the server-measured latency (end of question to first reply),
the client's time to first reply, the audio received and whether the interruption was
reported. It ends with `SMOKE LIVE: PASS` when the session was really live, a tool was called and
a reply arrived. Typed barge-in may not count as an interruption for the Live API. For a real
spoken barge-in, record a short 16 kHz mono WAV ("ruko, bas part number batao") and pass
`--barge-in-wav ruko.wav --require-interrupt`.

To run the same check on your laptop instead of Cloud Run, start the app in-process with your
key:

```bash
read -rs -p "Gemini API key: " GEMINI_API_KEY && export GEMINI_API_KEY
uv run python scripts/smoke_live.py
```

## 8. Logs and metrics

- **Logs:**
  - Console → Cloud Run → `kaam-saathi` → Logs.
  - With the CLI: `gcloud logging read 'resource.type="cloud_run_revision" AND jsonPayload.event="turn"' --limit=20 --format=json`.
  - Each line is JSON with `event` (`session_start`, `turn`, `tool_call`, `session_end`, `cap_refused`, …), `session_id` and `latency_ms`.
- **Metrics:** `curl "$URL/metrics"` returns Prometheus text. The supervisor console shows median and p90 latency, actions, approvals and languages.

## 9. Troubleshooting

- **The page shows "Gemini key not set: scripted demo" after step 3.** The secret is not mounted. Check `gcloud run services describe "$SERVICE" --region="$REGION" --format=yaml | grep -A3 GEMINI`, and that the runtime service account has `secretAccessor`.
- **Live sessions fall back to scripted with "live connect failed".** Check the logs for the Gemini error (key, quota, or model name). `GEMINI_LIVE_MODEL` can be changed with `--update-env-vars` without a rebuild.
- **`smoke_deploy.sh` says the SHA differs.** The trigger is still building, or it uses the plain Dockerfile build (see step 5).
- **The WebSocket drops after a few minutes.** The service timeout is too short; set `--timeout=3600`.
