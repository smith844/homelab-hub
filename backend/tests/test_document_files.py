import json
import pytest

from app.models import Document, db
from app.services.document_files import FileDocumentStore


TOKEN = {"X-Admin-Token": "test-document-token"}


@pytest.fixture()
def directory(app, tmp_path):
    root = tmp_path / "documents"
    root.mkdir()
    (root / "index.json").write_text(
        json.dumps({"version": 1, "next_id": 1, "documents": []}), encoding="utf-8"
    )
    app.config.update(DOCUMENTS_DIR=str(root), ADMIN_TOKEN="test-document-token")
    return root


def test_markdown_crud_and_external_content(client, directory):
    assert client.get("/api/docs").json["write_auth_required"] is True
    assert client.post("/api/docs", json={"title": "Denied"}).status_code == 401
    response = client.post(
        "/api/docs", json={"title": "Host / reference", "content": "# First"}, headers=TOKEN
    )
    assert response.status_code == 201
    first = response.json["data"]
    index = json.loads((directory / "index.json").read_text())
    assert index["documents"][0]["filename"] == "001-host-reference.md"
    path = directory / index["documents"][0]["filename"]
    assert path.read_text() == "# First"
    assert "content" not in index["documents"][0]
    path.write_text("Edited directly", encoding="utf-8")
    assert client.get(f"/api/docs/{first['id']}").json["data"]["content"] == "Edited directly"
    assert client.put("/api/docs/1", json={"content": "Unauthorized"}).status_code == 401
    result = client.put(
        "/api/docs/1", json={"title": "Renamed", "content": "Saved from editor"}, headers=TOKEN
    )
    assert result.status_code == 200
    assert path.read_text() == "Saved from editor"
    assert client.get("/api/docs/1").json["data"]["title"] == "Renamed"
    assert Document.query.count() == 0
    assert client.delete("/api/docs/1").status_code == 401
    assert client.delete("/api/docs/1", headers=TOKEN).status_code == 200
    assert client.get("/api/docs/1").status_code == 404
    assert not path.exists()
    # Never reuse a deleted ID.
    assert client.post("/api/docs", json={}, headers=TOKEN).json["data"]["id"] == 2


def test_hierarchy_and_cycle_validation(client, directory):
    client.post("/api/docs", json={"title": "Parent"}, headers=TOKEN)
    child = client.post("/api/docs", json={"title": "Child", "parent_id": 1}, headers=TOKEN)
    assert child.status_code == 201
    assert client.patch("/api/docs/1/move", json={"parent_id": 2}, headers=TOKEN).status_code == 400
    assert client.patch("/api/docs/2/move", json={"parent_id": 99}, headers=TOKEN).status_code == 400
    assert client.patch("/api/docs/2/move", json={"sort_order": 7}, headers=TOKEN).status_code == 200
    assert client.delete("/api/docs/1", headers=TOKEN).status_code == 200
    assert client.get("/api/docs/2").json["data"]["parent_id"] is None


def test_documents_survive_inventory_import(client, directory):
    db.session.add(Document(title="Legacy row", content="Do not modify"))
    db.session.commit()
    client.post("/api/docs", json={"title": "Independent", "content": "Keep me"}, headers=TOKEN)
    exported = client.get("/inventory/export").json
    assert exported["documents"][0]["content"] == "Keep me"
    imported = client.post("/inventory/import", json={"documents": []})
    assert imported.status_code == 200
    assert imported.json["documents_preserved"] is True
    assert client.get("/api/docs/1").json["data"]["content"] == "Keep me"
    assert Document.query.one().content == "Do not modify"


def test_index_path_traversal_and_symlinks_fail_closed(client, directory, tmp_path):
    client.post("/api/docs", json={"title": "Test"}, headers=TOKEN)
    path = directory / "index.json"
    index = json.loads(path.read_text())
    original = index["documents"][0]["filename"]
    index["documents"][0]["filename"] = "../outside.md"
    path.write_text(json.dumps(index), encoding="utf-8")
    assert client.get("/api/docs").status_code == 503
    index["documents"][0]["filename"] = original
    path.write_text(json.dumps(index), encoding="utf-8")
    outside = tmp_path / "outside.md"
    outside.write_text("must not be read", encoding="utf-8")
    (directory / original).unlink()
    try:
        (directory / original).symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation unavailable on this platform")
    response = client.get("/api/docs/1")
    assert response.status_code == 503
    assert "must not be read" not in response.get_data(as_text=True)
    assert client.put("/api/docs/1", json={"content": "Overwrite"}, headers=TOKEN).status_code == 503
    assert outside.read_text() == "must not be read"


def test_missing_index_never_falls_back(client, directory):
    db.session.add(Document(title="Old version", content="Stale"))
    db.session.commit()
    (directory / "index.json").unlink()
    assert client.get("/api/docs").status_code == 503
    assert client.post("/api/docs", json={"title": "New"}, headers=TOKEN).status_code == 503


def test_create_failure_rolls_back_file(directory, monkeypatch):
    store = FileDocumentStore(directory)
    def failure(index):
        raise OSError("simulated index write error")
    monkeypatch.setattr(store, "_save_index", failure)
    with pytest.raises(OSError):
        store.create({"title": "Uncommitted"})
    assert list(directory.glob("*.md")) == []
    assert json.loads((directory / "index.json").read_text())["next_id"] == 1
