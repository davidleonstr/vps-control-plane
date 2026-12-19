#!/usr/bin/env bash
# Turn on Nginx site and certificate management.
#   sudo deploy/enable-web.sh <static-folder> [<static-folder> ...]     e.g. /var/www /srv
#   sudo deploy/enable-web.sh --disable
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run this script with sudo." >&2; exit 1; }

ENV_FILE=/etc/vps-control-plane/env
CONFIG=/etc/vps-control-plane/web.conf

if [[ ${1:-} == --disable ]]; then
    : > "$CONFIG"
    helper=""
else
    [[ $# -ge 1 ]] || { echo "Usage: $0 <static-folder> [<static-folder> ...] | --disable" >&2; exit 1; }
    content=""
    for folder in "$@"; do
        real=$(realpath -e "$folder")
        [[ -d $real && $real != / && $real =~ ^/[A-Za-z0-9._/-]+$ ]] || { echo "Not a usable folder: $folder" >&2; exit 1; }
        case "$real/" in
            /etc/*|/root/*|/home/|/opt/vps-control-plane/*|/proc/*|/sys/*|/dev/*) echo "Folder not allowed: $folder" >&2; exit 1 ;;
        esac
        content+="root=$real"$'\n'
    done
    command -v certbot >/dev/null || apt-get install -y certbot
    install -d -m 0755 /var/lib/vpscp-acme
    # Nginx has to reload after certbot renews a certificate.
    install -d -m 0755 /etc/letsencrypt/renewal-hooks/deploy
    printf '#!/bin/sh\nsystemctl reload nginx\n' > /etc/letsencrypt/renewal-hooks/deploy/vpscp-reload-nginx
    chmod 0755 /etc/letsencrypt/renewal-hooks/deploy/vpscp-reload-nginx
    printf '%s' "$content" > "$CONFIG"
    helper=/usr/local/libexec/vpscp-web
fi
chown root:root "$CONFIG"
chmod 0644 "$CONFIG"
sed -i "s|^WEB_HELPER=.*|WEB_HELPER=$helper|" "$ENV_FILE"
systemctl restart vps-control-plane
if [[ -n $helper ]]; then echo "Web management enabled."; else echo "Web management disabled."; fi
