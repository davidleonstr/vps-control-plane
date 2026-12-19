#!/usr/bin/env bash
# Run a management command with the production environment: create-admin | verify-audit
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run this script with sudo." >&2; exit 1; }
set -a
. /etc/vps-control-plane/env
set +a
cd /opt/vps-control-plane/backend
exec /opt/vps-control-plane/venv/bin/flask --app app:create_app "$@"
