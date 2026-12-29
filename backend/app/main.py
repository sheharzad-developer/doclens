import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.services.document_service import chunk_text, extract_pdf_pages
from app.services.document_store import DocumentStore
from app.services.rag_service import DocumentNotFoundError, RAGService

from fastapi.middleware.cors import CORSMiddleware

MAX_PDF_BYTES = 10 * 1024 * 1024
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data"


@asynccontextmanager
async def lifespan(app: FastAPI):
    data_dir = Path(os.environ.get("DATA_DIR") or DEFAULT_DATA_DIR)
    app.state.rag = RAGService(DocumentStore(data_dir))
    yield


app = FastAPI(
    title="DocLens",
    description="Upload PDF documents and retrieve relevant passages",
    version="0.3.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=3, ge=1, le=10)
    document_id: str | None = None


@app.get("/")
def root():
    return {
        "message": "DocLens API",
        "status": "running",
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.get("/documents")
def list_documents():
    return {"documents": app.state.rag.list_documents()}


@app.post("/documents/upload")
def upload_document(file: UploadFile = File(...)):
    # A plain function runs in a worker thread, so parsing and embedding a
    # large PDF does not block every other request.
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=415,
            detail="Please upload a PDF file",
        )

    content = file.file.read(MAX_PDF_BYTES + 1)

    if len(content) > MAX_PDF_BYTES:
        raise HTTPException(
            status_code=413,
            detail="PDF must be 10 MB or smaller",
        )

    if not content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="Invalid PDF file",
        )

    try:
        pages = extract_pdf_pages(content)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="Could not read PDF document",
        ) from exc

    chunks = [
        {"page": page["page"], "text": text}
        for page in pages
        for text in chunk_text(page["text"])
    ]

    if not chunks:
        raise HTTPException(
            status_code=422,
            detail="No extractable text found in PDF",
        )

    try:
        document, is_new = app.state.rag.add_document(
            file.filename or "document.pdf",
            content,
            chunks,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Could not save and index the document",
        ) from exc

    return {**document, "already_indexed": not is_new}


@app.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str):
    try:
        app.state.rag.delete_document(document_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="Document not found",
        ) from exc


@app.post("/search")
def search_documents(request: SearchRequest):
    try:
        results = app.state.rag.search(
            request.question,
            request.top_k,
            request.document_id,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="Document not found",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "question": request.question,
        "results": results,
    }
