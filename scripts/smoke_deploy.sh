#!/usr/bin/env bash
# Smoke test a deployed Kaam-Saathi: health, status, pages, no login wall, SHA matches main,
# WebSocket handshake, and (with uv) one scripted voice turn over the socket (no Gemini cost).
#
# Usage: scripts/smoke_deploy.sh https://YOUR-SERVICE.run.app [expected-sha]
# The expected SHA defaults to the tip of main on GitHub (git ls-remote), else local origin/main.
set -uo pipefail

BASE="${1:?usage: scripts/smoke_deploy.sh <url> [expected-sha]}"
BASE="${BASE%/}"
EXPECTED="${2:-${EXPECTED_SHA:-}}"
REPO_URL="${REPO_URL:-https://github.com/sandeep-sakilam/kaam-saathi}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
FAILS=0

pass() { printf '  \033[32mPASS\033[0m %s\n' "$1"; }
fail() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; FAILS=$((FAILS + 1)); }
warn() { printf '  \033[33mWARN\033[0m %s\n' "$1"; }

# get PATH -> writes body to $TMP/body, prints "status final_url"
get() {
  curl -sS -L --max-time 20 -o "$TMP/body" -w '%{http_code} %{url_effective}' "$BASE$1" 2>"$TMP/err" \
    || echo "000 $(head -c 200 "$TMP/err")"
}
json() { python3 -c "import json,sys; d=json.load(open('$TMP/body')); print($1)" 2>/dev/null; }

echo "Smoke test: $BASE"

echo "1. Health"
read -r code _ <<<"$(get /health)"
if [ "$code" = 200 ] && [ "$(json "d['status']")" = ok ]; then
  SHA="$(json "d['sha']")"
  pass "/health ok (mode $(json "d['mode']"), sha $SHA)"
else
  fail "/health returned $code"
  SHA=""
fi

echo "2. Build identity"
if [ -z "$EXPECTED" ]; then
  EXPECTED="$(git ls-remote "$REPO_URL" refs/heads/main 2>/dev/null | cut -f1)"
  [ -n "$EXPECTED" ] || EXPECTED="$(git rev-parse origin/main 2>/dev/null || true)"
fi
if [ -z "$EXPECTED" ]; then
  warn "could not find main's SHA; pass it as the second argument"
elif [ "$SHA" = "$EXPECTED" ]; then
  pass "deployed SHA matches main ($EXPECTED)"
elif [[ "$SHA" == revision:* ]]; then
  fail "deployed build has no GIT_SHA (shows $SHA): use cloudbuild.yaml for the trigger (docs/DEPLOY.md)"
else
  fail "deployed SHA ${SHA:-?} != main $EXPECTED (deploy still running, or an old revision is serving)"
fi

echo "3. Status (adapters, no secrets)"
read -r code _ <<<"$(get /api/status)"
if [ "$code" = 200 ]; then
  pass "/api/status ok: gemini=$(json "d['adapters']['gemini']['status']"), live=$(json "d['adapters']['live']['model']"), db=$(json "d['adapters']['database']['adapter']" || echo ?)"
  if grep -Eq 'AIza[0-9A-Za-z_-]{20,}|postgres(ql)?(\+psycopg)?://[^"]*:[^"@]*@' "$TMP/body"; then
    fail "/api/status contains something that looks like a key or a database password"
  else
    pass "no key or password in /api/status"
  fi
else
  fail "/api/status returned $code"
fi

echo "4. Pages and no login wall"
for path in / /console /metrics /static/app.css /static/js/technician.js; do
  read -r code final <<<"$(get "$path")"
  if [ "$code" != 200 ]; then
    fail "$path returned $code"
  elif [ "${final%/}" != "${BASE}${path%/}" ] && [ "$path" != / ]; then
    fail "$path redirected to $final (login wall?)"
  elif grep -qiE 'accounts\.google\.com|type="password"|<title>[^<]*(sign in|log ?in)' "$TMP/body"; then
    fail "$path looks like a login page"
  else
    pass "$path"
  fi
done
get / >/dev/null
grep -q 'data-testid="build-sha"' "$TMP/body" && pass "page footer shows the build SHA" \
  || fail "page footer has no build SHA"

echo "5. WebSocket"
WS_HOST="${BASE#*://}"
code="$(curl -sS --http1.1 -o /dev/null -w '%{http_code}' --max-time 8 \
  -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' \
  -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "$BASE/ws/live" 2>/dev/null)"
[ "$code" = 101 ] && pass "/ws/live handshake (101 Switching Protocols)" \
  || fail "/ws/live handshake returned ${code:-nothing} (host $WS_HOST)"

if command -v uv >/dev/null 2>&1 && [ -f "$(dirname "$0")/smoke_live.py" ]; then
  if uv run --quiet python "$(dirname "$0")/smoke_live.py" "$BASE" --mode scripted --timeout 30 \
      >"$TMP/ws.log" 2>&1; then
    pass "scripted voice turn over the socket (tool call, reply, interruption)"
  else
    fail "scripted voice turn failed:"; tail -15 "$TMP/ws.log" | sed 's/^/      /'
  fi
else
  warn "uv not found: skipped the scripted turn over the socket"
fi

echo
if [ "$FAILS" -eq 0 ]; then
  echo "SMOKE DEPLOY: PASS"
else
  echo "SMOKE DEPLOY: FAIL ($FAILS)"
  exit 1
fi
