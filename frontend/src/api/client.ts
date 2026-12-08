import axios from "axios";
import type {
  BatchUploadResponse,
  ExceptionListResponse,
  InvoiceDetail,
  InvoiceListResponse,
  InvoiceReviewPayload,
} from "../types/invoice";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "",
  timeout: 120000,
});

export async function uploadInvoices(
  files: File[],
  hintHandwritten = false
): Promise<BatchUploadResponse> {
  const formData = new FormData();
  files.forEach((file) => formData.append("files", file));
  const res = await api.post<BatchUploadResponse>("/api/invoices/upload", formData, {
    params: { hint_handwritten: hintHandwritten },
    headers: { "Content-Type": "multipart/form-data" },
  });
  return res.data;
}

export async function fetchInvoices(params?: {
  page?: number;
  page_size?: number;
  status?: string;
  search?: string;
}): Promise<InvoiceListResponse> {
  const res = await api.get<InvoiceListResponse>("/api/invoices", { params });
  return res.data;
}

export async function fetchInvoiceDetail(invoiceId: string): Promise<InvoiceDetail> {
  const res = await api.get<InvoiceDetail>(`/api/invoices/${invoiceId}`);
  return res.data;
}

export async function fetchExceptions(resolutionStatus?: string): Promise<ExceptionListResponse> {
  const res = await api.get<ExceptionListResponse>("/api/invoices/exceptions", {
    params: resolutionStatus ? { resolution_status: resolutionStatus } : undefined,
  });
  return res.data;
}

export async function retryInvoice(
  invoiceId: string,
  hintHandwritten = false
): Promise<InvoiceDetail> {
  const res = await api.post<InvoiceDetail>(`/api/invoices/${invoiceId}/retry`, null, {
    params: { hint_handwritten: hintHandwritten },
  });
  return res.data;
}

export async function submitInvoiceReview(
  invoiceId: string,
  payload: InvoiceReviewPayload
): Promise<InvoiceDetail> {
  const res = await api.put<InvoiceDetail>(`/api/invoices/${invoiceId}/review`, payload);
  return res.data;
}

export function getDocumentUrl(invoiceId: string): string {
  const base = import.meta.env.VITE_API_BASE_URL || "";
  return `${base}/api/invoices/${invoiceId}/document`;
}
