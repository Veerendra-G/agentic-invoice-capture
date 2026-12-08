import { useEffect, useState } from "react";
import { RefreshCw, Edit3, Eye } from "lucide-react";
import { fetchExceptions, fetchInvoiceDetail, retryInvoice } from "../api/client";
import type { ExceptionRecord, InvoiceDetail } from "../types/invoice";
import { StatusBadge } from "../components/StatusBadge";
import { ManualReviewModal } from "../components/ManualReviewModal";

interface Props {
  onOpenInvoice: (invoiceId: string) => void;
  onChanged: () => void;
}

export function ExceptionsPage({ onOpenInvoice, onChanged }: Props) {
  const [items, setItems] = useState<ExceptionRecord[]>([]);
  const [filter, setFilter] = useState<string>("OPEN");
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [reviewInvoice, setReviewInvoice] = useState<InvoiceDetail | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const resp = await fetchExceptions(filter || undefined);
      setItems(resp.items);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [filter]);

  const handleRetry = async (invoiceId: string | null) => {
    if (!invoiceId) return;
    setBusyId(invoiceId);
    try {
      await retryInvoice(invoiceId);
      await load();
      onChanged();
    } finally {
      setBusyId(null);
    }
  };

  const handleOpenReview = async (invoiceId: string | null) => {
    if (!invoiceId) return;
    setBusyId(invoiceId);
    try {
      const detail = await fetchInvoiceDetail(invoiceId);
      setReviewInvoice(detail);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="card">
      <div className="card-header">
        <h2 className="card-title">Exception Management Queue</h2>
        <select
          className="select"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        >
          <option value="OPEN">Open Exceptions</option>
          <option value="">All Exceptions</option>
          <option value="RESOLVED">Resolved</option>
          <option value="APPROVED">Approved</option>
        </select>
      </div>

      {loading ? (
        <p style={{ fontSize: 13, color: "#64748b" }}>Loading exceptions...</p>
      ) : items.length === 0 ? (
        <p style={{ fontSize: 13, color: "#64748b" }}>No exception records found.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>File Name</th>
                <th>Exception Type</th>
                <th>Processing Stage</th>
                <th>Missing Fields</th>
                <th>Exception Reason</th>
                <th>Retries</th>
                <th>Review Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.map((exc) => (
                <tr key={exc.id}>
                  <td>{exc.file_name}</td>
                  <td>
                    <code>{exc.exception_type}</code>
                  </td>
                  <td>{exc.processing_stage}</td>
                  <td>
                    {exc.missing_fields.length > 0 ? exc.missing_fields.join(", ") : "—"}
                  </td>
                  <td style={{ maxWidth: 280 }}>{exc.exception_reason}</td>
                  <td>{exc.retry_count}</td>
                  <td>
                    <StatusBadge status={exc.resolution_status} />
                  </td>
                  <td>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {exc.invoice_id && (
                        <>
                          <button
                            className="btn"
                            onClick={() => onOpenInvoice(exc.invoice_id!)}
                          >
                            <Eye size={13} /> Inspect
                          </button>
                          <button
                            className="btn"
                            disabled={busyId === exc.invoice_id}
                            onClick={() => handleRetry(exc.invoice_id)}
                          >
                            <RefreshCw size={13} /> Retry
                          </button>
                          <button
                            className="btn btn-primary"
                            disabled={busyId === exc.invoice_id}
                            onClick={() => handleOpenReview(exc.invoice_id)}
                          >
                            <Edit3 size={13} /> Fix
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {reviewInvoice && (
        <ManualReviewModal
          invoice={reviewInvoice}
          onClose={() => setReviewInvoice(null)}
          onSaved={() => {
            setReviewInvoice(null);
            load();
            onChanged();
          }}
        />
      )}
    </div>
  );
}
