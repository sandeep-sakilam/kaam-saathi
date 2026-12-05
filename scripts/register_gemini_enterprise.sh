#!/usr/bin/env bash
# Register the Kaam-Saathi Desk agent (deployed on Vertex AI Agent Engine) in the Gemini
# Enterprise app "Kaam-Saathi Desk", through the Discovery Engine REST API (location global).
#
# Run by the project owner after scripts/deploy_agent_engine.py, with gcloud logged in as a
# user who has the Gemini Enterprise Admin role (roles/discoveryengine.agentspaceAdmin) and
# can grant IAM roles:
#
#   REASONING_ENGINE=projects/NUMBER/locations/asia-south1/reasoningEngines/ID \
#     scripts/register_gemini_enterprise.sh
#
# Steps (each is safe to repeat):
#   1. enable the Discovery Engine and Vertex AI APIs;
#   2. give the Discovery Engine service agent Vertex AI User and Vertex AI Viewer, so Gemini
#      Enterprise can call the agent on Agent Engine;
#   3. check that the Gemini Enterprise app exists (CREATE_APP=1 tries to create it by REST;
#      otherwise create it in the console: Gemini Enterprise -> Apps -> Create app);
#   4. register the agent in the app, unless one already points at the same engine.
# Access tokens are passed to curl only, never printed.
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-gen-lang-client-0059985826}"
APP_ID="${APP_ID:-kaam-saathi-desk}"
APP_NAME="${APP_NAME:-Kaam-Saathi Desk}"
AGENT_NAME="${AGENT_NAME:-Kaam-Saathi Desk}"
AGENT_DESCRIPTION="${AGENT_DESCRIPTION:-Maintenance knowledge for engineers and managers: fault trends and fixes, pending approvals, spares below reorder level and SOP drafts, from the plant manuals, SOPs, tickets, wiki and team chats.}"
ENDPOINT_LOCATION="${ENDPOINT_LOCATION:-global}"   # global | us | eu (the app's multi-region)
REASONING_ENGINE="${REASONING_ENGINE:-${1:-}}"

die() { echo "error: $*" >&2; exit 1; }
[ -n "$REASONING_ENGINE" ] || die "set REASONING_ENGINE to the path printed by scripts/deploy_agent_engine.py"
[[ "$REASONING_ENGINE" =~ ^projects/[^/]+/locations/[a-z0-9-]+/reasoningEngines/[0-9]+$ ]] \
  || die "REASONING_ENGINE must look like projects/NUMBER/locations/REGION/reasoningEngines/ID"
command -v gcloud >/dev/null || die "gcloud is not installed"
command -v curl >/dev/null || die "curl is not installed"
command -v python3 >/dev/null || die "python3 is not installed"

if [ "$ENDPOINT_LOCATION" = "global" ]; then HOST="discoveryengine.googleapis.com"
else HOST="${ENDPOINT_LOCATION}-discoveryengine.googleapis.com"; fi
BASE="https://${HOST}/v1alpha/projects/${PROJECT_ID}/locations/global/collections/default_collection"
APP_URL="${BASE}/engines/${APP_ID}"
AGENTS_URL="${APP_URL}/assistants/default_assistant/agents"

api() {  # api METHOD URL [JSON_BODY] -> response body on stdout; fails on HTTP >= 400
  local method="$1" url="$2" body="${3:-}" out code
  out="$(mktemp)"
  code=$(curl -sS -o "$out" -w '%{http_code}' -X "$method" "$url" \
    -H "Authorization: Bearer $(gcloud auth print-access-token)" \
    -H "Content-Type: application/json" \
    -H "X-Goog-User-Project: ${PROJECT_ID}" \
    ${body:+--data "$body"})
  cat "$out"; rm -f "$out"
  [ "$code" -lt 400 ] || { echo >&2; echo "HTTP $code from $method $url" >&2; return 1; }
}

echo "== 1. APIs"
gcloud services enable discoveryengine.googleapis.com aiplatform.googleapis.com --project "$PROJECT_ID"

echo "== 2. IAM for the Discovery Engine service agent"
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
SERVICE_AGENT="service-${PROJECT_NUMBER}@gcp-sa-discoveryengine.iam.gserviceaccount.com"
gcloud beta services identity create --service=discoveryengine.googleapis.com --project "$PROJECT_ID" >/dev/null 2>&1 || true
for role in roles/aiplatform.user roles/aiplatform.viewer; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${SERVICE_AGENT}" --role="$role" --condition=None --quiet >/dev/null
  echo "granted $role to $SERVICE_AGENT"
done

echo "== 3. Gemini Enterprise app ${APP_ID} (${APP_NAME}), location global"
if api GET "$APP_URL" >/dev/null 2>&1; then
  echo "app exists"
elif [ "${CREATE_APP:-0}" = "1" ]; then
  BODY=$(APP_NAME="$APP_NAME" python3 -c 'import json, os; print(json.dumps({
    "displayName": os.environ["APP_NAME"], "solutionType": "SOLUTION_TYPE_SEARCH",
    "industryVertical": "GENERIC", "appType": "APP_TYPE_INTRANET", "dataStoreIds": []}))')
  api POST "https://${HOST}/v1/projects/${PROJECT_ID}/locations/global/collections/default_collection/engines?engineId=${APP_ID}" "$BODY" >/dev/null \
    || die "creating the app by REST failed; create it in the console (Gemini Enterprise -> Apps -> Create app, name '${APP_NAME}', app ID ${APP_ID}, multi-region global) and run this again"
  echo "app creation started; wait a minute, then run this script again to register the agent"
  exit 0
else
  die "app ${APP_ID} not found. Create it in the console: Gemini Enterprise -> Apps -> Create app, name '${APP_NAME}', app ID ${APP_ID}, multi-region global (or run with CREATE_APP=1)"
fi

echo "== 4. Register the agent"
EXISTING=$(api GET "$AGENTS_URL" | REASONING_ENGINE="$REASONING_ENGINE" python3 -c '
import json, os, sys
data = json.load(sys.stdin) if sys.stdin.readable() else {}
for a in data.get("agents", []):
    eng = a.get("adkAgentDefinition", {}).get("provisionedReasoningEngine", {}).get("reasoningEngine")
    if eng == os.environ["REASONING_ENGINE"]:
        print(a["name"]); break' || true)
if [ -n "$EXISTING" ]; then
  echo "already registered: $EXISTING"
else
  BODY=$(AGENT_NAME="$AGENT_NAME" AGENT_DESCRIPTION="$AGENT_DESCRIPTION" REASONING_ENGINE="$REASONING_ENGINE" python3 -c '
import json, os
print(json.dumps({
    "displayName": os.environ["AGENT_NAME"],
    "description": os.environ["AGENT_DESCRIPTION"],
    "adkAgentDefinition": {"provisionedReasoningEngine": {"reasoningEngine": os.environ["REASONING_ENGINE"]}},
}))')
  api POST "$AGENTS_URL" "$BODY" | python3 -c 'import json, sys; print("registered:", json.load(sys.stdin).get("name", "?"))'
fi

echo
echo "Done. Open Gemini Enterprise -> Apps -> ${APP_NAME} -> Agents to see '${AGENT_NAME}',"
echo "then open the app's web URL and pick the agent. Demo questions: docs/GEMINI_ENTERPRISE.md"
