#!/usr/bin/env bash
# Allow the web terminal to open shells as one existing, non-root user.
#   sudo deploy/enable-terminal.sh <username>    turn on
#   sudo deploy/enable-terminal.sh --disable     turn off
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run this script with sudo." >&2; exit 1; }
[[ $# -eq 1 ]] || { echo "Usage: $0 <username> | --disable" >&2; exit 1; }

ENV_FILE=/etc/vps-control-plane/env
LIST=/etc/vps-control-plane/terminal-users

if [[ $1 == --disable ]]; then
    : > "$LIST"
    user=""
else
    user=$1
    uid=$(id -u "$user")
    (( uid >= 1000 && uid != 65534 )) || { echo "Choose a regular account, not root or a system user." >&2; exit 1; }
    echo "$user" > "$LIST"
    if sudo -l -U "$user" | grep -q NOPASSWD; then
        echo "WARNING: $user has passwordless sudo, so the web terminal would give root without a password." >&2
    fi
fi
chown root:root "$LIST"
chmod 0644 "$LIST"
sed -i "s|^TERMINAL_USER=.*|TERMINAL_USER=$user|" "$ENV_FILE"
systemctl restart vps-control-plane
if [[ -n $user ]]; then echo "Web terminal enabled for $user."; else echo "Web terminal disabled."; fi
