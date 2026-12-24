# Consolidated Betty deployment (after approved migration)

Target host root: `/mnt/cache/appdata/homelab-hub`.

- `source`: single Git checkout, integration branch `feature/homelab-redesign`.
  The restricted scanner source is in `source/scanner`.
- `config`: private existing environment/token files (mode 0600); never commit.
- `data`: live SQLite inventory and existing supporting data/UniFi CA.
- `documents`: Markdown directory and index.json, mounted at /documents.
- `backups`: verified matching SQLite and document checkpoints, private.

Runtime names: `homelab-hub`, `homelab-hub-scanner`, bridge `homelab-hub-net`.
No published ports. Traefik must be persistently connected to that bridge and
route the existing authenticated HTTPS hostname to `http://homelab-hub:8000`.
FolderView input remains read-only. Scanner has NET_RAW only, read-only root,
tmpfs, no-new-privileges, scoped token/ranges, and no Docker socket.

The old scripts and directories are historical rollback resources during
migration. Do not run them as routine updates after cutover. Initial migration
is separate and requires owner approval, current backups, explicit network
and template changes, and positive verification. The new scripts require an
established running consolidated installation, a clean checkout on the
integration branch, and an explicit deployment argument.

After cutover and explicit approval for each deployment, run from Betty:

```sh
bash /mnt/cache/appdata/homelab-hub/source/scripts/deploy-betty-scanner.sh --deploy
bash /mnt/cache/appdata/homelab-hub/source/scripts/deploy-betty.sh --deploy
```

Run the scanner script only when a scanner update is actually needed. Build
revision tags and retain previous stopped containers. The web script quiesces
the app and saves a SQLite backup plus the complete documents directory, then
checks SQLite integrity and the presence of index.json. Replacing the container
does not freeze the shared volumes. Do not restore a backup or restart an old
image blindly; confirm schema compatibility and independently approve any
destructive restoration. Successful deployments also tag local images as
homelab-hub:local and homelab-hub-scanner:local for Unraid template metadata;
running revision-tagged images remain authoritative.

`HLH_DOCUMENTS_DIR=/documents` is required. In filesystem mode inventory import
preserves documentation. Never expose the document folder through a static
public route or share. Retain the approved authentication middleware. Remaining
Svelte/Vite dependency advisories need a separate toolchain upgrade evaluation.
