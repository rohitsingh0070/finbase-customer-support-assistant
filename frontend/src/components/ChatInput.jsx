import { useRef, useState } from "react";
import { uploadAdminDocument } from "../services/api.js";

const MAX_QUESTION_LENGTH = 1000;

/**
 * Clean pill-style message composer with working admin PDF upload button
 * and paper-plane Send button.
 */
function ChatInput({ onSend, isLoading, disabled, canUpload = false }) {
  const [value, setValue] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState(null); // { type: "success"|"error", text }
  const fileInputRef = useRef(null);

  const isBlocked = Boolean(isLoading || disabled);
  const trimmed = value.trim();

  const submit = async () => {
    if (!trimmed || isBlocked) return;
    const toSend = trimmed;
    setValue("");
    await onSend(toSend);
  };

  const handleKeyDown = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    submit();
  };

  const handleAttachClick = () => {
    if (!canUpload || uploading || isBlocked) return;
    setUploadStatus(null);
    fileInputRef.current?.click();
  };

  const handleFileChange = async (event) => {
    const file = event.target.files?.[0];
    // Reset input so selecting the same file again still triggers onChange.
    event.target.value = "";
    if (!file) return;

    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setUploadStatus({ type: "error", text: "Only PDF files (.pdf) are allowed." });
      return;
    }

    setUploading(true);
    setUploadStatus(null);
    try {
      const doc = await uploadAdminDocument(file, "uploaded_knowledge_base");
      if (doc.processing_status === "completed") {
        setUploadStatus({
          type: "success",
          text: `Uploaded & indexed "${doc.original_filename}" (${doc.page_count} pages, ${doc.chunk_count} chunks).`,
        });
      } else {
        setUploadStatus({
          type: "error",
          text: `Upload saved with status: ${doc.processing_status}.`,
        });
      }
    } catch (err) {
      setUploadStatus({
        type: "error",
        text: err?.message || "Failed to upload PDF.",
      });
    } finally {
      setUploading(false);
    }
  };

  return (
    <form className="composer" onSubmit={handleSubmit}>
      {(uploading || uploadStatus) && (
        <div
          className={`upload-toast ${
            uploading
              ? "upload-toast--pending"
              : uploadStatus.type === "success"
                ? "upload-toast--success"
                : "upload-toast--error"
          }`}
          role="status"
        >
          <span>
            {uploading ? "Uploading and indexing PDF..." : uploadStatus.text}
          </span>
          {!uploading && uploadStatus && (
            <button
              type="button"
              className="upload-toast__close"
              onClick={() => setUploadStatus(null)}
              aria-label="Dismiss upload message"
            >
              ✕
            </button>
          )}
        </div>
      )}

      <div className="composer__box">
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,application/pdf"
          className="sr-only"
          onChange={handleFileChange}
        />
        <button
          type="button"
          className="composer__attach"
          onClick={handleAttachClick}
          disabled={!canUpload || uploading || isBlocked}
          title={
            canUpload
              ? "Upload a PDF to the knowledge base"
              : "PDF upload is available to administrators"
          }
          aria-label="Upload PDF document"
        >
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" />
          </svg>
        </button>

        <label htmlFor="chat-question-input" className="sr-only">
          Type your question here
        </label>
        <textarea
          id="chat-question-input"
          className="composer__input"
          rows={1}
          maxLength={MAX_QUESTION_LENGTH}
          placeholder="Type your question here..."
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isBlocked}
        />

        <button
          type="submit"
          className="composer__send"
          disabled={!trimmed || isBlocked}
          aria-label="Send message"
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <line x1="22" y1="2" x2="11" y2="13" />
            <polygon points="22 2 15 22 11 13 2 9 22 2" />
          </svg>
          <span>Send</span>
        </button>
      </div>
      <div className="composer__hint">
        <span>Press Enter to send · Shift+Enter for a new line</span>
        <span>
          {value.length}/{MAX_QUESTION_LENGTH}
        </span>
      </div>
    </form>
  );
}

export default ChatInput;
