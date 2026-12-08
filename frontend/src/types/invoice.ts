export type ProcessingStatus =
  | "UPLOADED"
  | "PROCESSING"
  | "EXTRACTED"
  | "VALIDATED"
  | "COMPLETED"
  | "EXCEPTION"
  | "NEEDS_REVIEW";

export interface InvoiceHeader {
  invoice_date: string | null;
  invoice_number: string | null;
  vendor_name: string | null;
  vendor_address: string | null;
  customer_po: string | null;
}

export interface InvoiceLine {
  description: string | null;
  item_code: string | null;
  quantity: number | null;
  unit_price: number | null;
  taxable_amount: number | null;
  line_total: number | null;
}

export interface TaxLine {
  tax_type: string | null;
  tax_rate: number | null;
  taxable_amount: number | null;
  tax_amount: number | null;
}

export interface InvoiceTotals {
  subtotal: number | null;
  discount: number | null;
  total_tax: number | null;
  other_charges: number | null;
  grand_total: number | null;
  currency: string | null;
}

export interface InvoiceDashboardStats {
  total: number;
  completed: number;
  processing: number;
  exceptions: number;
  needs_review: number;
}

export interface InvoiceSummary {
  id: string;
  document_id: string;
  file_name: string;
  file_type: string;
  invoice_number: string | null;
  invoice_date: string | null;
  vendor_name: string | null;
  customer_po: string | null;
  grand_total: number | null;
  currency: string | null;
  processing_status: ProcessingStatus | string;
  extraction_status: string;
  validation_status: string;
  created_at: string;
  updated_at: string;
}

export interface InvoiceListResponse {
  items: InvoiceSummary[];
  total: number;
  page: number;
  page_size: number;
  stats: InvoiceDashboardStats;
}

export interface DocumentInfo {
  id: string;
  file_name: string;
  file_type: string;
  mime_type: string | null;
  file_size_bytes: number;
  page_count: number;
  created_at: string;
}

export interface ExceptionRecord {
  id: string;
  document_id: string;
  invoice_id: string | null;
  file_name: string;
  processing_stage: string;
  exception_type: string;
  exception_reason: string;
  missing_fields: string[];
  retry_count: number;
  resolution_status: string;
  processing_status?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ExceptionListResponse {
  items: ExceptionRecord[];
  total: number;
}

export interface InvoiceDetail {
  id: string;
  document: DocumentInfo;
  invoice_header: InvoiceHeader;
  invoice_lines: InvoiceLine[];
  tax_lines: TaxLine[];
  totals: InvoiceTotals;
  processing_status: string;
  extraction_status: string;
  validation_status: string;
  extraction_metadata: Record<string, unknown>;
  validation_details: {
    is_valid?: boolean;
    missing_fields?: string[];
    issues?: Array<{ code: string; field?: string; message: string; severity: string }>;
    exception_type?: string | null;
    summary_reason?: string | null;
  };
  audit_trail: string[];
  exceptions: ExceptionRecord[];
  created_at: string;
  updated_at: string;
}

export interface UploadResponseItem {
  invoice_id: string;
  document_id: string;
  file_name: string;
  file_type: string;
  processing_status: string;
  exception_type: string | null;
  exception_reason: string | null;
}

export interface BatchUploadResponse {
  total_files: number;
  results: UploadResponseItem[];
}

export interface InvoiceReviewPayload {
  invoice_header: InvoiceHeader;
  invoice_lines: InvoiceLine[];
  tax_lines: TaxLine[];
  totals: InvoiceTotals;
  approve: boolean;
}
