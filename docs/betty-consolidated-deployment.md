# Consolidated Betty deployment (after approved migration)

Target host root: `/mnt/cache/appdata/homelab-hub`.

- `source`: single Git checkout, integration branch `feature/homelab-redesign`.
  The restricted scanner source is in `source/scanner`.
- `config`: private existing environment/token files (mode 0600); never commit.
- `data`: live SQLite inventory and existing supporting data/UniFi CA.
- `documents`: Markdown directory and index.json, mounted at /documents.
- `backups`: verified matching SQLite and document checkpoints, private.
- `archive`: retired installation directories, container snapshots/inspection data,
  old templates and test runs; private, may contain credentials. Never commit or share.

Runtime names: `homelab-hub`, `homelab-hub-scanner`, bridge `homelab-hub-net`.
No published ports. Traefik must be persistently connected to that bridge and
route the existing authenticated HTTPS hostname to `http://homelab-hub:8000`.
FolderView input remains read-only. Scanner has NET_RAW only, read-only root,
tmpfs, no-new-privileges, scoped token/ranges, and no Docker socket.

The owner verified the consolidated installation and completed archival on
24 December 2026. Older scripts, directories and the test network are retired.
Archived legacy containers have inspection JSON and an image archive; the latest
working stopped web rollback remains in Docker. The stale Unraid Hub template
was retired, and Traefik's persistent network reference now uses the new bridge.
Do not run legacy test deployment scripts or install from the old template. The new scripts require an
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
homelab-hub:local and homelab-hub-scanner:local for local image references;
running revision-tagged images remain authoritative.

`HLH_DOCUMENTS_DIR=/documents` is required. In filesystem mode inventory import
preserves documentation. Never expose the document folder through a static
public route or share. Production requires the private `config/proxy-auth.env` and the Hub-specific
Authelia/Traefik authentication chain; see [proxy authentication](BETTY-PROXY-AUTH.md).
No manual admin token is required in the browser. Remaining
Svelte/Vite dependency advisories need a separate toolchain upgrade evaluation.
