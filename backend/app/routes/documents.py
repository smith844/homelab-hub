from flask import Blueprint, current_app, jsonify, request
from ..services.admin_auth import admin_required
from ..services.document_files import DocumentStoreError, FileDocumentStore

from ..models import db, Document

bp = Blueprint("documents", __name__, url_prefix="/api/docs")


def _directory():
    return current_app.config.get("DOCUMENTS_DIR")


def _file_call(operation, write=False):
    def execute():
        try:
            return operation(FileDocumentStore(_directory()))
        except DocumentStoreError as exc:
            return jsonify(error=str(exc)), exc.status
        except (OSError, UnicodeError):
            current_app.logger.exception("Filesystem document operation failed")
            return jsonify(error="Document storage is unavailable"), 503
    return admin_required(execute)() if write else execute()


def _document_response(doc, status=200):
    return jsonify(data=doc), status


def _file_list(store):
    docs = store.list()
    return jsonify(data=docs, count=len(docs), storage="markdown", write_auth_required=True)


@bp.route("", methods=["GET"])
def list_docs():
    """Return all documents as a flat list (frontend builds tree from parent_id)."""
    if _directory():
        return _file_call(_file_list)
    docs = Document.query.order_by(Document.sort_order).all()
    return jsonify(data=[d.to_dict() for d in docs], count=len(docs))


@bp.route("/<int:doc_id>", methods=["GET"])
def get_doc(doc_id):
    if _directory():
        return _file_call(lambda store: _document_response(store.get(doc_id)))
    doc = db.get_or_404(Document, doc_id)
    return jsonify(data=doc.to_dict())


@bp.route("", methods=["POST"])
def create_doc():
    if _directory():
        return _file_call(lambda store: _document_response(store.create(request.get_json()), 201), write=True)
    data = request.get_json() or {}
    doc = Document(
        title=data.get("title", "Untitled"),
        content=data.get("content", ""),
        parent_id=data.get("parent_id"),
        sort_order=data.get("sort_order", 0),
    )
    db.session.add(doc)
    db.session.commit()
    return jsonify(data=doc.to_dict()), 201


@bp.route("/<int:doc_id>", methods=["PUT"])
def update_doc(doc_id):
    if _directory():
        return _file_call(lambda store: _document_response(store.update(doc_id, request.get_json())), write=True)
    doc = db.get_or_404(Document, doc_id)
    data = request.get_json()
    if not data:
        return jsonify(error="Request body required"), 400
    doc.update_from_dict(data)
    db.session.commit()
    return jsonify(data=doc.to_dict())


@bp.route("/<int:doc_id>", methods=["DELETE"])
def delete_doc(doc_id):
    if _directory():
        def delete_file_doc(store):
            store.delete(doc_id)
            return jsonify(message="Deleted"), 200
        return _file_call(delete_file_doc, write=True)
    doc = db.get_or_404(Document, doc_id)
    # Orphan children to root level
    for child in doc.children:
        child.parent_id = None
    db.session.delete(doc)
    db.session.commit()
    return jsonify(message="Deleted"), 200


@bp.route("/<int:doc_id>/move", methods=["PATCH"])
def move_doc(doc_id):
    if _directory():
        return _file_call(lambda store: _document_response(store.update(doc_id, request.get_json(), move=True)), write=True)
    doc = db.get_or_404(Document, doc_id)
    data = request.get_json() or {}
    if "parent_id" in data:
        doc.parent_id = data["parent_id"]
    if "sort_order" in data:
        doc.sort_order = data["sort_order"]
    db.session.commit()
    return jsonify(data=doc.to_dict())
