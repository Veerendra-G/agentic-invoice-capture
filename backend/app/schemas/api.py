from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.invoice import (
    InvoiceHeader,
    InvoiceLine,
    InvoiceTotals,
    TaxLine,
)


class UploadResponseItem(BaseModel):
    invoice_id: str
    document_id: str
    file_name: str
    file_type: str
    processing_status: str
    exception_type: Optional[str] = None
    exception_reason: Optional[str] = None


class BatchUploadResponse(BaseModel):
    total_files: int
    results: List[UploadResponseItem]


class InvoiceSummary(BaseModel):
    id: str
    document_id: str
    file_name: str
    file_type: str
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    vendor_name: Optional[str] = None
    customer_po: Optional[str] = None
    grand_total: Optional[float] = None
    currency: Optional[str] = None
    processing_status: str
    extraction_status: str
    validation_status: str
    created_at: datetime
    updated_at: datetime


class InvoiceDashboardStats(BaseModel):
    total: int
    completed: int
    processing: int
    exceptions: int
    needs_review: int


class InvoiceListResponse(BaseModel):
    items: List[InvoiceSummary]
    total: int
    page: int
    page_size: int
    stats: InvoiceDashboardStats


class DocumentInfo(BaseModel):
    id: str
    file_name: str
    file_type: str
    mime_type: Optional[str] = None
    file_size_bytes: int
    page_count: int
    created_at: datetime


class ExceptionRecordResponse(BaseModel):
    id: str
    document_id: str
    invoice_id: Optional[str] = None
    file_name: str
    processing_stage: str
    exception_type: str
    exception_reason: str
    missing_fields: List[str] = Field(default_factory=list)
    retry_count: int
    resolution_status: str
    processing_status: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ExceptionListResponse(BaseModel):
    items: List[ExceptionRecordResponse]
    total: int


class InvoiceDetailResponse(BaseModel):
    id: str
    document: DocumentInfo
    invoice_header: InvoiceHeader
    invoice_lines: List[InvoiceLine]
    tax_lines: List[TaxLine]
    totals: InvoiceTotals
    processing_status: str
    extraction_status: str
    validation_status: str
    extraction_metadata: Dict[str, Any] = Field(default_factory=dict)
    validation_details: Dict[str, Any] = Field(default_factory=dict)
    audit_trail: List[str] = Field(default_factory=list)
    exceptions: List[ExceptionRecordResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class InvoiceReviewRequest(BaseModel):
    invoice_header: InvoiceHeader
    invoice_lines: List[InvoiceLine] = Field(default_factory=list)
    tax_lines: List[TaxLine] = Field(default_factory=list)
    totals: InvoiceTotals
    approve: bool = True
