#!/usr/bin/env bash
# Fresh install or upgrade on Ubuntu 24.04+. Run from the project root: sudo deploy/install.sh
set -euo pipefail
umask 022
[[ $EUID -eq 0 ]] || { echo "Run this script with sudo." >&2; exit 1; }

SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/vps-control-plane
ENV_DIR=/etc/vps-control-plane

apt-get update
apt-get install -y python3-venv postgresql nginx nodejs npm sudo ssl-cert git openssh-client

id vpscp >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin vpscp
# The adm group grants read access to the system and Nginx logs.
usermod -aG adm vpscp
install -d -m 0755 "$APP" "$APP/backend" "$APP/frontend" "$APP/deploy"
(cd "$SOURCE/backend" && tar --exclude=.env --exclude=venv --exclude=__pycache__ --exclude=.pytest_cache -cf - .) | tar -xf - -C "$APP/backend"
cp -r "$SOURCE/deploy/." "$APP/deploy/"
(cd "$SOURCE/frontend" && tar --exclude=node_modules --exclude=dist -cf - .) | tar -xf - -C "$APP/frontend"

# Scripts that run as root must not stay writable by whoever unpacked the release.
chown -R root:root "$APP/backend" "$APP/frontend" "$APP/deploy"

python3 -m venv "$APP/venv"
"$APP/venv/bin/pip" install -r "$APP/backend/requirements.txt"
(cd "$APP/frontend" && npm ci && npm run build)

install -d -m 0750 -o root -g vpscp "$ENV_DIR"
if [[ ! -f "$ENV_DIR/env" ]]; then
    app_password=$(openssl rand -hex 24)
    owner_password=$(openssl rand -hex 24)
    fernet=$(head -c 32 /dev/urandom | base64 | tr '+/' '-_')
    (
        umask 077
        sed -e "s|^SECRET_KEY=.*|SECRET_KEY=$(openssl rand -hex 48)|" \
            -e "s|^DATA_ENCRYPTION_KEY=.*|DATA_ENCRYPTION_KEY=$fernet|" \
            -e "s|CHANGE_ME|$app_password|" "$APP/backend/.env.example" > "$ENV_DIR/env"
        echo "OWNER_DATABASE_URL=postgresql+psycopg://vpscp_owner:$owner_password@127.0.0.1/vpscp" > "$ENV_DIR/migrate.env"
    )
    chgrp vpscp "$ENV_DIR/env"
    chmod 0640 "$ENV_DIR/env"
    # Passwords go through stdin so they never appear in the process list.
    sudo -u postgres psql -v ON_ERROR_STOP=1 <<SQL
CREATE ROLE vpscp_owner LOGIN PASSWORD '$owner_password';
CREATE ROLE vpscp_app LOGIN PASSWORD '$app_password';
CREATE DATABASE vpscp OWNER vpscp_owner;
SQL
fi

(
    set -a
    . "$ENV_DIR/env"
    . "$ENV_DIR/migrate.env"
    DATABASE_URL="$OWNER_DATABASE_URL"
    cd "$APP/backend"
    "$APP/venv/bin/flask" --app app:create_app db upgrade
)
sudo -u postgres psql -v ON_ERROR_STOP=1 -d vpscp < "$APP/deploy/grants.sql"

install -D -m 0755 -o root -g root "$APP/deploy/vpscp-helper" /usr/local/libexec/vpscp-helper
install -m 0755 -o root -g root "$APP/deploy/vpscp-shell" /usr/local/libexec/vpscp-shell
install -m 0755 -o root -g root "$APP/backend/app/system/fileworker.py" /usr/local/libexec/vpscp-files
install -m 0755 -o root -g root "$APP/backend/app/system/appworker.py" /usr/local/libexec/vpscp-apps
install -m 0755 -o root -g root "$APP/backend/app/system/webworker.py" /usr/local/libexec/vpscp-web
install -m 0755 -o root -g root "$APP/backend/app/system/hostworker.py" /usr/local/libexec/vpscp-host
install -m 0755 -o root -g root "$APP/backend/app/system/cronrun.py" /usr/local/libexec/vpscp-cronrun
grep -q '^HOST_HELPER=' "$ENV_DIR/env" || echo 'HOST_HELPER=' >> "$ENV_DIR/env"
grep -q '^WEB_HELPER=' "$ENV_DIR/env" || echo 'WEB_HELPER=' >> "$ENV_DIR/env"
grep -q '^APPS_HELPER=' "$ENV_DIR/env" || echo 'APPS_HELPER=' >> "$ENV_DIR/env"
grep -q '^FILE_HELPER=' "$ENV_DIR/env" || echo 'FILE_HELPER=' >> "$ENV_DIR/env"
[[ -f "$ENV_DIR/terminal-users" ]] || install -m 0644 -o root -g root /dev/null "$ENV_DIR/terminal-users"
# Upgrades keep the existing env file, so add settings introduced since it was written.
grep -q '^TERMINAL_HELPER=' "$ENV_DIR/env" || cat >> "$ENV_DIR/env" <<'SETTINGS'
TERMINAL_HELPER=/usr/local/libexec/vpscp-shell
TERMINAL_USER=
SETTINGS
visudo -cf "$APP/deploy/sudoers-vpscp"
install -m 0440 "$APP/deploy/sudoers-vpscp" /etc/sudoers.d/vpscp

install -m 0644 "$APP/deploy/vps-control-plane.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable vps-control-plane
systemctl restart vps-control-plane

if [[ ! -f /etc/nginx/sites-available/vps-control-plane ]]; then
    install -m 0644 "$APP/deploy/nginx.conf" /etc/nginx/sites-available/vps-control-plane
    ln -sf /etc/nginx/sites-available/vps-control-plane /etc/nginx/sites-enabled/vps-control-plane
fi
nginx -t
systemctl reload nginx

cat <<'DONE'

Installed. Next steps:
  1. Set your domain in /etc/nginx/sites-available/vps-control-plane, then reload Nginx.
  2. Issue a certificate: apt-get install certbot python3-certbot-nginx && certbot --nginx -d your.domain
  3. Create the first administrator: sudo /opt/vps-control-plane/deploy/manage.sh create-admin
  4. Optional, web terminal (off by default): sudo /opt/vps-control-plane/deploy/enable-terminal.sh <username>
  5. Optional, file manager (off by default): sudo /opt/vps-control-plane/deploy/enable-files.sh <username> /var/www
  6. Optional, apps and deployments (off by default): sudo npm install -g pm2
     sudo /opt/vps-control-plane/deploy/enable-apps.sh <username> /var/www
  7. Optional, Nginx sites and SSL (off by default): sudo /opt/vps-control-plane/deploy/enable-web.sh /var/www
  8. Optional, server administration (off by default):
     sudo /opt/vps-control-plane/deploy/enable-host.sh firewall fail2ban services database ssh cron --cron-user <username>
     Secret templates and alerts are part of the panel and need no extra step.
DONE
