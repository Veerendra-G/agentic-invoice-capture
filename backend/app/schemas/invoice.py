from datetime import date
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


class DocumentFormat(str, Enum):
    TEXT_PDF = "text_pdf"
    SCANNED_PDF = "scanned_pdf"
    IMAGE_JPG = "image_jpg"
    IMAGE_PNG = "image_png"
    DOCX = "docx"
    HANDWRITTEN = "handwritten"
    UNKNOWN = "unknown"


class ProcessingStatus(str, Enum):
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    EXTRACTED = "EXTRACTED"
    VALIDATED = "VALIDATED"
    COMPLETED = "COMPLETED"
    EXCEPTION = "EXCEPTION"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class InvoiceHeader(BaseModel):
    invoice_date: Optional[str] = Field(
        default=None,
        description="ISO-8601 date string (YYYY-MM-DD) extracted from the invoice.",
    )
    invoice_number: Optional[str] = Field(
        default=None,
        description="Unique invoice identifier from the vendor.",
    )
    vendor_name: Optional[str] = Field(
        default=None,
        description="Name of the issuing vendor or supplier.",
    )
    vendor_address: Optional[str] = Field(
        default=None,
        description="Full postal address of the vendor if present.",
    )
    customer_po: Optional[str] = Field(
        default=None,
        description="Customer Purchase Order number if present.",
    )

    @field_validator("invoice_date")
    @classmethod
    def normalize_empty_date(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        return v if v else None


class InvoiceLine(BaseModel):
    description: Optional[str] = Field(default=None, description="Item or service description.")
    item_code: Optional[str] = Field(default=None, description="SKU or item code if available.")
    quantity: Optional[float] = Field(default=None, description="Quantity billed.")
    unit_price: Optional[float] = Field(default=None, description="Unit price before tax.")
    taxable_amount: Optional[float] = Field(default=None, description="Taxable amount for the line.")
    line_total: Optional[float] = Field(default=None, description="Total amount for the line.")


class TaxLine(BaseModel):
    tax_type: Optional[str] = Field(default=None, description="Tax type such as CGST, SGST, IGST, VAT.")
    tax_rate: Optional[float] = Field(default=None, description="Tax percentage rate.")
    taxable_amount: Optional[float] = Field(default=None, description="Taxable base amount.")
    tax_amount: Optional[float] = Field(default=None, description="Calculated tax amount.")


class InvoiceTotals(BaseModel):
    subtotal: Optional[float] = Field(default=None, description="Sum of line items before tax.")
    discount: Optional[float] = Field(default=None, description="Total discount if present.")
    total_tax: Optional[float] = Field(default=None, description="Total tax amount.")
    other_charges: Optional[float] = Field(default=None, description="Shipping or other charges if present.")
    grand_total: Optional[float] = Field(default=None, description="Final payable invoice total.")
    currency: Optional[str] = Field(default=None, description="3-letter ISO currency code (e.g. INR, USD).")


class ExtractionMetadata(BaseModel):
    field_confidence: Dict[str, float] = Field(default_factory=dict)
    source_pages: List[int] = Field(default_factory=list)
    evidence: Dict[str, str] = Field(default_factory=dict)
    extraction_method: Optional[str] = None
    model_used: Optional[str] = None
    warnings: List[str] = Field(default_factory=list)


class InvoiceExtractionResult(BaseModel):
    """Standardized structured invoice output across all vendors and document formats."""

    invoice_header: InvoiceHeader = Field(default_factory=InvoiceHeader)
    invoice_lines: List[InvoiceLine] = Field(default_factory=list)
    tax_lines: List[TaxLine] = Field(default_factory=list)
    totals: InvoiceTotals = Field(default_factory=InvoiceTotals)
    metadata: ExtractionMetadata = Field(default_factory=ExtractionMetadata)


class ValidationIssue(BaseModel):
    code: str
    field: Optional[str] = None
    message: str
    severity: str = "error"  # error | warning


class ValidationResult(BaseModel):
    is_valid: bool
    missing_fields: List[str] = Field(default_factory=list)
    issues: List[ValidationIssue] = Field(default_factory=list)
    exception_type: Optional[str] = None
    summary_reason: Optional[str] = None


class ParsedDocument(BaseModel):
    document_format: DocumentFormat
    raw_text: str = ""
    tables_markdown: List[str] = Field(default_factory=list)
    page_count: int = 1
    ocr_confidence: Optional[float] = None
    image_paths: List[str] = Field(default_factory=list)
    parser_used: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)
