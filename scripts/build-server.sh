#!/usr/bin/env bash
# Build the full Python package and host from an offline assembly.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
PYTHONPATH="$root/scripts" python3 -B - "$1" <<'PY'
import sys
from pathlib import Path
from images import server_images
print(server_images(Path(sys.argv[1]).resolve()))
PY
