---
name: add-service
description: Use when adding a new Docker service to this homeserver ansible stack — creating a new roles/containers/tasks/<name>.yml, wiring it into main.yml, and optionally adding a homepage tile or vault secret. Triggered by "add a service", "add a container", "add <something> to homeserver", "scaffold a new service".
---

# Add a service to the ansible stack

Walks through creating a new containerized service in this repo end-to-end: task file, import wiring, optional homepage tile, optional vault secret. The DRY refactor in `setup.yml` means **no manual edit to setup.yml is needed** — services are auto-discovered via `query('varnames', '_service$')`.

## When to use

- User asks to add a new container, service, or tile
- User asks to "scaffold" a new ansible service
- User describes a docker image they want to run on the homeserver

## When NOT to use

- Modifying an *existing* service (just edit its task file directly)
- One-off `docker run` test (not infrastructure)
- Service that isn't containerized

## Workflow

Follow these steps in order. Use `AskUserQuestion` for each user prompt — never make assumptions about the service shape.

### Step 1 — Gather core service details

Ask the user (one `AskUserQuestion` call, multiple questions):

- **Service name** (lowercase, single word — used as filename, container name, network alias)
- **Docker image** (e.g. `lscr.io/linuxserver/foo:latest`, `ghcr.io/owner/repo:tag`)
- **Primary port mapping** (e.g. `8080:8080` — or `none` if internal-only)
- **Uses media storage?** (yes/no — determines whether to bind `{{ media_dir }}`)
- **Uses linuxserver.io image conventions?** (yes/no — determines PUID/PGID/TZ env vars)

### Step 2 — Look at a similar existing service

Read 1-2 existing task files that match the new service's shape:
- linuxserver-style → `roles/containers/tasks/sonarr.yml`, `radarr.yml`
- ghcr image with secrets → `roles/containers/tasks/mymcp.yml`, `trilium.yml`
- Simple stateful app → `roles/containers/tasks/mealie.yml`, `actual.yml`
- Device passthrough / host networking → `roles/containers/tasks/beszel.yml`, `jellyfin.yml`
- Service that renders a config file → `roles/containers/tasks/karutuogg.yml`, `vibravid.yml`

Use whichever is closest as the template — don't reinvent the volume/env pattern.

### Step 3 — Generate the task file

Create `roles/containers/tasks/<name>.yml`. Standard skeleton:

```yaml
---
- name: Configure <Name> service
  ansible.builtin.set_fact:
    <name>_service:
      name: <name>
      image: <image>
      container_name: <name>
      ports:
        - "<host>:<container>"
      volumes:
        - ./<name>/config:/config
        # add {{ media_dir }}/... bindings only if needed
      environment:
        - "PUID={{ puid }}"      # only if linuxserver
        - "PGID={{ pgid }}"      # only if linuxserver
        - "TZ={{ tz }}"
      networks:
        - qnet
      restart: unless-stopped
```

**Rules:**
- Always set `name`, `container_name`, `image` at the top
- Everything except `name` is passed to Compose verbatim (`compose.yml.j2` dumps the dict), so any Compose key works: `healthcheck`, `deploy.resources`, `network_mode`, long-form `depends_on`, …
- Use `{{ media_dir }}/<subdir>` for media bindings (never hardcode `/media` or `/mnt/das`)
- Use `{{ tz }}`, `{{ puid }}`, `{{ pgid }}` for those env vars — never hardcode
- Always `networks: [qnet]` and `restart: unless-stopped`. A service that needs the shared Postgres also joins `db-shared`; a service with its own database/cache gets a new `internal: true` network in `compose.yml.j2` and puts the database on that network only (see `immich.yml`, `karutuogg.yml`)
- The fact name MUST end in `_service` (e.g. `foo_service`) — `setup.yml` auto-discovers via `query('varnames', '_service$')`. If you skip this convention, the service won't appear in the rendered compose.
- **No directory-creation task.** `setup.yml` creates every `./…` and `{{ media_dir }}/…` bind-mount directory (owned by `{{ username }}`) before rendering compose. A mount whose basename has an extension is treated as a file and skipped. Only add an `ansible.builtin.file` task when the service renders a config file into a directory before compose runs (see `karutuogg.yml`, `vibravid.yml`).
- Don't add `ports:` for services only other containers talk to — published ports bypass UFW
- A service whose traffic must leave through Proton VPN sets `network_mode: "service:gluetun"` and drops `networks` and `ports`; its ports and its `qnet` alias go on gluetun instead (see `qbittorrent.yml`, `gluetun.yml`, `docs/vpn.md`)

### Step 4 — Wire into main.yml

Edit `roles/containers/tasks/main.yml` and add the import in alphabetical order with the others:

```yaml
- import_tasks: <name>.yml
```

**Do NOT** touch `setup.yml` — it auto-discovers.

### Step 5 — Vault secret (if applicable)

Ask: "Does this service need a secret (API key, password, token)?"

If yes:
1. Edit the vault: `ansible-vault edit group_vars/all/vault.yml`
   - Add `<NAME>_KEY: "..."` (or similar) in ALL_CAPS
2. Add reference in `group_vars/all/services.yml`:
   ```yaml
   <name>_key: "{{ <NAME>_KEY }}"
   ```
3. Reference in the task file as `{{ <name>_key }}` (quote env vars: `- "API_KEY={{ <name>_key }}"`)

Do NOT touch `vault.yml` content via the regular Edit tool — it's encrypted. Use `ansible-vault edit` and have the user do it interactively if needed.

### Step 6 — Homepage entries

Homepage has three tabs (Home, Media, Server), set by `layout` in `roles/containers/files/homepage_config/settings.yaml`. Every entry goes in `roles/containers/templates/services.yaml.j2`.

1. **Server tab, always.** Append `["<Name>", "<icon>", "<container_name>", <href or none>]` to the fitting group of `server_groups` at the top of the template (Utility, Infrastruttura, Download, Media server). The loop renders it as a status row.
2. **Home launcher, if the user opens it daily.** Ask. If yes, add an entry to the `App` group with `icon`, `href`, `server: server-docker` and `container`, and no widget.
3. **Widget card, if Homepage has a widget for the service.** Ask where it belongs: a Home column (`Casa`, `Media`, `Fuori`) or the Media tab (`Arr`, `Libreria`). The card carries `icon`, `href`, `description`, `server`, `container` and the `widget` block; a key comes from Step 5.

Group names are unique across tabs. A new group needs a `layout` entry with its `tab`, otherwise it lands on every tab.

Icons resolve by name from a CDN: `<name>.png` from homarr-labs dashboard-icons, `sh-<name>` from selfh.st, `mdi-<name>` from Material Design Icons. A wrong name renders a broken image, so check it first: `curl -s -o /dev/null -w '%{http_code}' https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/<name>.png` must print `200`.

### Step 7 — Verify

Run:

```bash
ansible-playbook --syntax-check site.yml
```

If it passes, you're done. Output to the user:

- Files created / modified (list with paths)
- Whether vault edit is needed (and the command)
- Whether icon needs to be added (and the path)
- Next commands to run: `ansible-playbook -t containers site.yml --check --diff` to preview, then `ansible-playbook -t containers site.yml -e compose_services=<name>` to deploy just this service

## Common mistakes

| Mistake | Fix |
|---|---|
| Forgot the `_service` suffix on the fact name | Rename to `<name>_service` — setup.yml won't pick it up otherwise |
| Hardcoded `/media`, `/mnt/das`, `1000`, `Europe/Rome` | Use `{{ media_dir }}`, `{{ puid }}`, `{{ pgid }}`, `{{ tz }}` |
| Edited `setup.yml` | Revert. Auto-discovery handles it. |
| Edited vault.yml with Edit tool | It's encrypted — use `ansible-vault edit` instead |
| Skipped quoting env vars with jinja (e.g. `- PUID={{ puid }}`) | Yamllint flags unquoted templates; wrap as `- "PUID={{ puid }}"` |
| Missing `restart: unless-stopped` or `networks: [qnet]` | Standard for every service — add them |
| Added a "Setup directories" task for plain bind mounts | Remove it — `setup.yml` derives directories from `volumes` |
| `network_mode: host` together with `networks: [qnet]` | Compose rejects the combination — drop `networks` (see beszel-agent) |

## Quick reference: per-file checklist

- [ ] `roles/containers/tasks/<name>.yml` — created
- [ ] `roles/containers/tasks/main.yml` — `import_tasks: <name>.yml` added
- [ ] `group_vars/all/vault.yml` — secret added (if applicable)
- [ ] `group_vars/all/services.yml` — secret ref added (if applicable)
- [ ] `roles/containers/templates/services.yaml.j2` — `server_groups` row; launcher and widget card if applicable
- [ ] `ansible-playbook --syntax-check site.yml` passes
