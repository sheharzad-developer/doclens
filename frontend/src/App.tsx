
import { useEffect, useState } from "react";
import "./App.css";
import {
  deleteDocument,
  listDocuments,
  searchDocuments,
  uploadPdf,
} from "./api";
import type { SavedDocument, SearchResult } from "./api";

function App() {
  const [file, setFile] = useState<File | null>(null);
  const [documents, setDocuments] = useState<SavedDocument[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [question, setQuestion] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    listDocuments()
      .then(setDocuments)
      .catch(() =>
        setMessage("Could not load your documents. Is the backend running?")
      );
  }, []);

  function handleFileChange(selectedFile?: File) {
    setFile(selectedFile ?? null);
    setResults([]);
    setMessage("");
  }

  async function handleUpload() {
    if (!file) {
      setMessage("Please choose a PDF document first.");
      return;
    }

    setLoading(true);
    setMessage("");
    setResults([]);

    try {
      const { already_indexed, ...saved } = await uploadPdf(file);

      setDocuments((current) => [
        saved,
        ...current.filter((document) => document.id !== saved.id),
      ]);
      setSelectedId(saved.id);
      setMessage(
        already_indexed
          ? `This PDF is already saved as ${saved.filename}.`
          : `Successfully indexed ${saved.filename}: ${saved.chunks} chunks.`
      );
    } catch (error) {
      setMessage(
        error instanceof Error ? error.message : "PDF upload failed."
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleDelete(document: SavedDocument) {
    if (!window.confirm(`Delete ${document.filename}? This can't be undone.`)) {
      return;
    }

    setLoading(true);
    setMessage("");

    try {
      await deleteDocument(document.id);

      setDocuments((current) =>
        current.filter((other) => other.id !== document.id)
      );
      setResults((current) =>
        current.filter((result) => result.document_id !== document.id)
      );
      setSelectedId((current) => (current === document.id ? "" : current));
      setMessage(`Deleted ${document.filename}.`);
    } catch (error) {
      setMessage(
        error instanceof Error
          ? error.message
          : "Could not delete the document."
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleSearch(
    event: React.FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    if (!question.trim()) {
      setMessage("Please enter a question.");
      return;
    }

    setLoading(true);
    setMessage("");
    setResults([]);

    try {
      const data = await searchDocuments(question, selectedId || undefined);
      setResults(data);

      if (data.length === 0) {
        setMessage("No indexed passages found. Upload a PDF first.");
      } else {
        setMessage(`Found ${data.length} relevant passages.`);
      }
    } catch (error) {
      setMessage(
        error instanceof Error ? error.message : "Document search failed."
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">D</div>
          <div>
            <strong>DocLens</strong>
            <span>Document intelligence</span>
          </div>
        </div>

        <p className="nav-label">WORKSPACE</p>
        <button className="nav-item active" type="button">
          <span>▤</span> Document Assistant
        </button>
        <button className="nav-item" type="button">
          <span>◷</span> Recent activity
        </button>

        <div className="sidebar-bottom">
          <div className="status-dot" />
          <div>
            <strong>Local environment</strong>
            <span>Development mode</span>
          </div>
        </div>
      </aside>

      <section className="main-content">
        <header className="topbar">
          <span>Workspace / Document Assistant</span>
          <span className="environment-badge">LOCAL DEV</span>
        </header>

        <div className="content-container">
          <section className="hero">
            <span className="eyebrow">YOUR AI RESEARCH WORKSPACE</span>
            <h1>Search your documents</h1>
            <p>
              Upload a PDF, explore its contents, and find the information
              that matters — without searching every page manually.
            </p>
          </section>

          <div className="dashboard-grid">
            <section className="panel upload-panel">
              <div className="panel-heading">
                <div>
                  <span className="step-label">STEP 01</span>
                  <h2>Upload a document</h2>
                </div>
                <span className="heading-icon">↑</span>
              </div>

              <label className="drop-zone">
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  onChange={(event) =>
                    handleFileChange(event.target.files?.[0])
                  }
                />
                <span className="file-icon">PDF</span>
                <strong>
                  {file ? file.name : "Choose a PDF to get started"}
                </strong>
                <span>
                  {file
                    ? `${(file.size / 1024 / 1024).toFixed(2)} MB`
                    : "Select a file from your computer"}
                </span>
                <span className="browse-button">Browse files</span>
              </label>

              <p className="helper-text">PDF format · Maximum 10 MB</p>

              <button
                className="primary-button"
                type="button"
                disabled={loading}
                onClick={handleUpload}
              >
                Index document <span>→</span>
              </button>

              {documents.length > 0 && (
                <>
                  <h3 className="documents-heading">Your documents</h3>
                  <ul className="document-list">
                    {documents.map((document) => (
                      <li className="document-card" key={document.id}>
                        <span className="file-icon small">PDF</span>
                        <div>
                          <strong>{document.filename}</strong>
                          <span>
                            {document.pages} pages · {document.chunks} chunks ·{" "}
                            {new Date(
                              document.uploaded_at
                            ).toLocaleDateString()}
                          </span>
                        </div>
                        <button
                          className="delete-button"
                          type="button"
                          disabled={loading}
                          aria-label={`Delete ${document.filename}`}
                          onClick={() => handleDelete(document)}
                        >
                          Delete
                        </button>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>

            <section className="panel search-panel">
              <div className="panel-heading">
                <div>
                  <span className="step-label">STEP 02</span>
                  <h2>Ask a question</h2>
                </div>
                <span className="heading-icon">⌕</span>
              </div>

              <form onSubmit={handleSearch}>
                <label htmlFor="document">Search in</label>
                <select
                  id="document"
                  value={selectedId}
                  onChange={(event) => setSelectedId(event.target.value)}
                >
                  <option value="">All documents</option>
                  {documents.map((document) => (
                    <option key={document.id} value={document.id}>
                      {document.filename}
                    </option>
                  ))}
                </select>
                <label htmlFor="question">What would you like to know?</label>
                <textarea
                  id="question"
                  rows={5}
                  maxLength={1000}
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  placeholder="e.g. What are the main findings in this document?"
                />
                <div className="search-hint">
                  <span>✳</span>
                  Ask a question about your saved documents.
                </div>
                <button
                  className="primary-button"
                  type="submit"
                  disabled={loading}
                >
                  Find relevant passages <span>→</span>
                </button>
              </form>
            </section>
          </div>

          {message && (
            <div className="notice" role="status">
              {message}
            </div>
          )}

          <section className="results-section">
            <div className="results-heading">
              <div>
                <span className="step-label">STEP 03</span>
                <h2>Research results</h2>
              </div>
              <span className="result-count">
                {results.length} passages
              </span>
            </div>

            {results.length === 0 ? (
              <div className="empty-state">
                <div className="empty-icon">⌕</div>
                <h3>Your answers will appear here</h3>
                <p>
                  Upload a document and ask a question to discover relevant
                  passages with page references.
                </p>
              </div>
            ) : (
              <div className="results-list">
                {results.map((result, index) => (
                  <article
                    className="result-card"
                    key={`${result.filename}-${result.page}-${index}`}
                  >
                    <div className="result-card-heading">
                      <strong>{result.filename}</strong>
                      <span>Page {result.page}</span>
                    </div>

                    <p>{result.text}</p>

                    <small>
                      Similarity score: {result.score.toFixed(3)}
                    </small>
                  </article>
                ))}
              </div>
            )}
          </section>

          <footer>
            <span>DocLens · AI + DevOps Portfolio Project</span>
            <span>Built with React, FastAPI and Docker</span>
          </footer>
        </div>
      </section>
    </main>
  );
}

export default App;
