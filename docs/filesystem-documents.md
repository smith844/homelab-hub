# Optional filesystem-backed documents

Enable only in an isolated test using `HLH_DOCUMENTS_DIR=/documents` and
a private directory mounted at that path. Without the option the existing SQLite
document API is unchanged. The application never migrates, drops or modifies the
legacy documents table just because the option is set.

## Format

The private directory contains UTF-8 Markdown files with stable numeric IDs
and human-readable slugs, plus `index.json` version 1. The index records
`next_id`, title, parent ID, sort order, creation/update timestamps and generated
filename. It contains no document content. Initial migration must export the
database's current document snapshot, preserve IDs, and validate every byte and
hierarchy before enabling this option. Missing or invalid indexes fail closed;
there is no fallback to stale SQLite notes.

Document reads and the existing editing interface continue to use the same
`/api/docs` endpoints. Filesystem writes require the existing admin token, with
the session token entry on the Documents page. Do not publish the app directly.
Keep the directory outside the web root, privately mounted, and writable only
by the authorised application/administrator. No arbitrary paths, symlinks,
recursive deletion or raw file-serving endpoint are exposed.

Content can be edited in a text editor independently. Refresh the document to
see the change. Do not concurrently edit a document while it has unsaved browser
edits; there is no external-edit conflict detection. Changes to file contents
outside the app do not update the index timestamp. New and renamed documents
should be managed through the application; loose files not in the index are not
automatically imported. Renaming a title intentionally keeps its stable filename.

The storage relies on a single Gunicorn worker, a private filesystem directory,
serialised application calls and atomic individual file/index replacements.
Multiple files and the index are not a single filesystem transaction; keep
recovery backups, and investigate any orphaned file rather than deleting it
automatically. Use a quiesced copy of the Markdown directory and index for
backup/restore. The inventory JSON export includes current Markdown contents;
inventory import in filesystem mode preserves the Markdown store and the legacy
SQLite document rows, with an explicit response message. Restore documentation
separately by restoring its complete directory from backup.

This is a candidate for isolated testing, not an approval to enable it in the
production deployment or discard the legacy contents. Existing scanner, network,
Traefik, inventory and deployment settings are untouched.
