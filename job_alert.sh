#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$(readlink -f "$0" 2>/dev/null || echo "$0")")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 isn't installed. Install python (e.g. sudo pacman -S python) and run again."
  exit 1
fi

if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)'; then
  echo "Python 3.8+ is required (found: $(python3 --version))."
  exit 1
fi

exec python3 job_alert.py "$@"
