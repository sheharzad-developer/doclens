from concurrent.futures import ThreadPoolExecutor

import fitz
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import rag_service

KEYWORDS = ["refund", "shipping", "office"]


class FakeModel:
    """Embed text by the keywords in it, so matches are predictable."""

    def __init__(self, *args):
        pass

    def encode(self, texts, **kwargs):
        vectors = np.array(
            [
                [0.1] + [float(word in text.lower()) for word in KEYWORDS]
                for text in texts
            ],
            dtype=np.float32,
        )
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


@pytest.fixture(autouse=True)
def fake_model(monkeypatch):
    monkeypatch.setattr(rag_service, "SentenceTransformer", FakeModel)


@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client


def make_pdf(*pages):
    pdf = fitz.open()

    for text in pages:
        pdf.new_page().insert_text((72, 72), text)

    content = pdf.tobytes()
    pdf.close()
    return content


def upload(client, filename, content):
    response = client.post(
        "/documents/upload",
        files={"file": (filename, content, "application/pdf")},
    )
    assert response.status_code == 200
    return response.json()


def search(client, question, **options):
    response = client.post("/search", json={"question": question, **options})
    assert response.status_code == 200
    return response.json()["results"]


def test_upload_returns_and_lists_document(client):
    document = upload(client, "guide.pdf", make_pdf("Refund rules", "Office"))

    assert document["filename"] == "guide.pdf"
    assert document["pages"] == 2
    assert document["chunks"] == 2
    assert document.pop("already_indexed") is False
    assert client.get("/documents").json() == {"documents": [document]}


def test_documents_are_listed_newest_first(client):
    upload(client, "first.pdf", make_pdf("Refund"))
    upload(client, "second.pdf", make_pdf("Shipping"))

    documents = client.get("/documents").json()["documents"]

    assert [document["filename"] for document in documents] == [
        "second.pdf",
        "first.pdf",
    ]


def test_documents_survive_restart(data_dir):
    content = make_pdf("Refund rules", "Shipping times")

    with TestClient(app) as client:
        document = upload(client, "guide.pdf", content)
        before = search(client, "refund")

    with TestClient(app) as client:
        documents = client.get("/documents").json()["documents"]
        after = search(client, "refund")

    assert [saved["id"] for saved in documents] == [document["id"]]
    assert after == before
    assert after[0]["text"] == "Refund rules"
    assert after[0]["page"] == 1

    saved_pdf = data_dir / "pdfs" / f"{document['id']}.pdf"
    assert saved_pdf.read_bytes() == content


def test_uploading_same_content_does_not_index_it_again(client):
    content = make_pdf("Refund rules")
    first = upload(client, "guide.pdf", content)
    second = upload(client, "renamed.pdf", content)

    assert second["already_indexed"] is True
    assert second["id"] == first["id"]
    assert len(client.get("/documents").json()["documents"]) == 1


def test_same_file_uploaded_at_once_is_saved_once(client, data_dir):
    content = make_pdf("Refund rules")

    with ThreadPoolExecutor(max_workers=8) as pool:
        documents = list(pool.map(
            lambda _: upload(client, "guide.pdf", content),
            range(8),
        ))

    assert len({document["id"] for document in documents}) == 1
    assert [doc["already_indexed"] for doc in documents].count(False) == 1
    assert len(list((data_dir / "pdfs").iterdir())) == 1


def test_search_can_be_limited_to_one_document(client):
    guide = upload(client, "guide.pdf", make_pdf("Refund rules"))
    handbook = upload(client, "handbook.pdf", make_pdf("Office hours"))

    everything = search(client, "refund")
    only_handbook = search(client, "refund", document_id=handbook["id"])

    assert [match["document_id"] for match in everything] == [
        guide["id"],
        handbook["id"],
    ]
    assert [match["filename"] for match in only_handbook] == ["handbook.pdf"]


def test_search_rejects_unknown_document(client):
    response = client.post(
        "/search",
        json={"question": "refund", "document_id": "missing"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found"}


def test_deleted_document_is_gone_for_good(data_dir):
    with TestClient(app) as client:
        guide = upload(client, "guide.pdf", make_pdf("Refund rules"))
        upload(client, "handbook.pdf", make_pdf("Office hours"))

        response = client.delete(f"/documents/{guide['id']}")

        assert response.status_code == 204
        assert [match["filename"] for match in search(client, "refund")] == [
            "handbook.pdf",
        ]

    assert not (data_dir / "pdfs" / f"{guide['id']}.pdf").exists()

    with TestClient(app) as client:
        documents = client.get("/documents").json()["documents"]
        matches = search(client, "refund")

    assert [document["filename"] for document in documents] == ["handbook.pdf"]
    assert [match["filename"] for match in matches] == ["handbook.pdf"]


def test_document_can_be_uploaded_again_after_deletion(client):
    content = make_pdf("Refund rules")
    first = upload(client, "guide.pdf", content)
    client.delete(f"/documents/{first['id']}")

    assert search(client, "refund") == []

    second = upload(client, "guide.pdf", content)

    assert second["already_indexed"] is False
    assert [match["document_id"] for match in search(client, "refund")] == [
        second["id"],
    ]


def test_delete_rejects_unknown_document(client):
    response = client.delete("/documents/missing")

    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found"}


def test_filename_cannot_choose_where_the_pdf_is_saved(client, data_dir):
    document = upload(client, "../../escape.pdf", make_pdf("Refund rules"))

    assert [path.name for path in (data_dir / "pdfs").iterdir()] == [
        f"{document['id']}.pdf",
    ]
    assert not list(data_dir.parent.rglob("escape.pdf"))


def test_failed_save_leaves_nothing_behind(client, data_dir, monkeypatch):
    def fail(*args):
        raise RuntimeError("index failed")

    monkeypatch.setattr(app.state.rag.store, "_connect", fail)
    store = app.state.rag.store

    with pytest.raises(RuntimeError):
        store.add(
            "guide.pdf",
            make_pdf("Refund rules"),
            [{"page": 1, "text": "Refund rules"}],
            np.ones((1, 4), dtype=np.float32),
        )

    assert list((data_dir / "pdfs").iterdir()) == []


def test_browser_is_allowed_to_delete(client):
    response = client.options(
        "/documents/some-id",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "DELETE",
        },
    )

    assert response.status_code == 200
    assert "DELETE" in response.headers["access-control-allow-methods"]
