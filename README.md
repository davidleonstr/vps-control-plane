<div align="center">
  <img src="frontend/public/assets/favicon.svg" alt="icon" width="180"/>
  <br/>

  [![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
</div>

# VPS Control Plane

Web administration panel for an Ubuntu VPS. React 18 + Tailwind, Flask + Flask-SocketIO, PostgreSQL.

## Included
- Sign-in with rotating JWT cookies, CSRF protection, optional TOTP, brute-force lockout.
- Four roles (SuperAdmin, DevOps, Developer, Auditor) enforced on every API route.
- Append-only, hash-chained audit log with filtering, integrity check and CSV export.
- Live CPU, load, memory, swap, disk and network telemetry over WebSocket.
- Process table with SIGTERM / SIGKILL, and a system information card.
- Web terminal: tabs, split panes, themes, copy/paste, resize; shells survive page navigation.
- Log explorer: live tail with rotation handling, regex and severity filters, download, custom sources.
- File manager and code editor: tree and table views, chunked upload, archives, permissions, symlinks,
  editor tabs with diff review and `.bak` copies, per-developer project folders.
- PM2 manager: process table, start/stop/restart/reload/scale/delete, live logs, `ecosystem.config.js`
  builder with a raw JSON view.
- Git deployments from GitHub: clone and pull with access token or generated deploy key, branches,
  commits and diff, build command, history with output, signed push webhooks.
- Nginx site builder (reverse proxy or static), `nginx -t` preview, rollback, enable/disable, and
  Let's Encrypt certificates with expiry countdown.
- UFW firewall, Fail2Ban jails and listening ports; firewall and SSH changes revert unless confirmed.
- systemd services with journal viewer, and a visual cron builder with run history.
- PostgreSQL databases and users, on-demand and nightly backups, restore into a new database.
- SSH keys, password login switch and login history.
- Encrypted `.env` templates written into projects, and CPU/memory/disk alerts to Discord, Slack or email.
- Responsive layout for phones and tablets.
- App shell: Ctrl+K search, host status, alert drawer, collapsible navigation, dark/light themes.

## Install on a VPS
```bash
sudo deploy/install.sh
sudo /opt/vps-control-plane/deploy/manage.sh create-admin
```
Cookies are `Secure`, so use HTTPS. Restrict access to the panel (firewall, VPN or an Nginx
`allow`/`deny` list) where you can, and enable two-factor authentication on every administrator.

## Web terminal
Off by default. To turn it on for one existing, non-root Linux user:
```bash
sudo /opt/vps-control-plane/deploy/enable-terminal.sh <username>
```
- Only `SuperAdmin` accounts with two-factor authentication can open it.
- The shell runs as that user. Root still needs that user's `sudo` password, so do not
  give the account passwordless sudo.
- Opening and closing are audited. Keystrokes and output are not recorded.
- Shells close after 30 idle minutes, or within seconds of a session or role being revoked.
- **Know the trade-off:** two-factor is enforced by the web application. Someone who fully
  compromises the panel process can open a shell as the terminal user without it.

## File manager
Off by default. It acts as one existing, non-root Linux user inside the folders you list:
```bash
sudo /opt/vps-control-plane/deploy/enable-files.sh <username> /var/www /srv
```
- `SuperAdmin` and `DevOps` reach every listed folder. A `Developer` reaches only the project folders
  assigned on the Users page. `Auditor` has no file access.
- The chosen user needs write permission on those folders. Only `SuperAdmin` can change ownership, and
  only between regular users and `www-data`.
- The audit log records paths, hashes and line counts, never file contents.
- If `nginx.conf` was installed by an earlier phase, add the `location /api/files/` block from
  `deploy/nginx.conf`; upgrades do not overwrite your Nginx configuration.
- Anyone who can edit code that a service runs can act as that service. Grant project folders with that in mind.

## Applications and deployments
Off by default. PM2 and Git run as one existing, non-root Linux user:
```bash
sudo npm install -g pm2
sudo /opt/vps-control-plane/deploy/enable-apps.sh <username> /var/www
```
The script creates a `pm2-<username>` systemd service so applications start at boot. Use **Save list**
after changing what should be restored. The user needs write permission on the folders.

| Role | Applications and deployments |
|---|---|
| SuperAdmin, DevOps | Everything |
| Developer | Own project folders only: logs, restart, reload, pull the configured branch |
| Auditor | Read the lists and history; no logs, output or diffs |

- **A build command is a shell command.** Anyone who can edit projects (SuperAdmin and DevOps) can run
  code as the deployment user, even without terminal access. Anyone who can push to a deployed branch can too.
  Do not give that user passwordless `sudo`.
- Use a read-only deploy key or a token limited to one repository: code that runs as the deployment user
  must be considered able to read the credentials used by that user.
- Pulls are fast-forward only. Local edits that conflict, or rewritten history, make the pull fail.
- `pm2 reload` is zero-downtime only for applications in cluster mode; fork mode restarts.
- Webhooks: GitHub must reach `/api/hooks/`. If you limit the panel by IP, leave that path open.
  Upgrades do not overwrite Nginx configuration, so add the `location /api/hooks/` block from `deploy/nginx.conf`.
- The first SSH connection trusts and remembers GitHub's host key.
- Restarting the panel marks a running deployment as failed.

## Sites and SSL
Off by default. List the folders static sites may be served from:
```bash
sudo /opt/vps-control-plane/deploy/enable-web.sh /var/www /srv
```
It installs Certbot if missing and reloads Nginx after each renewal.

- `SuperAdmin` and `DevOps` manage sites and certificates. `Auditor` can read the configurations.
- The panel writes the configuration from form fields; it does not accept raw Nginx text. Every change
  runs `nginx -t` and is undone if it fails.
- Sites written by hand can be viewed, enabled and disabled, but not edited or deleted. The panel's
  own site is read only.
- Certificates use the HTTP challenge (`certbot certonly --webroot`), so the domain must point to the
  server and port 80 must be open. Wildcard certificates are not supported.
- "Test only" asks Let's Encrypt for a dry run. Use it first: real requests are rate limited.
- HSTS is remembered by browsers for a year. Turn it on only when HTTPS is working for good.
- Upgrades do not overwrite Nginx configuration, so add the `location /api/web/` block from
  `deploy/nginx.conf`.

## Logs
`SuperAdmin` and `DevOps` see every source. `Developer` sees Nginx and custom application logs,
not authentication or system logs. Custom sources must be under `LOG_ROOTS`
(`/var/log`, `/var/www`, `/srv`), end in `.log` outside `/var/log`, and be readable by `vpscp`.

## Upgrade
Run `sudo deploy/install.sh` again from the new version. Data and secrets are kept. Back up first.

## Server administration
Secret templates and alerts work out of the box. The other modules are off until you enable them:
```bash
sudo /opt/vps-control-plane/deploy/enable-host.sh firewall fail2ban services database ssh cron --cron-user <user>
```
- A change to a live firewall or to password login is undone after 120 seconds unless you keep it.
  Before keeping it, check that you can still open a new SSH session.
- Firewall and SSH changes are limited to SuperAdmin; SSH changes also require two-factor authentication.
- `services` lets DevOps start, stop and restart services. `cron` runs commands as the chosen user,
  so do not give that user passwordless `sudo`.
- Backups are stored in `/var/backups/vpscp-db` on the same server. Copy them elsewhere.
- Writing a secret template into a project needs the applications module (`enable-apps.sh`).
- If `nginx.conf` came from an earlier version, add the `location /api/host/` block from `deploy/nginx.conf`.

## Local development
Needs PostgreSQL, Python 3.11+ and Node 18+.
```bash
cd backend
python3 -m venv venv && . venv/bin/activate && pip install -r requirements-dev.txt
cp .env.example .env   # fill in values; set COOKIE_SECURE=false, TRUSTED_PROXY_HOPS=0,
                       # PRIVILEGED_HELPER=, TERMINAL_HELPER=, APPS_HELPER=, WEB_HELPER=, HOST_HELPER=, FILE_LOCAL_ROOTS=/some/dir and ALLOWED_ORIGINS=http://localhost:5173
                       # (TERMINAL_LOCAL_SHELL=true opens shells as your own account)
set -a; . ./.env; set +a
flask --app app:create_app db upgrade
flask --app app:create_app create-admin
gunicorn --config gunicorn.conf.py wsgi:app

cd ../frontend && npm ci && npm run dev
```

## Tests
The test database is wiped on every test.
```bash
TEST_DATABASE_URL=postgresql+psycopg://user:pass@127.0.0.1/vpscp_test pytest
```

## Layout
```
backend/app/core/      security: tokens, RBAC, audit, validation
backend/app/system/    adapters for the operating system (all subprocesses go through runner.py)
backend/app/modules/   one folder and blueprint per domain
frontend/src/features/ one folder per feature
frontend/src/components/ shared UI and layout
deploy/                installer, systemd unit, Nginx config, root helper, database grants
```

## Known limits
- Restarting the panel closes open terminals.
- One Gunicorn worker (Socket.IO state is in memory).
- One managed host: the server the panel runs on.
- The hash chain detects edits and removals inside the log. It cannot detect removal of the newest
  entries by a database superuser; ship exports off the server if you need that.
- Pending update counts are as fresh as the last `apt update`.
