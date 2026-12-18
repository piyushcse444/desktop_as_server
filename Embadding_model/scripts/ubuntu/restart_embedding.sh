#!/usr/bin/env bash
# restart_embedding.sh — stop then start the embedding server.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
"$HERE/stop_embedding.sh"
"$HERE/start_embedding.sh"