import { useCallback, useEffect, useState } from "react";
import {
  deleteAdminDocument,
  fetchAdminDocuments,
  uploadAdminDocument,
} from "../services/api.js";
import ErrorMessage from "./ErrorMessage.jsx";

const CATEGORY_OPTIONS = [
  { value: "fixed_deposits_wealth", label: "Fixed Deposits & Wealth" },
  { value: "payments_upi_refunds", label: "Payments, UPI & Refunds" },
  { value: "credit_cards", label: "Credit Cards" },
  { value: "savings_banking_operations", label: "Savings & Banking Ops" },
  { value: "personal_loans", label: "Personal Loans" },
  { value: "kyc_compliance_security", label: "KYC, Compliance & Security" },
  { value: "uploaded_knowledge_base", label: "General Knowledge Base" },
];

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatMetric(value) {
  if (value === null || value === undefined) return "Manual review";
  return typeof value === "number" ? value.toFixed(4) : String(value);
}

function AdminDocumentsPage() {
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedFile, setSelectedFile] = useState(null);
  const [category, setCategory] = useState("uploaded_knowledge_base");
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const loadDocs = useCallback(async () => {
    setLoading(true);
    try {
      const docsRes = await fetchAdminDocuments();
      setDocuments(docsRes.documents || []);
    } catch (err) {
      setError(err?.message || "Failed to load uploaded documents.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDocs();
  }, [loadDocs]);

  const handleFilePick = (file) => {
    setError(null);
    setNotice(null);
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Only PDF files (.pdf) are allowed.");
      return;
    }
    setSelectedFile(file);
  };

  const handleUpload = async () => {
    if (!selectedFile || uploading) return;
    setError(null);
    setNotice(null);
    setUploading(true);
    try {
      const doc = await uploadAdminDocument(selectedFile, category);
      setSelectedFile(null);
      setNotice(
        doc.processing_status === "completed"
          ? `Uploaded & indexed "${doc.original_filename}" (${doc.page_count} pages, ${doc.chunk_count} chunks).`
          : `Uploaded "${doc.original_filename}", status: ${doc.processing_status}.`
      );
      await loadDocs();
    } catch (err) {
      setError(err?.message || "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleDelete = async (docId, name) => {
    setError(null);
    setNotice(null);
    try {
      await deleteAdminDocument(docId);
      setNotice(`Deleted "${name}" from ChromaDB, storage, and database.`);
      await loadDocs();
    } catch (err) {
      setError(err?.message || "Failed to delete document.");
    }
  };

  return (
    <div className="admin-page">
      <div className="admin-page__header">
        <h1 className="admin-page__title">Document Management</h1>
        <p className="admin-page__subtitle">
          Upload knowledge-base PDFs to extract, chunk, embed, and store them in
          ChromaDB automatically.
        </p>
      </div>

      <ErrorMessage message={error} onDismiss={() => setError(null)} />
      {notice && <div className="success-banner">{notice}</div>}

      <section
        className={`upload-zone ${dragging ? "upload-zone--dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFilePick(e.dataTransfer.files?.[0]);
        }}
      >
        <p className="upload-zone__text">
          Drag and drop a PDF here, or choose a file from your computer.
        </p>
        <div className="upload-zone__controls">
          <input
            type="file"
            accept=".pdf,application/pdf"
            onChange={(e) => handleFilePick(e.target.files?.[0])}
            disabled={uploading}
          />
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            disabled={uploading}
          >
            {CATEGORY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="new-chat-btn upload-zone__btn"
            onClick={handleUpload}
            disabled={!selectedFile || uploading}
          >
            {uploading ? "Processing PDF..." : "Upload & Index"}
          </button>
        </div>
        {selectedFile && (
          <p className="upload-zone__file">
            Selected: <strong>{selectedFile.name}</strong> (
            {formatBytes(selectedFile.size)})
          </p>
        )}
      </section>

      <section className="admin-table-section">
        <h2 className="sidebar__heading">Uploaded Documents ({documents.length})</h2>
        {loading ? (
          <p>Loading documents...</p>
        ) : documents.length === 0 ? (
          <p className="admin-empty">No uploaded documents yet.</p>
        ) : (
          <div className="md-table-wrap">
            <table className="md-table">
              <thead>
                <tr>
                  <th>Filename</th>
                  <th>Category</th>
                  <th>Size</th>
                  <th>Pages / Chunks</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {documents.map((doc) => (
                  <tr key={doc.id}>
                    <td>{doc.original_filename}</td>
                    <td>{doc.category}</td>
                    <td>{formatBytes(doc.file_size)}</td>
                    <td>
                      {doc.page_count} / {doc.chunk_count}
                    </td>
                    <td>
                      <span
                        className={`doc-status doc-status--${doc.processing_status}`}
                      >
                        {doc.processing_status}
                      </span>
                      {doc.processing_error && (
                        <div className="doc-error">{doc.processing_error}</div>
                      )}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="doc-delete-btn"
                        onClick={() =>
                          handleDelete(doc.id, doc.original_filename)
                        }
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export default AdminDocumentsPage;
