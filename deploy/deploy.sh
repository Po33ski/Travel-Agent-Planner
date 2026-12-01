#!/usr/bin/env bash
# Deploys one image of the Travel Planner back end on the server and routes API_DOMAIN to it through the Caddy of
# language-tutor (deploy/README.md).
#
# GitHub Actions copies this folder to ~/travel-planner and runs it over SSH, with the registry token on stdin:
#   REGISTRY_USER=<github user> bash ~/travel-planner/deploy.sh ghcr.io/<owner>/<repo>/backend:sha-<commit>
# By hand, with an image that is already on the server (no login needed):
#   bash ~/travel-planner/deploy.sh <image>
#
# Steps: pull the image, run it as travel-planner-backend:current, wait until it is healthy and its Azure services
# are ready (otherwise go back to the previous image), write the Caddy site and reload Caddy, remove old images.
set -euo pipefail

readonly LOCAL_IMAGE=travel-planner-backend
readonly SERVICE=travel-planner-backend
readonly IMAGE_LABEL=app.travel-planner.component=backend
readonly SITE_FILE=travel-planner.caddy
readonly CADDY_SITES_MOUNT=/etc/caddy/sites

die() {
    echo "ERROR: $*" >&2
    exit 1
}

# Value of KEY in .env (the last line wins, surrounding quotes removed), or the default
setting() {
    local value
    value="$(tr -d '\r' < .env | sed -n "s/^$1=//p" | tail -n 1)"
    value="${value%\"}" && value="${value#\"}"
    value="${value%\'}" && value="${value#\'}"
    printf '%s' "${value:-${2-}}"
}

image_id() {
    docker image inspect --format '{{.Id}}' "$1" 2>/dev/null || true
}

# Pulls the image with a throw-away Docker config, so the registry token is never stored on the server
pull_image() {
    local image="$1" docker_config status=0
    docker_config="$(mktemp -d)"
    if [[ -n "${REGISTRY_USER:-}" ]]; then
        DOCKER_CONFIG="$docker_config" docker login ghcr.io --username "$REGISTRY_USER" --password-stdin >/dev/null \
            || status=$?
    fi
    if [[ $status -eq 0 ]]; then
        DOCKER_CONFIG="$docker_config" docker pull --quiet "$image" >/dev/null || status=$?
    fi
    rm -rf "$docker_config"
    [[ $status -eq 0 ]] || die "could not pull $image"
}

# Healthy (GET /health/live in the container) and ready (GET /health/ready: Key Vault, Cosmos DB and Foundry reached
# with the service principal). Up to about two minutes for each.
wait_until_ready() {
    local container status=""
    container="$(docker compose ps --quiet "$SERVICE")"
    [[ -n "$container" ]] || return 1
    for _ in $(seq 1 40); do
        status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container")"
        case "$status" in
            healthy) break ;;
            unhealthy | exited | dead) return 1 ;;
        esac
        sleep 3
    done
    [[ "$status" == healthy ]] || return 1

    # The back end creates its Azure services on the first request and retries 30 s after a failure
    for _ in $(seq 1 30); do
        if docker compose exec -T "$SERVICE" python -c \
            "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=10)" \
            >/dev/null 2>&1; then
            return 0
        fi
        sleep 4
    done
    return 1
}

roll_back() {
    local previous="$1"
    echo "The new back end did not become ready. Its last log lines:" >&2
    docker compose logs --no-color --tail 80 "$SERVICE" >&2 || true
    if [[ -z "$previous" ]]; then
        echo "There is no previous image to go back to; the new container keeps running for inspection." >&2
        return
    fi
    echo "Going back to the previous image ($previous)" >&2
    docker tag "$previous" "$LOCAL_IMAGE:current"
    docker compose up -d --remove-orphans
}

# Writes the API's site for the Caddy of language-tutor and reloads it. Caddy checks the whole configuration before
# it switches; when it refuses, the previous site file is put back, so a later Caddy restart does not fail either.
update_caddy_site() {
    local domain="$1" project="$2" sites_dir="$3" caddy site rendered backup=""
    caddy="$(docker ps --quiet \
        --filter "label=com.docker.compose.project=$project" \
        --filter "label=com.docker.compose.service=caddy" | head -n 1)"
    [[ -n "$caddy" ]] || die "no running Caddy container in the compose project '$project' (CADDY_PROJECT in .env)"
    docker exec "$caddy" grep -q "import $CADDY_SITES_MOUNT/" /etc/caddy/Caddyfile \
        || die "the Caddyfile of '$project' does not import $CADDY_SITES_MOUNT/*.caddy (deploy/README.md, 'One-time set-up')"
    [[ -d "$sites_dir" && -w "$sites_dir" ]] \
        || die "$sites_dir does not exist or is not writable (CADDY_SITES_DIR in .env)"

    site="$sites_dir/$SITE_FILE"
    rendered="$(sed "s/__API_DOMAIN__/$domain/g" Caddyfile)"
    if [[ -f "$site" && "$(cat "$site")" == "$rendered" ]]; then
        docker exec "$caddy" test -f "$CADDY_SITES_MOUNT/$SITE_FILE" \
            || die "Caddy does not see $sites_dir: mount it at $CADDY_SITES_MOUNT in the compose.yaml of '$project'"
        echo "Caddy site unchanged: https://$domain"
        return 0
    fi

    if [[ -f "$site" ]]; then
        backup="$(mktemp)"
        cp "$site" "$backup"
    fi
    printf '%s\n' "$rendered" > "$site"
    if ! docker exec "$caddy" test -f "$CADDY_SITES_MOUNT/$SITE_FILE"; then
        restore_site "$site" "$backup"
        die "Caddy does not see $sites_dir: mount it at $CADDY_SITES_MOUNT in the compose.yaml of '$project'"
    fi
    if ! docker exec --workdir /etc/caddy "$caddy" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile; then
        restore_site "$site" "$backup"
        die "Caddy refused the new site; the previous one is back in place"
    fi
    [[ -z "$backup" ]] || rm -f "$backup"
    echo "Caddy reloaded: https://$domain"
}

restore_site() {
    local site="$1" backup="$2"
    if [[ -n "$backup" ]]; then
        mv "$backup" "$site"
    else
        rm -f "$site"
    fi
}

# Keeps the running image and the previous one (for a rollback by hand); removes older images of the back end
remove_old_images() {
    local current previous id
    current="$(image_id "$LOCAL_IMAGE:current")"
    previous="$(image_id "$LOCAL_IMAGE:previous")"
    docker image ls --quiet --no-trunc --filter "label=$IMAGE_LABEL" | sort -u | while read -r id; do
        [[ "$id" == "$current" || "$id" == "$previous" ]] && continue
        docker image rm --force "$id" >/dev/null 2>&1 || true
    done
}

main() {
    local image="${1:-}"
    [[ -n "$image" ]] || die "usage: deploy.sh <image>"
    cd "$(dirname "$0")"
    [[ -f .env ]] || die "$(pwd)/.env is missing: copy .env.example to .env and fill it in (deploy/README.md)"
    command -v docker >/dev/null || die "docker is not installed"

    local api_domain proxy_network caddy_project sites_dir
    api_domain="$(setting API_DOMAIN)"
    proxy_network="$(setting PROXY_NETWORK language-tutor_default)"
    caddy_project="$(setting CADDY_PROJECT language-tutor)"
    sites_dir="$(setting CADDY_SITES_DIR "$HOME/language-tutor/deploy/sites")"
    [[ "$api_domain" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] \
        || die "API_DOMAIN in .env is missing or is not a host name"
    docker network inspect "$proxy_network" >/dev/null 2>&1 \
        || die "the Docker network '$proxy_network' does not exist: is language-tutor running? (PROXY_NETWORK in .env)"

    echo "Deploying $image"
    [[ -n "$(image_id "$image")" ]] || pull_image "$image"
    # The registry token came on stdin; nothing after this point gets it
    exec < /dev/null

    local new previous rollback_to=""
    new="$(image_id "$image")"
    previous="$(image_id "$LOCAL_IMAGE:current")"
    if [[ -n "$previous" && "$previous" != "$new" ]]; then
        docker tag "$previous" "$LOCAL_IMAGE:previous"
        rollback_to="$previous"
    fi
    docker tag "$image" "$LOCAL_IMAGE:current"
    docker compose up -d --remove-orphans

    if ! wait_until_ready; then
        roll_back "$rollback_to"
        exit 1
    fi
    echo "The back end is healthy and ready"

    update_caddy_site "$api_domain" "$caddy_project" "$sites_dir"
    remove_old_images
}

main "$@"
