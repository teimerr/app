#!/usr/bin/env bash
# Starts the self-host stack (deploy/compose) as a new instance and checks
# that it comes up ready for /setup, as a self-hoster would find it.
#
#   scripts/compose-smoke-test.sh <tag> [<git sha>]
#
# <tag> names a local image ghcr.io/teimerr/teimerr:<tag>. Its server-info
# must report the version in apps/server/pyproject.toml, followed by
# +g<git sha> when the image was built with that GIT_SHA. CI runs this on
# every pull request and before a release (decision 0032). It needs Docker
# with Compose, curl, jq, python3, and ports 80 and 443 and the subnet in
# compose.yaml to itself, so no other Teimerr stack can run alongside it.
set -euo pipefail

tag=${1:?usage: $0 <tag> [<git sha>]}
root=$(cd "$(dirname "$0")/.." && pwd)
expected_version=$("$root/scripts/server-version.sh")${2:++g$2}
work=$(mktemp -d)

cat > "$work/.env" <<EOF
DOMAIN=localhost
TEIMERR_VERSION=$tag
SECRET_KEY=$(openssl rand -base64 32)
POSTGRES_PASSWORD=$(openssl rand -hex 32)
SIGNUP_MODE=invite
EOF

compose=(docker compose --project-name teimerr-smoke-test --env-file "$work/.env"
  --file "$root/deploy/compose/compose.yaml")

finish() {
  local status=$?
  if [ "$status" -ne 0 ]; then
    "${compose[@]}" ps --all || true
    "${compose[@]}" logs --no-color || true
  fi
  "${compose[@]}" down --volumes --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
  exit "$status"
}
trap finish EXIT

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

"${compose[@]}" up --detach --wait --wait-timeout 180

# Through Caddy, over HTTPS with the certificate from its local authority.
"${compose[@]}" cp caddy:/data/caddy/pki/authorities/local/root.crt "$work/root.crt"
get() {
  curl --fail --silent --show-error --cacert "$work/root.crt" \
    --retry 10 --retry-delay 1 --retry-all-errors "https://localhost$1"
}

[ "$(get /readyz | jq -r .status)" = ok ] || fail "/readyz is not ok"
echo "ok: /readyz"

setup_url=$("${compose[@]}" logs --no-color --no-log-prefix web |
  jq -Rr 'fromjson? | select(.event == "setup_code") | .url' | tail -n 1)
[ "$setup_url" = https://localhost/setup ] || fail "no setup_code event for https://localhost/setup in the web log"
echo "ok: the web log names the setup code and $setup_url"

get /setup | grep -q '/_expo/static/' || fail "/setup is not the web app"
echo "ok: /setup serves the web app"

version=$(get /api/server-info | jq -r .version)
[ "$version" = "$expected_version" ] || fail "server-info reports $version, expected $expected_version"
echo "ok: server-info reports $version"

"${compose[@]}" exec -T web teimerr setup-code | grep -q 'https://localhost/setup' ||
  fail "teimerr setup-code did not print a code"
echo "ok: teimerr setup-code"

"${compose[@]}" run --rm --no-deps migrate >/dev/null || fail "running migrate again failed"
echo "ok: migrate runs again on a migrated database"

"${compose[@]}" ps --status running --services | grep -qx worker || fail "the worker is not running"
echo "ok: the worker is running"
