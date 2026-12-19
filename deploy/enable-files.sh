#!/usr/bin/env bash
# Turn on the file manager. It acts with the permissions of one existing, non-root user.
#   sudo deploy/enable-files.sh <username> <folder> [<folder> ...]
#   sudo deploy/enable-files.sh --disable
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run this script with sudo." >&2; exit 1; }

ENV_FILE=/etc/vps-control-plane/env
CONFIG=/etc/vps-control-plane/files.conf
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
    content="user=$user"
    for folder in "$@"; do
        real=$(realpath -e "$folder")
        [[ -d $real && $real != / ]] || { echo "Not a usable folder: $folder" >&2; exit 1; }
        case "$real/" in
            /etc/vps-control-plane/*|/opt/vps-control-plane/*|/proc/*|/sys/*|/dev/*) echo "Folder not allowed: $folder" >&2; exit 1 ;;
        esac
        content+=$'\n'"root=$real"
    done
    printf '%s\n' "$content" > "$CONFIG"
    helper=/usr/local/libexec/vpscp-files
fi
chown root:root "$CONFIG"
chmod 0644 "$CONFIG"
sed -i "s|^FILE_HELPER=.*|FILE_HELPER=$helper|" "$ENV_FILE"
systemctl restart vps-control-plane
if [[ -n $helper ]]; then echo "File manager enabled."; else echo "File manager disabled."; fi
