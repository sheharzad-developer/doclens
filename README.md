# DocLens

[![DocLens CI](https://github.com/sheharzad-developer/doclens/actions/workflows/ci.yml/badge.svg)](https://github.com/sheharzad-developer/doclens/actions/workflows/ci.yml)

Upload a PDF, ask a question in plain English, and DocLens shows you the passages that best match it, each with its page number.

It searches by meaning, not just matching words. In the example below, asking about getting "my money back" finds the passage about refunds.

![DocLens showing the passages found for a question about refunds](docs/screenshot.png)

DocLens is the retrieval half of a RAG (retrieval-augmented generation) system. It finds the relevant text but does not use a language model to write an answer. The embedding model runs locally, so your documents are not sent to an outside service and no API key is needed.

## Run it with Docker

You need [Docker](https://docs.docker.com/get-docker/) with Compose.

```bash
git clone https://github.com/sheharzad-developer/doclens.git
cd doclens
docker compose up --build
```

Then open http://localhost:5173.

The first build downloads PyTorch and the embedding model, so it can take several minutes. The backend image is about 3 GB.

## Run it without Docker

You need Python 3.11 and Node.js 22.13 or newer.

Start the backend:

```bash
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

The embedding model (about 90 MB) downloads the first time the backend starts.

In a second terminal, start the frontend:

```bash
cd frontend
npm ci
npm run dev
```

Then open http://localhost:5173. The backend only accepts browser requests from port 5173, so keep the frontend on that port.

To use a backend at a different address, set `VITE_API_URL` when you start or build the frontend. The default is `http://localhost:8000`.

## How it works

1. **Extract:** PyMuPDF reads the text from each page of the PDF.
2. **Split:** each page is cut into chunks of up to 800 characters. Neighbouring chunks overlap by 120 characters to keep some context across each cut.
3. **Embed:** the `all-MiniLM-L6-v2` model turns each chunk into a vector that represents its meaning.
4. **Search:** your question is embedded the same way, and FAISS finds the chunks with the highest cosine similarity. Duplicate passages are removed.

## API

| Method | Path | What it does |
|---|---|---|
| `GET` | `/health` | Reports whether the API is up |
| `POST` | `/documents/upload` | Indexes a PDF of up to 10 MB |
| `POST` | `/search` | Returns the best matching passages |

Index a PDF:

```bash
curl -F "file=@guide.pdf" http://localhost:8000/documents/upload
```

```json
{"filename": "guide.pdf", "pages_processed": 3, "chunks_indexed": 3}
```

Search it. `top_k` is the number of passages to return, from 1 to 10 (default 3):

```bash
curl http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"question": "How long do I have to get my money back?", "top_k": 1}'
```

```json
{
  "question": "How long do I have to get my money back?",
  "results": [
    {
      "text": "Refunds are issued within 14 days of purchase when the item is unused.",
      "score": 0.622,
      "filename": "guide.pdf",
      "page": 1
    }
  ]
}
```

Interactive API docs are at http://localhost:8000/docs while the backend is running.

## Tests

Backend tests, from the project root with the virtual environment active:

```bash
PYTHONPATH=backend pytest backend/tests -v
```

Frontend type check, build and lint:

```bash
cd frontend
npm run build
npm run lint
```

GitHub Actions runs the backend tests on every pull request and every push to `main`.

## Limitations

- The index is kept in memory, so restarting the backend clears every document.
- Searches cover all documents indexed since the backend started, not only the latest one.
- Scanned PDFs do not work, because there is no OCR to read text from images.
- PDFs that need a password to open are rejected.
- There are no user accounts. Anyone who can reach the API can search every indexed document.

## Tech stack

- **Frontend:** React, TypeScript, Vite
- **Backend:** Python, FastAPI, PyMuPDF
- **Search:** Sentence Transformers, FAISS
- **Tooling:** Docker, nginx, pytest, GitHub Actions

## Project structure

```
backend/
  app/main.py                       API routes
  app/services/document_service.py  PDF text extraction and chunking
  app/services/rag_service.py       Embeddings and FAISS search
  tests/                            Backend tests
frontend/
  src/App.tsx                       User interface
  src/api.ts                        Calls to the backend
docker-compose.yml                  Runs both services together
```
