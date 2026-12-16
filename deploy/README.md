# Deployment configuration (tracked)

This directory holds tracked deployment configuration so production is
reproducible instead of existing only on a server.

## Contents

| Path | Purpose |
|---|---|
| `nginx/pamoja.conf` | Host-level nginx site (TLS termination, HTTP/2) for `pamoja.space`. Live copy: `/etc/nginx/sites-enabled/default` on Server 1. |
| `../docker-compose.prod.yml` | Production compose overlay for Server 1 (resource limits, private-network port bindings, pgpass mount). Contains no secrets. |
| `../../scripts/deploy/backup_server_config.sh` | Backs up server-only config (nginx, compose overlays, `.env*`, `.pgpass-container`) to a 0600 archive + SHA256 manifest. |

## Rules

- **Never commit secrets.** `.env*`, `.pgpass-container`, `valhalla.json`, and
  `valhalla_data/` stay gitignored and server-only.
- Before changing any server-managed file, run
  `bash scripts/deploy/backup_server_config.sh` and pull the archive off-host.
- Keep `nginx/pamoja.conf` in sync with the live host config. HTTP/2 is enabled
  via the `http2` parameter on the 443 listeners.
- The `docker/nginx/*` files are for the (disabled) docker nginx profile; do not
  confuse them with the host nginx site.

## Apply

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
sudo cp deploy/nginx/pamoja.conf /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```
