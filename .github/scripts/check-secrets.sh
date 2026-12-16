#!/usr/bin/env bash
set -euo pipefail

# Keep the existing package command while using one scanner in local checks and CI.
script_directory=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec python3 "$script_directory/check_secrets.py" "$@"
