import hashlib
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    content_hash TEXT NOT NULL UNIQUE,
    pages INTEGER NOT NULL,
    chunks INTEGER NOT NULL,
    uploaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    page INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB NOT NULL
);

CREATE INDEX IF NOT EXISTS chunks_document_id ON chunks (document_id);
"""

DOCUMENT_COLUMNS = "id, filename, pages, chunks, uploaded_at"


class DocumentStore:
    """Keep documents, their chunks and embeddings on disk.

    Text and embeddings go in a SQLite database. The original PDFs are kept
    next to it, named by document ID so user filenames never become paths.
    """

    def __init__(self, data_dir: Path):
        self.pdf_dir = data_dir / "pdfs"
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        self.database = data_dir / "doclens.db"

        with closing(self._connect()) as connection:
            connection.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def pdf_path(self, document_id: str) -> Path:
        return self.pdf_dir / f"{document_id}.pdf"

    def list_documents(self) -> list[dict]:
        """Return every document, newest first."""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"SELECT {DOCUMENT_COLUMNS} FROM documents "
                "ORDER BY uploaded_at DESC"
            ).fetchall()

        return [dict(row) for row in rows]

    def find_by_content(self, content: bytes) -> dict | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                f"SELECT {DOCUMENT_COLUMNS} FROM documents "
                "WHERE content_hash = ?",
                (_hash(content),),
            ).fetchone()

        return dict(row) if row else None

    def add(
        self,
        filename: str,
        content: bytes,
        chunks: list[dict],
        embeddings: np.ndarray,
    ) -> tuple[dict, list[int]]:
        """Save a document and return it with the IDs of its chunks."""
        document = {
            "id": uuid.uuid4().hex,
            "filename": filename,
            "pages": len({chunk["page"] for chunk in chunks}),
            "chunks": len(chunks),
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }
        pdf_path = self.pdf_path(document["id"])
        pdf_path.write_bytes(content)

        try:
            with closing(self._connect()) as connection, connection:
                connection.execute(
                    "INSERT INTO documents "
                    "(id, filename, content_hash, pages, chunks, uploaded_at) "
                    "VALUES (:id, :filename, :content_hash, :pages, :chunks, "
                    ":uploaded_at)",
                    {**document, "content_hash": _hash(content)},
                )
                chunk_ids = [
                    connection.execute(
                        "INSERT INTO chunks "
                        "(document_id, page, text, embedding) "
                        "VALUES (?, ?, ?, ?)",
                        (
                            document["id"],
                            chunk["page"],
                            chunk["text"],
                            embedding.tobytes(),
                        ),
                    ).lastrowid
                    for chunk, embedding in zip(chunks, embeddings)
                ]
        except Exception:
            pdf_path.unlink(missing_ok=True)
            raise

        return document, chunk_ids

    def delete(self, document_id: str) -> bool:
        """Delete a document. Return False if it does not exist."""
        with closing(self._connect()) as connection, connection:
            deleted = connection.execute(
                "DELETE FROM documents WHERE id = ?",
                (document_id,),
            ).rowcount

        if deleted:
            self.pdf_path(document_id).unlink(missing_ok=True)

        return bool(deleted)

    def load_chunks(self) -> list[dict]:
        """Return every saved chunk with its filename and embedding."""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT chunks.id, document_id, filename, page, text, "
                "embedding FROM chunks "
                "JOIN documents ON documents.id = document_id "
                "ORDER BY chunks.id"
            ).fetchall()

        return [
            {
                **dict(row),
                "embedding": np.frombuffer(row["embedding"], dtype=np.float32),
            }
            for row in rows
        ]


def _hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
