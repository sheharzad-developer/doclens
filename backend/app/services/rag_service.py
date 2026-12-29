from threading import Lock

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from app.services.document_store import DocumentStore


class DocumentNotFoundError(Exception):
    pass


class RAGService:
    """Search saved documents by meaning.

    The store is the permanent copy. The FAISS index and chunk lookup are
    rebuilt from it at startup and kept in step with it afterwards.
    """

    def __init__(self, store: DocumentStore):
        self.store = store
        self.model = SentenceTransformer(
            "sentence-transformers/all-MiniLM-L6-v2"
        )
        # Requests run in worker threads; keep the store, index and chunks
        # in step.
        self._lock = Lock()
        self.index = None
        self.chunks: dict[int, dict] = {}

        saved = store.load_chunks()

        if saved:
            embeddings = np.stack([chunk.pop("embedding") for chunk in saved])
            self._index_chunks(
                {chunk.pop("id"): chunk for chunk in saved},
                embeddings,
            )

    def _index_chunks(
        self,
        chunks: dict[int, dict],
        embeddings: np.ndarray,
    ) -> None:
        if self.index is None:
            self.index = faiss.IndexIDMap2(
                faiss.IndexFlatIP(embeddings.shape[1])
            )

        self.index.add_with_ids(
            embeddings,
            np.array(list(chunks), dtype=np.int64),
        )
        self.chunks.update(chunks)

    def _embed(self, texts: list[str]) -> np.ndarray:
        embeddings = self.model.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        return np.asarray(embeddings, dtype=np.float32)

    def list_documents(self) -> list[dict]:
        return self.store.list_documents()

    def add_document(
        self,
        filename: str,
        content: bytes,
        chunks: list[dict],
    ) -> tuple[dict, bool]:
        """Save and index a PDF.

        Return the document and whether it was new. A PDF with the same
        content as a saved one is not indexed again.
        """
        existing = self.store.find_by_content(content)

        if existing:
            return existing, False

        embeddings = self._embed([chunk["text"] for chunk in chunks])

        with self._lock:
            # The same file may have been saved while this one was embedding.
            existing = self.store.find_by_content(content)

            if existing:
                return existing, False

            document, chunk_ids = self.store.add(
                filename,
                content,
                chunks,
                embeddings,
            )
            self._index_chunks(
                {
                    chunk_id: {
                        "document_id": document["id"],
                        "filename": filename,
                        **chunk,
                    }
                    for chunk_id, chunk in zip(chunk_ids, chunks)
                },
                embeddings,
            )

        return document, True

    def delete_document(self, document_id: str) -> None:
        with self._lock:
            if not self.store.delete(document_id):
                raise DocumentNotFoundError(document_id)

            chunk_ids = self._chunk_ids(document_id)
            self.index.remove_ids(chunk_ids)

            for chunk_id in chunk_ids:
                del self.chunks[int(chunk_id)]

    def _chunk_ids(self, document_id: str) -> np.ndarray:
        return np.array(
            [
                chunk_id
                for chunk_id, chunk in self.chunks.items()
                if chunk["document_id"] == document_id
            ],
            dtype=np.int64,
        )

    def search(
        self,
        question: str,
        top_k: int = 3,
        document_id: str | None = None,
    ) -> list[dict]:
        """Return the best matching chunks, from one document or all."""
        if not question.strip():
            raise ValueError("Question cannot be empty")

        if top_k <= 0:
            raise ValueError("top_k must be positive")

        query_embedding = self._embed([question])

        with self._lock:
            # Rank every candidate so skipped duplicates can be replaced by
            # the next best passages instead of shrinking the results.
            candidates = len(self.chunks)
            params = None

            if document_id is not None:
                chunk_ids = self._chunk_ids(document_id)
                candidates = len(chunk_ids)

                if not candidates:
                    raise DocumentNotFoundError(document_id)

                params = faiss.SearchParameters(
                    sel=faiss.IDSelectorBatch(chunk_ids)
                )

            if not candidates:
                return []

            scores, ids = self.index.search(
                query_embedding,
                candidates,
                params=params,
            )
            matches = [
                {**self.chunks[int(chunk_id)], "score": float(score)}
                for score, chunk_id in zip(scores[0], ids[0])
                if chunk_id >= 0
            ]

        results = []
        seen_texts = set()

        for match in matches:
            normalized_text = " ".join(match["text"].lower().split())

            # Skip identical passages returned more than once.
            if normalized_text in seen_texts:
                continue

            seen_texts.add(normalized_text)
            results.append(match)

            if len(results) == top_k:
                break

        return results
