#!/usr/bin/env bash
# Turn on server administration modules. The list you give replaces the previous one.
#   sudo deploy/enable-host.sh firewall fail2ban services database ssh cron --cron-user <user>
#   sudo deploy/enable-host.sh --disable
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run this script with sudo." >&2; exit 1; }

ENV_FILE=/etc/vps-control-plane/env
CONFIG=/etc/vps-control-plane/host.conf
HELPER=/usr/local/libexec/vpscp-host
UNIT=/etc/systemd/system/vpscp-revert.service
usage() { echo "Usage: $0 <firewall|fail2ban|services|cron|database|ssh>... [--cron-user <user>] | --disable" >&2; exit 1; }

features=()
cron_user=""
disable=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        firewall|fail2ban|services|cron|database|ssh) features+=("$1") ;;
        --cron-user) [[ $# -ge 2 ]] || usage; cron_user="$2"; shift ;;
        --disable) disable=1 ;;
        *) usage ;;
    esac
    shift
done
[[ -n $disable || ${#features[@]} -gt 0 ]] || usage
wanted() { [[ " ${features[*]-} " == *" $1 "* ]]; }

if wanted cron; then
    [[ $cron_user =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || { echo "Scheduled jobs need --cron-user <user>." >&2; exit 1; }
    uid=$(id -u "$cron_user")
    [[ $uid -ge 1000 && $uid -ne 65534 ]] || { echo "Choose a regular user, not $cron_user." >&2; exit 1; }
fi

# Undo anything still waiting for confirmation before the settings change.
[[ -f $CONFIG && -x $HELPER ]] && "$HELPER" revert-all

if [[ -n $disable ]]; then
    : > "$CONFIG"
    rm -f /etc/cron.d/vpscp-db-backup
    systemctl disable vpscp-revert.service 2>/dev/null || true
    rm -f "$UNIT"
    helper=""
else
    packages=()
    wanted firewall && packages+=(ufw iproute2)
    wanted fail2ban && packages+=(fail2ban)
    wanted cron && packages+=(cron)
    wanted database && packages+=(postgresql)
    wanted ssh && packages+=(openssh-server)
    [[ ${#packages[@]} -eq 0 ]] || apt-get install -y "${packages[@]}"
    {
        for feature in "${features[@]}"; do echo "feature=$feature"; done
        [[ -z $cron_user ]] || echo "cron_user=$cron_user"
    } > "$CONFIG"
    # A reboot inside the confirmation window must not keep an unconfirmed change.
    cat > "$UNIT" <<UNITFILE
[Unit]
Description=Undo unconfirmed control plane firewall and SSH changes
After=ufw.service ssh.service

[Service]
Type=oneshot
ExecStart=$HELPER revert-all

[Install]
WantedBy=multi-user.target
UNITFILE
    systemctl enable vpscp-revert.service
    helper=$HELPER
fi
chown root:root "$CONFIG"
chmod 0644 "$CONFIG"
sed -i "s|^HOST_HELPER=.*|HOST_HELPER=$helper|" "$ENV_FILE"
systemctl daemon-reload
systemctl restart vps-control-plane
if [[ -z $helper ]]; then
    echo "Server administration disabled. Firewall rules, cron jobs and SSH settings stay as they are."
else
    echo "Enabled: ${features[*]}"
fi
