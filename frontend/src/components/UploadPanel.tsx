import { useRef, useState } from "react";
import { UploadCloud } from "lucide-react";
import { uploadInvoices } from "../api/client";
import type { UploadResponseItem } from "../types/invoice";
import { StatusBadge } from "./StatusBadge";

interface Props {
  onUploaded: () => void;
}

export function UploadPanel({ onUploaded }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [hintHandwritten, setHintHandwritten] = useState(false);
  const [results, setResults] = useState<UploadResponseItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  const handleFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setUploading(true);
    setError(null);
    try {
      const resp = await uploadInvoices(Array.from(fileList), hintHandwritten);
      setResults(resp.results);
      onUploaded();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="card">
      <div className="card-header">
        <h2 className="card-title">Upload Invoices (PDF, Scanned PDF, JPG, PNG, DOCX, Handwritten)</h2>
        <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13 }}>
          <input
            type="checkbox"
            checked={hintHandwritten}
            onChange={(e) => setHintHandwritten(e.target.checked)}
          />
          Contains handwritten notes (use Vision AI)
        </label>
      </div>

      <div
        className={`dropzone ${dragging ? "dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
      >
        <UploadCloud size={32} color="#2563eb" />
        <p style={{ margin: "8px 0 12px", color: "#475569", fontSize: 14 }}>
          Drag and drop one or multiple invoices here, or browse files. Each file is processed independently.
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,.jpg,.jpeg,.png,.docx"
          style={{ display: "none" }}
          onChange={(e) => handleFiles(e.target.files)}
        />
        <button
          className="btn btn-primary"
          disabled={uploading}
          onClick={() => inputRef.current?.click()}
        >
          {uploading ? "Processing Invoices..." : "Select Invoice Files"}
        </button>
      </div>

      {error && (
        <p style={{ color: "#dc2626", marginTop: 12, fontSize: 13 }}>
          Upload error: {error}
        </p>
      )}

      {results.length > 0 && (
        <div style={{ marginTop: 16 }}>
          <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>Latest Upload Results</div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>File Name</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {results.map((r) => (
                  <tr key={r.invoice_id}>
                    <td>{r.file_name}</td>
                    <td>{r.file_type}</td>
                    <td>
                      <StatusBadge status={r.processing_status} />
                    </td>
                    <td style={{ color: "#64748b" }}>
                      {r.exception_reason || "Extracted & validated successfully"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
