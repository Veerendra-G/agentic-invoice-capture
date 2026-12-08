import { useState } from "react";
import { getDocumentUrl, submitInvoiceReview } from "../api/client";
import type { InvoiceDetail, InvoiceHeader, InvoiceLine, InvoiceTotals, TaxLine } from "../types/invoice";

interface Props {
  invoice: InvoiceDetail;
  onClose: () => void;
  onSaved: (updated: InvoiceDetail) => void;
}

const numOrNull = (val: string): number | null => {
  if (val.trim() === "") return null;
  const n = Number(val);
  return Number.isNaN(n) ? null : n;
};

export function ManualReviewModal({ invoice, onClose, onSaved }: Props) {
  const [header, setHeader] = useState<InvoiceHeader>({ ...invoice.invoice_header });
  const [lines, setLines] = useState<InvoiceLine[]>(
    invoice.invoice_lines.length > 0
      ? invoice.invoice_lines.map((l) => ({ ...l }))
      : [{ description: "", item_code: null, quantity: 1, unit_price: 0, taxable_amount: 0, line_total: 0 }]
  );
  const [taxes] = useState<TaxLine[]>(invoice.tax_lines.map((t) => ({ ...t })));
  const [totals, setTotals] = useState<InvoiceTotals>({ ...invoice.totals });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (approve: boolean) => {
    setSaving(true);
    setError(null);
    try {
      const updated = await submitInvoiceReview(invoice.id, {
        invoice_header: header,
        invoice_lines: lines,
        tax_lines: taxes,
        totals,
        approve,
      });
      onSaved(updated);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save review.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal">
        <div className="card-header">
          <h2 className="card-title">Manual Review & Correction — {invoice.document.file_name}</h2>
          <div style={{ display: "flex", gap: 8 }}>
            <a
              className="btn"
              href={getDocumentUrl(invoice.id)}
              target="_blank"
              rel="noreferrer"
            >
              Open Original Document
            </a>
            <button className="btn" onClick={onClose}>
              Close
            </button>
          </div>
        </div>

        {invoice.validation_details?.summary_reason && (
          <div
            style={{
              background: "#fef3c7",
              color: "#92400e",
              padding: "10px 12px",
              borderRadius: 8,
              fontSize: 13,
              marginBottom: 16,
            }}
          >
            <strong>Validation Issues:</strong> {invoice.validation_details.summary_reason}
          </div>
        )}

        <h3 style={{ fontSize: 14, marginBottom: 8 }}>Invoice Header</h3>
        <div className="form-grid">
          <label className="form-field">
            Invoice Number *
            <input
              className="input"
              value={header.invoice_number ?? ""}
              onChange={(e) => setHeader({ ...header, invoice_number: e.target.value || null })}
            />
          </label>
          <label className="form-field">
            Invoice Date (YYYY-MM-DD) *
            <input
              className="input"
              value={header.invoice_date ?? ""}
              onChange={(e) => setHeader({ ...header, invoice_date: e.target.value || null })}
            />
          </label>
          <label className="form-field">
            Vendor Name *
            <input
              className="input"
              value={header.vendor_name ?? ""}
              onChange={(e) => setHeader({ ...header, vendor_name: e.target.value || null })}
            />
          </label>
          <label className="form-field">
            Vendor Address
            <input
              className="input"
              value={header.vendor_address ?? ""}
              onChange={(e) => setHeader({ ...header, vendor_address: e.target.value || null })}
            />
          </label>
          <label className="form-field">
            Customer PO
            <input
              className="input"
              value={header.customer_po ?? ""}
              onChange={(e) => setHeader({ ...header, customer_po: e.target.value || null })}
            />
          </label>
        </div>

        <div className="card-header" style={{ marginTop: 12 }}>
          <h3 style={{ fontSize: 14, margin: 0 }}>Invoice Lines</h3>
          <button
            className="btn"
            onClick={() =>
              setLines([
                ...lines,
                { description: "", item_code: null, quantity: 1, unit_price: 0, taxable_amount: 0, line_total: 0 },
              ])
            }
          >
            + Add Line
          </button>
        </div>
        <div className="table-wrap" style={{ marginBottom: 16 }}>
          <table>
            <thead>
              <tr>
                <th>Description</th>
                <th>Qty</th>
                <th>Unit Price</th>
                <th>Line Total</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((line, i) => (
                <tr key={i}>
                  <td>
                    <input
                      className="input"
                      value={line.description ?? ""}
                      onChange={(e) => {
                        const copy = [...lines];
                        copy[i] = { ...copy[i], description: e.target.value || null };
                        setLines(copy);
                      }}
                    />
                  </td>
                  <td>
                    <input
                      className="input"
                      type="number"
                      style={{ width: 80 }}
                      value={line.quantity ?? ""}
                      onChange={(e) => {
                        const copy = [...lines];
                        copy[i] = { ...copy[i], quantity: numOrNull(e.target.value) };
                        setLines(copy);
                      }}
                    />
                  </td>
                  <td>
                    <input
                      className="input"
                      type="number"
                      style={{ width: 100 }}
                      value={line.unit_price ?? ""}
                      onChange={(e) => {
                        const copy = [...lines];
                        copy[i] = { ...copy[i], unit_price: numOrNull(e.target.value) };
                        setLines(copy);
                      }}
                    />
                  </td>
                  <td>
                    <input
                      className="input"
                      type="number"
                      style={{ width: 100 }}
                      value={line.line_total ?? ""}
                      onChange={(e) => {
                        const copy = [...lines];
                        const val = numOrNull(e.target.value);
                        copy[i] = { ...copy[i], line_total: val, taxable_amount: val };
                        setLines(copy);
                      }}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <h3 style={{ fontSize: 14, marginBottom: 8 }}>Invoice Totals</h3>
        <div className="form-grid">
          <label className="form-field">
            Subtotal
            <input
              className="input"
              type="number"
              value={totals.subtotal ?? ""}
              onChange={(e) => setTotals({ ...totals, subtotal: numOrNull(e.target.value) })}
            />
          </label>
          <label className="form-field">
            Total Tax
            <input
              className="input"
              type="number"
              value={totals.total_tax ?? ""}
              onChange={(e) => setTotals({ ...totals, total_tax: numOrNull(e.target.value) })}
            />
          </label>
          <label className="form-field">
            Grand Total *
            <input
              className="input"
              type="number"
              value={totals.grand_total ?? ""}
              onChange={(e) => setTotals({ ...totals, grand_total: numOrNull(e.target.value) })}
            />
          </label>
          <label className="form-field">
            Currency
            <input
              className="input"
              value={totals.currency ?? ""}
              onChange={(e) => setTotals({ ...totals, currency: e.target.value || null })}
            />
          </label>
        </div>

        {taxes.length > 0 && (
          <p style={{ fontSize: 12, color: "#64748b" }}>
            Tax lines preserved: {taxes.map((t) => `${t.tax_type ?? "Tax"} (${t.tax_amount ?? 0})`).join(", ")}
          </p>
        )}

        {error && <p style={{ color: "#dc2626", fontSize: 13 }}>{error}</p>}

        <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, marginTop: 16 }}>
          <button className="btn" disabled={saving} onClick={() => handleSubmit(false)}>
            Save Draft
          </button>
          <button className="btn btn-success" disabled={saving} onClick={() => handleSubmit(true)}>
            {saving ? "Validating..." : "Save & Approve"}
          </button>
        </div>
      </div>
    </div>
  );
}
