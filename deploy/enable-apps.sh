#!/usr/bin/env bash
# Turn on Git deployments and PM2 management. Both run as one existing, non-root user.
#   sudo deploy/enable-apps.sh <username> <folder> [<folder> ...]
#   sudo deploy/enable-apps.sh --disable
# PM2 must be installed for that user to run: sudo npm install -g pm2
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run this script with sudo." >&2; exit 1; }

ENV_FILE=/etc/vps-control-plane/env
CONFIG=/etc/vps-control-plane/apps.conf
usage() { echo "Usage: $0 <username> <folder> [<folder> ...] | --disable" >&2; exit 1; }

if [[ ${1:-} == --disable ]]; then
    : > "$CONFIG"
    helper=""
else
    [[ $# -ge 2 ]] || usage
    user=$1
    shift
    uid=$(id -u "$user")
    (( uid >= 1000 && uid != 65534 )) || { echo "Choose a regular account, not root or a system user." >&2; exit 1; }
    home=$(getent passwd "$user" | cut -d: -f6)
    pm2=$(command -v pm2 || true)
    [[ -n $pm2 ]] || { echo "PM2 was not found. Install it first: sudo npm install -g pm2" >&2; exit 1; }
    content="user=$user"$'\n'"pm2=$pm2"
    for folder in "$@"; do
        real=$(realpath -e "$folder")
        [[ -d $real && $real != / ]] || { echo "Not a usable folder: $folder" >&2; exit 1; }
        case "$real/" in
            /etc/*|/opt/vps-control-plane/*|/proc/*|/sys/*|/dev/*) echo "Folder not allowed: $folder" >&2; exit 1 ;;
        esac
        content+=$'\n'"root=$real"
        sudo -u "$user" test -w "$real" || echo "Warning: $user cannot write to $real, so cloning into it will fail." >&2
    done
    printf '%s\n' "$content" > "$CONFIG"
    helper=/usr/local/libexec/vpscp-apps

    # One PM2 daemon per user, started at boot and independent of the panel.
    unit=/etc/systemd/system/pm2-$user.service
    if [[ ! -f $unit ]]; then
        cat > "$unit" <<UNIT
[Unit]
Description=PM2 process manager for $user
After=network.target

[Service]
Type=forking
User=$user
Environment=PM2_HOME=$home/.pm2
Environment=PATH=$home/.local/bin:/usr/local/bin:/usr/bin:/bin
PIDFile=$home/.pm2/pm2.pid
ExecStart=$pm2 resurrect
ExecReload=$pm2 reload all
ExecStop=$pm2 kill
Restart=on-failure
LimitNOFILE=65536

[Install]
WantedBy=multi-user.target
UNIT
    fi
    systemctl daemon-reload
    systemctl enable "pm2-$user.service"
    # A daemon that is already running keeps its processes; only start when there is none.
    if ! { [[ -f $home/.pm2/pm2.pid ]] && kill -0 "$(cat "$home/.pm2/pm2.pid")" 2>/dev/null; }; then
        systemctl start "pm2-$user.service"
    fi
fi
chown root:root "$CONFIG"
chmod 0644 "$CONFIG"
sed -i "s|^APPS_HELPER=.*|APPS_HELPER=$helper|" "$ENV_FILE"
systemctl restart vps-control-plane
if [[ -n $helper ]]; then echo "Applications and deployments enabled."; else echo "Applications and deployments disabled."; fi
