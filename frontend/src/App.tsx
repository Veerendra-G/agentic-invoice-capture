import { useEffect, useState } from "react";
import { AlertTriangle, FileText, LayoutDashboard } from "lucide-react";
import { fetchInvoices } from "./api/client";
import type { InvoiceDashboardStats, InvoiceSummary } from "./types/invoice";
import { StatusBadge } from "./components/StatusBadge";
import { UploadPanel } from "./components/UploadPanel";
import { InvoiceDetailPage } from "./pages/InvoiceDetailPage";
import { ExceptionsPage } from "./pages/ExceptionsPage";

type Tab = "dashboard" | "invoices" | "exceptions";

export function App() {
  const [tab, setTab] = useState<Tab>("dashboard");
  const [selectedInvoiceId, setSelectedInvoiceId] = useState<string | null>(null);
  const [invoices, setInvoices] = useState<InvoiceSummary[]>([]);
  const [stats, setStats] = useState<InvoiceDashboardStats>({
    total: 0,
    completed: 0,
    processing: 0,
    exceptions: 0,
    needs_review: 0,
  });
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");

  const loadInvoices = async () => {
    try {
      const resp = await fetchInvoices({
        page,
        page_size: 15,
        status: statusFilter || undefined,
        search: search || undefined,
      });
      setInvoices(resp.items);
      setTotal(resp.total);
      setStats(resp.stats);
    } catch {
      // Backend may be offline during initial load
    }
  };

  useEffect(() => {
    loadInvoices();
  }, [page, statusFilter, search]);

  const openDetail = (id: string) => {
    setSelectedInvoiceId(id);
  };

  const renderInvoiceTable = () => (
    <div className="card">
      <div className="card-header">
        <h2 className="card-title">Invoice Management</h2>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input
            className="input"
            placeholder="Search invoice #, vendor, file..."
            value={search}
            onChange={(e) => {
              setPage(1);
              setSearch(e.target.value);
            }}
          />
          <select
            className="select"
            value={statusFilter}
            onChange={(e) => {
              setPage(1);
              setStatusFilter(e.target.value);
            }}
          >
            <option value="">All Statuses</option>
            <option value="COMPLETED">COMPLETED</option>
            <option value="NEEDS_REVIEW">NEEDS_REVIEW</option>
            <option value="EXCEPTION">EXCEPTION</option>
            <option value="PROCESSING">PROCESSING</option>
          </select>
        </div>
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Invoice Number</th>
              <th>Invoice Date</th>
              <th>Vendor Name</th>
              <th>Customer PO</th>
              <th>Grand Total</th>
              <th>File Type</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {invoices.length === 0 ? (
              <tr>
                <td colSpan={8} style={{ textAlign: "center", color: "#64748b", padding: 24 }}>
                  No invoices uploaded yet. Upload PDF, JPG, PNG, or DOCX invoices above.
                </td>
              </tr>
            ) : (
              invoices.map((inv) => (
                <tr key={inv.id}>
                  <td>{inv.invoice_number ?? "—"}</td>
                  <td>{inv.invoice_date ?? "—"}</td>
                  <td>{inv.vendor_name ?? "—"}</td>
                  <td>{inv.customer_po ?? "—"}</td>
                  <td>
                    {inv.grand_total !== null
                      ? `${inv.grand_total} ${inv.currency || ""}`
                      : "—"}
                  </td>
                  <td>{inv.file_type.toUpperCase()}</td>
                  <td>
                    <StatusBadge status={inv.processing_status} />
                  </td>
                  <td>
                    <button className="btn" onClick={() => openDetail(inv.id)}>
                      View Details
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {total > 15 && (
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 12 }}>
          <button className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            Previous
          </button>
          <span style={{ fontSize: 13, alignSelf: "center" }}>
            Page {page} of {Math.ceil(total / 15)}
          </span>
          <button
            className="btn"
            disabled={page >= Math.ceil(total / 15)}
            onClick={() => setPage(page + 1)}
          >
            Next
          </button>
        </div>
      )}
    </div>
  );

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <FileText size={22} color="#2563eb" />
          <span>Agentic Invoice Capture</span>
        </div>
        <nav className="nav-tabs">
          <button
            className={`nav-tab ${tab === "dashboard" && !selectedInvoiceId ? "active" : ""}`}
            onClick={() => {
              setSelectedInvoiceId(null);
              setTab("dashboard");
            }}
          >
            <LayoutDashboard size={16} /> Dashboard
          </button>
          <button
            className={`nav-tab ${tab === "invoices" && !selectedInvoiceId ? "active" : ""}`}
            onClick={() => {
              setSelectedInvoiceId(null);
              setTab("invoices");
            }}
          >
            <FileText size={16} /> Invoices ({stats.total})
          </button>
          <button
            className={`nav-tab ${tab === "exceptions" && !selectedInvoiceId ? "active" : ""}`}
            onClick={() => {
              setSelectedInvoiceId(null);
              setTab("exceptions");
            }}
          >
            <AlertTriangle size={16} /> Exceptions ({stats.exceptions + stats.needs_review})
          </button>
        </nav>
      </header>

      <main className="main-content">
        {selectedInvoiceId ? (
          <InvoiceDetailPage
            invoiceId={selectedInvoiceId}
            onBack={() => setSelectedInvoiceId(null)}
            onUpdated={loadInvoices}
          />
        ) : (
          <>
            {tab === "dashboard" && (
              <>
                <div className="stats-grid">
                  <div className="stat-card">
                    <span className="stat-label">Total Uploaded Invoices</span>
                    <span className="stat-value">{stats.total}</span>
                  </div>
                  <div className="stat-card">
                    <span className="stat-label">Successfully Processed</span>
                    <span className="stat-value" style={{ color: "#16a34a" }}>
                      {stats.completed}
                    </span>
                  </div>
                  <div className="stat-card">
                    <span className="stat-label">Under Processing</span>
                    <span className="stat-value" style={{ color: "#0284c7" }}>
                      {stats.processing}
                    </span>
                  </div>
                  <div className="stat-card">
                    <span className="stat-label">Requiring Manual Review</span>
                    <span className="stat-value" style={{ color: "#d97706" }}>
                      {stats.needs_review}
                    </span>
                  </div>
                  <div className="stat-card">
                    <span className="stat-label">Exceptions</span>
                    <span className="stat-value" style={{ color: "#dc2626" }}>
                      {stats.exceptions}
                    </span>
                  </div>
                </div>
                <UploadPanel onUploaded={loadInvoices} />
                {renderInvoiceTable()}
              </>
            )}

            {tab === "invoices" && renderInvoiceTable()}

            {tab === "exceptions" && (
              <ExceptionsPage
                onOpenInvoice={openDetail}
                onChanged={loadInvoices}
              />
            )}
          </>
        )}
      </main>
    </div>
  );
}

export default App;
