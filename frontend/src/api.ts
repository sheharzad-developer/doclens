
const API_URL =
  import.meta.env.VITE_API_URL || "http://localhost:8000";

export interface SavedDocument {
  id: string;
  filename: string;
  pages: number;
  chunks: number;
  uploaded_at: string;
}

export interface UploadResponse extends SavedDocument {
  already_indexed: boolean;
}

export interface SearchResult {
  text: string;
  score: number;
  document_id: string;
  filename: string;
  page: number;
}

async function getErrorMessage(
  response: Response,
  fallback: string,
): Promise<string> {
  const { detail } = await response.json().catch(() => ({}));

  // FastAPI sends validation errors as a list of objects, not a string.
  if (Array.isArray(detail)) {
    return detail.map((item) => item.msg).join(". ") || fallback;
  }

  return detail || fallback;
}

export async function listDocuments(): Promise<SavedDocument[]> {
  const response = await fetch(`${API_URL}/documents`);

  if (!response.ok) {
    throw new Error(
      await getErrorMessage(response, "Could not load documents"),
    );
  }

  const data = await response.json();
  return data.documents;
}

export async function deleteDocument(id: string): Promise<void> {
  const response = await fetch(`${API_URL}/documents/${id}`, {
    method: "DELETE",
  });

  // A document that is already gone needs no error.
  if (!response.ok && response.status !== 404) {
    throw new Error(
      await getErrorMessage(response, "Could not delete the document"),
    );
  }
}

export async function uploadPdf(file: File): Promise<UploadResponse> {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(`${API_URL}/documents/upload`, {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "PDF upload failed"));
  }

  return response.json();
}

export async function searchDocuments(
  question: string,
  documentId?: string,
): Promise<SearchResult[]> {
  const response = await fetch(`${API_URL}/search`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      question,
      top_k: 3,
      document_id: documentId,
    }),
  });

  if (!response.ok) {
    throw new Error(
      await getErrorMessage(response, "Document search failed"),
    );
  }

  const data = await response.json();
  return data.results;
}
