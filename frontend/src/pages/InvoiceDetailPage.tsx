import { useEffect, useState } from "react";
import { ArrowLeft, RefreshCw, Edit3 } from "lucide-react";
import { fetchInvoiceDetail, getDocumentUrl, retryInvoice } from "../api/client";
import type { InvoiceDetail } from "../types/invoice";
import { StatusBadge } from "../components/StatusBadge";
import { ManualReviewModal } from "../components/ManualReviewModal";

interface Props {
  invoiceId: string;
  onBack: () => void;
  onUpdated: () => void;
}

export function InvoiceDetailPage({ invoiceId, onBack, onUpdated }: Props) {
  const [detail, setDetail] = useState<InvoiceDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [retrying, setRetrying] = useState(false);
  const [showReview, setShowReview] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setDetail(await fetchInvoiceDetail(invoiceId));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load invoice.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [invoiceId]);

  const handleRetry = async () => {
    setRetrying(true);
    try {
      const updated = await retryInvoice(invoiceId);
      setDetail(updated);
      onUpdated();
    } finally {
      setRetrying(false);
    }
  };

  if (loading) return <div className="card">Loading invoice details...</div>;
  if (error || !detail) return <div className="card">{error || "Invoice not found."}</div>;

  const isImage = ["jpg", "jpeg", "png"].includes(detail.document.file_type.toLowerCase());
  const isPdf = detail.document.file_type.toLowerCase() === "pdf";
  const docUrl = getDocumentUrl(detail.id);

  return (
    <div>
      <div className="card-header">
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <button className="btn" onClick={onBack}>
            <ArrowLeft size={16} /> Back
          </button>
          <h2 style={{ margin: 0, fontSize: 20 }}>
            {detail.invoice_header.invoice_number || detail.document.file_name}
          </h2>
          <StatusBadge status={detail.processing_status} />
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn" disabled={retrying} onClick={handleRetry}>
            <RefreshCw size={14} /> {retrying ? "Retrying..." : "Retry Extraction"}
          </button>
          <button className="btn btn-primary" onClick={() => setShowReview(true)}>
            <Edit3 size={14} /> Manual Review / Edit
          </button>
        </div>
      </div>

      {/* 1. Invoice Header */}
      <div className="card">
        <h3 className="card-title" style={{ marginBottom: 12 }}>1. Invoice Header</h3>
        <div className="kv-grid">
          <div className="kv-item">
            <div className="kv-label">Invoice Number</div>
            <div className="kv-val">{detail.invoice_header.invoice_number ?? "—"}</div>
          </div>
          <div className="kv-item">
            <div className="kv-label">Invoice Date</div>
            <div className="kv-val">{detail.invoice_header.invoice_date ?? "—"}</div>
          </div>
          <div className="kv-item">
            <div className="kv-label">Vendor Name</div>
            <div className="kv-val">{detail.invoice_header.vendor_name ?? "—"}</div>
          </div>
          <div className="kv-item">
            <div className="kv-label">Vendor Address</div>
            <div className="kv-val">{detail.invoice_header.vendor_address ?? "—"}</div>
          </div>
          <div className="kv-item">
            <div className="kv-label">Customer PO</div>
            <div className="kv-val">{detail.invoice_header.customer_po ?? "—"}</div>
          </div>
        </div>
      </div>

      {/* 2. Invoice Lines */}
      <div className="card">
        <h3 className="card-title" style={{ marginBottom: 12 }}>2. Invoice Lines</h3>
        {detail.invoice_lines.length === 0 ? (
          <p style={{ color: "#64748b", fontSize: 13 }}>No line items extracted.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Description</th>
                  <th>Item Code</th>
                  <th>Qty</th>
                  <th>Unit Price</th>
                  <th>Taxable Amount</th>
                  <th>Line Total</th>
                </tr>
              </thead>
              <tbody>
                {detail.invoice_lines.map((line, idx) => (
                  <tr key={idx}>
                    <td>{line.description ?? "—"}</td>
                    <td>{line.item_code ?? "—"}</td>
                    <td>{line.quantity ?? "—"}</td>
                    <td>{line.unit_price ?? "—"}</td>
                    <td>{line.taxable_amount ?? "—"}</td>
                    <td>{line.line_total ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="grid-2">
        {/* 3. Tax Lines */}
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: 12 }}>3. Tax Lines</h3>
          {detail.tax_lines.length === 0 ? (
            <p style={{ color: "#64748b", fontSize: 13 }}>No tax lines extracted.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Tax Type</th>
                    <th>Rate %</th>
                    <th>Taxable</th>
                    <th>Tax Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.tax_lines.map((tax, idx) => (
                    <tr key={idx}>
                      <td>{tax.tax_type ?? "—"}</td>
                      <td>{tax.tax_rate ?? "—"}</td>
                      <td>{tax.taxable_amount ?? "—"}</td>
                      <td>{tax.tax_amount ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* 4. Invoice Totals */}
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: 12 }}>4. Invoice Totals</h3>
          <div className="kv-grid">
            <div className="kv-item">
              <div className="kv-label">Subtotal</div>
              <div className="kv-val">{detail.totals.subtotal ?? "—"}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Discount</div>
              <div className="kv-val">{detail.totals.discount ?? "—"}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Total Tax</div>
              <div className="kv-val">{detail.totals.total_tax ?? "—"}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Other Charges</div>
              <div className="kv-val">{detail.totals.other_charges ?? "—"}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Grand Total</div>
              <div className="kv-val">
                {detail.totals.grand_total !== null
                  ? `${detail.totals.grand_total} ${detail.totals.currency || ""}`
                  : "—"}
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="grid-2">
        {/* 5. Original Document Preview */}
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">5. Original Document Preview</h3>
            <a className="btn" href={docUrl} target="_blank" rel="noreferrer">
              Download / Open
            </a>
          </div>
          {isImage && (
            <img
              src={docUrl}
              alt={detail.document.file_name}
              style={{ maxWidth: "100%", maxHeight: 480, borderRadius: 8 }}
            />
          )}
          {isPdf && <iframe className="preview-frame" src={docUrl} title="PDF Preview" />}
          {!isImage && !isPdf && (
            <p style={{ fontSize: 13, color: "#64748b" }}>
              Inline browser preview is not supported for .{detail.document.file_type} files. Use Download / Open above.
            </p>
          )}
        </div>

        {/* 6. Extraction & Validation Details */}
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: 12 }}>6. Extraction & Validation Details</h3>
          <div className="kv-grid" style={{ marginBottom: 14 }}>
            <div className="kv-item">
              <div className="kv-label">Extraction Status</div>
              <div className="kv-val">
                <StatusBadge status={detail.extraction_status} />
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Validation Status</div>
              <div className="kv-val">
                <StatusBadge status={detail.validation_status} />
              </div>
            </div>
          </div>

          {detail.validation_details?.issues && detail.validation_details.issues.length > 0 && (
            <div style={{ marginBottom: 12 }}>
              <strong style={{ fontSize: 13 }}>Validation Issues:</strong>
              <ul style={{ margin: "6px 0", paddingLeft: 18, fontSize: 13, color: "#b91c1c" }}>
                {detail.validation_details.issues.map((iss, i) => (
                  <li key={i}>
                    <code>{iss.code}</code>: {iss.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {detail.audit_trail.length > 0 && (
            <div>
              <strong style={{ fontSize: 13 }}>Agentic Audit Trail:</strong>
              <ul style={{ margin: "6px 0", paddingLeft: 18, fontSize: 12, color: "#475569" }}>
                {detail.audit_trail.map((step, i) => (
                  <li key={i}>{step}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>

      {showReview && (
        <ManualReviewModal
          invoice={detail}
          onClose={() => setShowReview(false)}
          onSaved={(updated) => {
            setDetail(updated);
            setShowReview(false);
            onUpdated();
          }}
        />
      )}
    </div>
  );
}
