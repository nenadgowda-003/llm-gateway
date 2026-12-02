#!/bin/sh
# Download the local fallback model into the ollama container (about 1 GB, once).
set -e
cd "$(dirname "$0")/.."
docker compose exec ollama ollama pull qwen2.5:1.5b
