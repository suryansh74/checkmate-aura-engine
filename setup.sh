#!/usr/bin/env bash
# Optional convenience: check that Docker is there and build the image. (`make build` does the same.)
set -e
command -v docker >/dev/null || { echo "Docker is not installed. Install Docker (https://docs.docker.com/get-docker/) and run this again."; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "Docker Compose v2 is missing (needs 2.24+): https://docs.docker.com/compose/install/"; exit 1; }
mkdir -p outputs music presets assets data
AURA_UID=$(id -u) AURA_GID=$(id -g) docker compose build app
echo "Image ready.  Start the web app: make ui   (http://127.0.0.1:8000 and /studio)"
