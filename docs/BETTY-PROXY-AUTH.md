# Consolidated Betty: Authelia authentication

The production Hub at `hub.smitharend.com` uses Authelia through Traefik.
The browser does not enter or store a Hub administrative token. Legacy token
mode is retained only for older/local deployments and API clients.

## Required configuration

- Preserve the Hub-specific Authelia MFA policy before the wildcard LAN bypass,
  and deny externally sourced requests. Confirm trusted forwarded headers at
  the proxy and make sure no other router exposes this service.
- The existing Authelia forward-auth middleware must replace incoming
  `Remote-User` with the verified user identity. After that middleware,
  configure a Hub-only headers middleware that overwrites
  `X-HLH-Proxy-Secret` with a randomly generated secret. Never use this header
  on other routes. Never send it to the browser, log it, or commit it.
- Store these values in `/mnt/cache/appdata/homelab-hub/config/proxy-auth.env`
  with mode 600: `HLH_AUTH_MODE=proxy`, `HLH_PROXY_SECRET` (at least 32
  characters, cryptographically random), `HLH_PROXY_USER` (exact Authelia
  username), and `HLH_PROXY_ORIGIN=https://hub.smitharend.com`.
- The proxy secret is an internal credential, separate from the scanner's
  service token. Protect the Traefik dynamic configuration, backups and
  administrative API/dashboard; access to them must be restricted to admins.
- Use the private Docker bridge only; publish no host port.
- The deployment script clears legacy admin token environment variables in
  the replacement container while preserving other integration settings.

## Operation and verification

All production routes require the proxy secret and exact allowed user, except
the minimal health endpoint. Unsafe request methods also need the exact HTTPS
Origin header. Proxy mode disables CORS. A missing or invalid proxy configuration
must fail closed. Legacy browser session tokens are removed when the app detects
proxy mode. Reviewed reconciliation preview tokens and scanner transport tokens
are not browser admin credentials and are unchanged.

After an explicitly approved deployment, verify unauthenticated HTTPS is
redirected/denied, direct API requests are rejected even with a forged identity,
and authenticated document save, scan, UniFi refresh, group management,
and reconciliation controls work without a browser admin token.
Never perform actual inventory changes just for authentication testing.

The normal deployment script builds and validates before stopping the current
container, backs up SQLite and Markdown while quiesced, preserves the previous
container, and performs direct-access denial and authenticated internal health
checks. Keep the previous proxy config and backup until the browser checks pass.
