#!/usr/bin/env bash
# Update the consolidated Home Lab Hub installation on Betty, after initial migration.
# Explicit deployment only; never touches a legacy installation or publishes ports.
set -Eeuo pipefail
umask 077
[[ "${1:-}" == --deploy ]] || { echo 'Explicit --deploy argument required' >&2; exit 1; }

BASE="/mnt/cache/appdata/homelab-hub"
SOURCE_DIR="$BASE/source"
DATA_DIR="$BASE/data"
CONFIG_DIR="$BASE/config"
DOCUMENTS_DIR="$BASE/documents"
BACKUPS_DIR="$BASE/backups"
FOLDERVIEW="/boot/config/plugins/folderview.plus/docker.json"
CONTAINER="homelab-hub"
BRANCH="feature/homelab-redesign"
TRAEFIK_CONTAINER="traefik-proxy"
NETWORK="homelab-hub-net"
SCANNER_CONTAINER="homelab-hub-scanner"
SCANNER_ENV="$CONFIG_DIR/scanner-test.env"
PROXY_ENV="$CONFIG_DIR/proxy-auth.env"
SCANNER_URL="http://$SCANNER_CONTAINER:8791"
SCANNER_ACTIVE=0
STAMP="$(date -u +%Y%m%d-%H%M%S)"
PREVIOUS=""
NEW_STARTED=0

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

ensure_network() {
    if docker network inspect "$NETWORK" >/dev/null 2>&1; then
        [[ "$(docker network inspect -f '{{.Driver}}' "$NETWORK")" == "bridge" ]] \
            || fail "Docker network '$NETWORK' exists but is not a bridge network"
    else
        fail "Missing consolidated network $NETWORK; initial migration must be completed first"
    fi
}
command -v git >/dev/null && command -v docker >/dev/null || fail "git and docker are required"
[[ -d "$SOURCE_DIR/.git" ]] || fail "Missing Git checkout: $SOURCE_DIR"
[[ -d "$DATA_DIR" && -f "$DATA_DIR/homelab-hub.db" ]] || fail "Missing persistent database; refusing to create a fresh one"
[[ -d "$DOCUMENTS_DIR" && -f "$DOCUMENTS_DIR/index.json" ]] || fail "Missing Markdown index; refusing to start"
[[ -d "$BACKUPS_DIR" ]] || fail "Missing backups directory"
command -v sqlite3 >/dev/null || fail "sqlite3 is required for a quiesced backup"
[[ -r "$SCANNER_ENV" ]] || fail "Missing private scanner environment file"
[[ -r "$FOLDERVIEW" ]] || fail "FolderView file unavailable: $FOLDERVIEW"
[[ -r "$CONFIG_DIR/phase3.env" ]] || fail "Missing private integration environment file: $CONFIG_DIR/phase3.env"
[[ "$(stat -c %a "$CONFIG_DIR/phase3.env")" == 600 ]] || fail "Use chmod 600 on the private env file"
# Consolidated Betty deployments require proxy authentication, never fall back
# to browser tokens or an unauthenticated backend if this file is missing.
[[ -r "$PROXY_ENV" && "$(stat -c %a "$PROXY_ENV")" == 600 ]] || fail "Missing private proxy auth environment file (mode 600): $PROXY_ENV"
grep -qx 'HLH_AUTH_MODE=proxy' "$PROXY_ENV" || fail "Proxy authentication mode is required"

# The consolidated deployment requires the restricted scanner configuration.
if [[ -f "$SCANNER_ENV" ]]; then
    [[ "$(stat -c %a "$SCANNER_ENV")" == 600 ]] || fail "Use chmod 600 on $SCANNER_ENV"
    grep -q '^HLH_SCANNER_TOKEN=..*' "$SCANNER_ENV" || fail "Scanner token missing from $SCANNER_ENV"
    grep -q '^HLH_SCANNER_APPROVED_RANGES=..*' "$SCANNER_ENV" || fail "Approved scanner ranges missing from $SCANNER_ENV"
    SCANNER_ACTIVE=1
fi
ensure_network
if [[ "$SCANNER_ACTIVE" == 1 ]]; then
    [[ "$(docker inspect -f '{{.State.Running}}' "$SCANNER_CONTAINER" 2>/dev/null || true)" == true ]] \
        || fail "Scanner container '$SCANNER_CONTAINER' is not running; run scripts/deploy-betty-scanner.sh first"
    docker inspect -f '{{json .NetworkSettings.Networks}}' "$SCANNER_CONTAINER" \
        | grep -q "\"$NETWORK\"" \
        || fail "Scanner container '$SCANNER_CONTAINER' is not attached to '$NETWORK'"
    docker exec "$SCANNER_CONTAINER" python -c \
        'import json,urllib.request; print(json.load(urllib.request.urlopen("http://127.0.0.1:8791/health", timeout=3))["status"])' \
        >/dev/null 2>&1 \
        || fail "Scanner health check failed; inspect '$SCANNER_CONTAINER' before deploying the web instance"
fi

cd "$SOURCE_DIR"
[[ "$(git branch --show-current)" == "$BRANCH" ]] || fail "Checkout must be on $BRANCH"
[[ -z "$(git status --porcelain)" ]] || fail "Source changes exist. Commit/stash first"
printf 'Updating %s...\n' "$BRANCH"
git fetch origin "$BRANCH"
git merge --ff-only "origin/$BRANCH"
SHA="$(git rev-parse --short=12 HEAD)"
IMAGE="homelab-hub:rev-$SHA"
printf 'Building %s...\n' "$IMAGE"
docker build -t "$IMAGE" .
# Validate the replacement authentication settings before stopping production.
docker run --rm --network none --env-file "$PROXY_ENV" --entrypoint python "$IMAGE" -c \
    'from flask import Flask; from app.config import Config; from app.services.admin_auth import install_proxy_auth; a=Flask(__name__); a.config.from_object(Config); assert a.config["AUTH_MODE"]=="proxy"; install_proxy_auth(a)' \
    || fail "Proxy authentication configuration invalid; existing container is unchanged"

# Validate the established consolidated installation before stopping it.
[[ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null)" == true ]] || fail "Expected running web container '$CONTAINER' not found"
[[ "$(docker inspect -f '{{.Config.Image}}' "$CONTAINER")" == homelab-hub:* ]] || fail "Unexpected container image"
# Accept only a private consolidated deployment.
[[ "$(docker inspect -f '{{.HostConfig.PublishAllPorts}}' "$CONTAINER")" == false ]] \
    || fail "Unexpected publish-all setting on existing web container"
bindings="$(docker inspect -f '{{range $port, $bindings := .HostConfig.PortBindings}}{{range $bindings}}{{printf "%s=%s\n" $port .HostPort}}{{end}}{{end}}' "$CONTAINER")"
[[ -z "$bindings" ]] \
    || fail "Unexpected port bindings on existing web container"
# Confirm the reverse proxy can reach the currently deployed app.
docker inspect -f '{{json .NetworkSettings.Networks}}' "$TRAEFIK_CONTAINER" \
    | grep -q "\"$NETWORK\"" \
    || fail "Traefik is not attached to '$NETWORK'"
docker exec "$TRAEFIK_CONTAINER" wget -qO- "http://$CONTAINER:8000/api/health" \
    | grep -q '"status":"ok"' \
    || fail "Traefik cannot reach the current web container; confirm the HTTPS route before deploying"
# Quiesce the web app before copying index.json and its Markdown files.
BACKUP="$BACKUPS_DIR/before-$SHA-$STAMP"
mkdir -m 700 "$BACKUP"
printf 'Stopping the web app for a consistent database and documents backup...\n'
docker stop "$CONTAINER"
sqlite3 -init /dev/null -batch -readonly "$DATA_DIR/homelab-hub.db" ".backup '$BACKUP/homelab-hub.db'"
[[ "$(sqlite3 -init /dev/null -batch -list -noheader -readonly "$BACKUP/homelab-hub.db" 'PRAGMA integrity_check;')" == ok ]] \
    || fail "Backup integrity check failed; old container remains stopped"
tar -czf "$BACKUP/documents.tar.gz" -C "$DOCUMENTS_DIR" .
tar -tzf "$BACKUP/documents.tar.gz" | grep -Fx './index.json' >/dev/null || fail "Markdown backup lacks index.json"
printf 'Verified backup: %s\n' "$BACKUP"

# Use a unique rollback container name; do not delete earlier rollback containers.
PREVIOUS="$CONTAINER-before-$SHA-$STAMP"
printf 'Preserving stopped web container as %s...\n' "$PREVIOUS"
docker rename "$CONTAINER" "$PREVIOUS"
# Keep the prior container stopped, including across host restarts.
docker update --restart=no "$PREVIOUS" >/dev/null

printf 'Starting new web container...\n'
run_args=(
    run -d
    --name "$CONTAINER"
    --mount "type=bind,source=$DATA_DIR,target=/data"
    --mount "type=bind,source=$DOCUMENTS_DIR,target=/documents"
    --env HLH_DOCUMENTS_DIR=/documents
    --mount "type=bind,source=$FOLDERVIEW,target=/config/folderview-docker.json,readonly"
    --network "$NETWORK"
    --add-host "unifi.local:192.168.1.1"
    --env-file "$CONFIG_DIR/phase3.env"
    --env "HLH_SCANNER_URL=$SCANNER_URL"
    --env DATABASE_URL=sqlite:////data/homelab-hub.db
    --env FLASK_ENV=production
    --env FOLDERVIEW_CONFIG_PATH=/config/folderview-docker.json
    --restart unless-stopped
)
if [[ "$SCANNER_ACTIVE" == 1 ]]; then
    run_args+=(--env-file "$SCANNER_ENV")
fi
run_args+=(--env-file "$PROXY_ENV" --env HLH_ADMIN_TOKEN= --env ADMIN_TOKEN=)
run_args+=("$IMAGE")
if ! docker "${run_args[@]}"; then
    fail "New container failed to start. Old stopped container: $PREVIOUS. Database may already have migrated; restore matching backup before rollback."
fi
NEW_STARTED=1
published_ports="$(docker port "$CONTAINER")" || fail "Could not inspect new container ports"
[[ -z "$published_ports" ]] || fail "Unexpected published ports on the new web container"

printf 'Checking application health...\n'
healthy=0
for _ in $(seq 1 30); do
    if docker exec "$CONTAINER" python -c \
        'import json,urllib.request; raise SystemExit(json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=2))["status"] != "ok")' \
        >/dev/null 2>&1; then
        healthy=1
        break
    fi
    sleep 2
done
if [[ "$healthy" != 1 ]]; then
    docker logs --tail 60 "$CONTAINER" >&2 || true
    fail "Health check failed. New container remains available for diagnosis. Do NOT restart old image against an upgraded database. Backup: $BACKUP; old container: $PREVIOUS"
fi
# Confirm the replacement is reachable from Traefik as well as from itself.
docker exec "$TRAEFIK_CONTAINER" wget -qO- "http://$CONTAINER:8000/api/health" \
    | grep -q '"status":"ok"' \
    || fail "Traefik cannot reach the replacement. Inspect the network; previous web container: $PREVIOUS"
if [[ "$SCANNER_ACTIVE" == 1 ]]; then
    docker exec "$CONTAINER" python -c \
        'import json,urllib.request; print(json.load(urllib.request.urlopen("http://homelab-hub-scanner:8791/health", timeout=4))["status"])' \
        >/dev/null 2>&1 \
        || fail "Web container cannot reach '$SCANNER_CONTAINER' on '$NETWORK'. Inspect scanner/network; previous web container: $PREVIOUS"
    printf 'Scanner connectivity: %s on %s\n' "$SCANNER_CONTAINER" "$NETWORK"
else
    printf 'Scanner: not configured (missing %s); network discovery stays disabled\n' "$SCANNER_ENV"
fi
# Verify direct requests (including a forged identity) cannot bypass the proxy.
# These probes are read-only; the private credential is read inside the container,
# not passed as a shell argument or printed.
docker exec -i "$CONTAINER" python - <<'PY' || fail "Proxy authentication or document storage check failed; investigate before confirming deployment"
import json, os, urllib.request, urllib.error
base = "http://127.0.0.1:8000"
user = os.environ["HLH_PROXY_USER"]
for headers in ({}, {"Remote-User": user}):
    try:
        urllib.request.urlopen(urllib.request.Request(base + "/api/docs", headers=headers), timeout=4)
    except urllib.error.HTTPError as error:
        assert error.code == 401
    else:
        raise SystemExit("Direct access unexpectedly succeeded")
headers = {"Remote-User": user, "X-HLH-Proxy-Secret": os.environ["HLH_PROXY_SECRET"]}
def get(path):
    return json.load(urllib.request.urlopen(urllib.request.Request(base + path, headers=headers), timeout=4))
assert get("/api/auth-mode")["mode"] == "proxy"
d = get("/api/docs")
assert d["storage"]=="markdown"
print("Direct authentication bypass rejected")
print("Markdown document count:", d["count"])
PY
docker tag "$IMAGE" homelab-hub:local
printf '\nSUCCESS: %s; access via the configured authenticated HTTPS reverse proxy (no published host port).\n' "$SHA"
printf 'Backup: %s\n' "$BACKUP"
printf 'Previous stopped container: %s\n' "$PREVIOUS"
printf 'Image: %s\n' "$IMAGE"

