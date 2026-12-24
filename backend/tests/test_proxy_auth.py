import json
import pytest

from app import create_app
from app.config import Config

SECRET = "test-proxy-secret-" + "a" * 32
ORIGIN = "https://hub.example.test"
HEADERS = {"X-HLH-Proxy-Secret": SECRET, "Remote-User": "owner"}
WRITE = {**HEADERS, "Origin": ORIGIN}


@pytest.fixture
def proxy_client(tmp_path):
    root = tmp_path / 'documents'
    root.mkdir()
    (root / 'index.json').write_text(json.dumps({'version': 1, 'next_id': 1, 'documents': []}), encoding='utf-8')
    class ProxyConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'test.db'}"
        AUTH_MODE = "proxy"
        PROXY_SECRET = SECRET
        PROXY_USER = "owner"
        PROXY_ORIGIN = ORIGIN
        ADMIN_TOKEN = "legacy-token"
        DOCUMENTS_DIR = str(root)
        SCANNER_URL = ""
        SCANNER_TOKEN = ""

    return create_app(ProxyConfig).test_client()


@pytest.mark.parametrize("path", ["/", "/api/docs", "/api/auth-mode", "/api/network-discovery/config", "/api/hardware"])
def test_direct_requests_denied(proxy_client, path):
    assert proxy_client.get(path).status_code == 401
    assert proxy_client.get(path, headers={"Remote-User": "owner"}).status_code == 401
    assert proxy_client.get(path, headers={"X-Admin-Token": "legacy-token"}).status_code == 401


def test_proxy_session_and_health(proxy_client):
    assert proxy_client.get("/api/health").json == {"status": "ok"}
    assert proxy_client.get("/api/auth-mode", headers=HEADERS).json == {"mode": "proxy"}
    assert proxy_client.get("/api/docs", headers=HEADERS).status_code == 200
    assert proxy_client.get("/api/docs", headers={**HEADERS, "Remote-User": "other"}).status_code == 403
    assert proxy_client.get("/api/docs", headers={**HEADERS, "Remote-User": ""}).status_code == 403
    assert proxy_client.get("/api/docs", headers={**HEADERS, "X-HLH-Proxy-Secret": "wrong"}).status_code == 401


def test_origin_required_and_authorised_write(proxy_client):
    for headers in (HEADERS, {**HEADERS, "Origin": "https://other.example.test"}, {**HEADERS, "Origin": "null"}):
        assert proxy_client.post("/api/docs", headers=headers, json={"title": "Blocked"}).status_code == 403
    result = proxy_client.post("/api/docs", headers=WRITE, json={"title": "Allowed", "content": "Notes"})
    assert result.status_code == 201
    doc_id = result.json["data"]["id"]
    assert proxy_client.put(f"/api/docs/{doc_id}", headers=WRITE, json={"content": "Edited"}).status_code == 200
    assert proxy_client.delete(f"/api/docs/{doc_id}", headers=WRITE).status_code == 200
    assert "Access-Control-Allow-Origin" not in result.headers


def test_admin_decorator_allows_proxy_but_not_direct_scan(proxy_client, monkeypatch):
    path = "/api/network-discovery/scan"
    assert proxy_client.post(path, headers={"X-Admin-Token": "legacy-token"}, json={}).status_code == 401
    assert proxy_client.post(path, headers=HEADERS, json={}).status_code == 403
    # Mock the scanner transport; no real network is touched.
    monkeypatch.setattr("app.routes.network_discovery.start_scan",
                        lambda target, scan_type, ports: {"target": target, "status": "running"})
    response = proxy_client.post(path, headers=WRITE, json={"target": "192.168.1.0/24"})
    assert response.status_code == 202
    assert response.json["scan"]["status"] == "running"


def test_proxy_configuration_fails_closed(tmp_path):
    class InvalidConfig(Config):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'bad.db'}"
        AUTH_MODE = "proxy"
        PROXY_SECRET = ""
        PROXY_USER = "owner"
        PROXY_ORIGIN = ORIGIN

    with pytest.raises(ValueError):
        create_app(InvalidConfig)
