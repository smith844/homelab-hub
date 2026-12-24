"""Configurable administrative access for management endpoints.

Proxy mode authenticates all requests and checks same-origin writes. Legacy
mode retains the existing management token configured with
``HLH_ADMIN_TOKEN`` (or ``ADMIN_TOKEN``) and sent as ``X-Admin-Token`` (or a
Bearer token). When no token is configured, management writes are disabled.
"""

import hmac
from functools import wraps

from flask import current_app, g, jsonify, request
from urllib.parse import urlsplit


def install_proxy_auth(app):
    """Authenticate every request in proxy mode, except the minimal health probe."""
    mode = app.config.get("AUTH_MODE", "token")
    if mode not in ("token", "proxy"):
        raise ValueError("Invalid HLH_AUTH_MODE")
    if mode != "proxy":
        return
    secret = app.config.get("PROXY_SECRET") or ""
    user = app.config.get("PROXY_USER") or ""
    origin = app.config.get("PROXY_ORIGIN") or ""
    parsed = urlsplit(origin)
    if (len(secret) < 32 or not user or parsed.scheme != "https"
            or not parsed.hostname or parsed.username or parsed.password
            or parsed.path or parsed.query or parsed.fragment
            or origin != f"https://{parsed.netloc}"):
        raise ValueError("Proxy authentication requires a strong secret, allowed user and HTTPS origin")

    @app.before_request
    def require_proxy_session():
        if request.path == "/api/health" and request.method in ("GET", "HEAD"):
            return None
        provided = request.headers.get("X-HLH-Proxy-Secret", "")
        identity = request.headers.get("Remote-User", "")
        if not hmac.compare_digest(provided.encode(), secret.encode()):
            return jsonify(error="Authenticated reverse proxy required"), 401
        if not hmac.compare_digest(identity.encode(), user.encode()):
            return jsonify(error="Account not authorised"), 403
        # Cookie-authenticated browser writes must originate from the Hub itself.
        if request.method not in ("GET", "HEAD") and request.headers.get("Origin") != origin:
            return jsonify(error="Request origin not authorised"), 403
        g.proxy_authenticated = True
        return None


def configured_token():
    value = current_app.config.get("ADMIN_TOKEN")
    if value is None:
        value = current_app.config.get("HLH_ADMIN_TOKEN")
    return (value or "").strip()


def request_token():
    token = request.headers.get("X-Admin-Token", "").strip()
    if token:
        return token
    authorization = request.headers.get("Authorization", "").strip()
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_app.config.get("AUTH_MODE") == "proxy":
            if not getattr(g, "proxy_authenticated", False):
                return jsonify(error="Authenticated reverse proxy required"), 401
            return view(*args, **kwargs)
        token = configured_token()
        if not token:
            return (
                jsonify(
                    error=(
                        "Administrative management is disabled; configure "
                        "HLH_ADMIN_TOKEN to enable writes"
                    )
                ),
                503,
            )
        provided = request_token()
        if not provided or not hmac.compare_digest(provided, token):
            return jsonify(error="A valid administrative token is required"), 401
        return view(*args, **kwargs)

    return wrapped
