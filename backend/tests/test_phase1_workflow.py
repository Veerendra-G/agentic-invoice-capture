from pathlib import Path
from typing import Optional

import pytest

from app.config import Settings
from app.schemas.invoice import (
    DocumentFormat,
    ExtractionMetadata,
    InvoiceExtractionResult,
    InvoiceHeader,
    InvoiceLine,
    InvoiceTotals,
    ParsedDocument,
    ProcessingStatus,
    TaxLine,
)
from app.services.document_processor import DocumentProcessingError, DocumentProcessor
from app.services.llm_extractor import ExtractionError, LLMInvoiceExtractor
from app.services.validator import InvoiceValidator
from app.storage.base import LocalStorageBackend
from app.workflow.agent_graph import InvoiceAgentWorkflow
from tests.sample_generator import generate_all_sample_invoices


@pytest.fixture(scope="module")
def sample_files(tmp_path_factory) -> dict[str, Path]:
    out = tmp_path_factory.mktemp("sample_invoices")
    return generate_all_sample_invoices(out)


def test_storage_backend_roundtrip(tmp_path: Path):
    storage = LocalStorageBackend(tmp_path)
    key = storage.save("test invoice.pdf", b"%PDF-1.4 test")
    assert storage.exists(key)
    assert storage.read(key) == b"%PDF-1.4 test"
    storage.delete(key)
    assert not storage.exists(key)


def test_document_processor_all_formats(sample_files: dict[str, Path]):
    processor = DocumentProcessor()

    # 1. Text PDF
    parsed_pdf = processor.process(sample_files["text_pdf"])
    assert parsed_pdf.document_format == DocumentFormat.TEXT_PDF
    assert "INV-1001" in parsed_pdf.raw_text
    assert "ABC Technologies" in parsed_pdf.raw_text

    # 2. Scanned PDF (OCR or Vision-ready fallback)
    parsed_scan = processor.process(sample_files["scanned_pdf"])
    assert parsed_scan.document_format == DocumentFormat.SCANNED_PDF
    assert len(parsed_scan.image_paths) == 1
    assert (
        "NSL-402" in parsed_scan.raw_text
        or "NORTHSTAR" in parsed_scan.raw_text.upper()
        or parsed_scan.metadata.get("requires_vision") is True
    )

    # 3. JPG
    parsed_jpg = processor.process(sample_files["jpg"])
    assert parsed_jpg.document_format == DocumentFormat.IMAGE_JPG
    assert len(parsed_jpg.image_paths) == 1
    assert (
        "GOS-991" in parsed_jpg.raw_text
        or "GLOBAL" in parsed_jpg.raw_text.upper()
        or parsed_jpg.metadata.get("requires_vision") is True
    )

    # 4. PNG
    parsed_png = processor.process(sample_files["png"])
    assert parsed_png.document_format == DocumentFormat.IMAGE_PNG
    assert len(parsed_png.image_paths) == 1
    assert (
        "PDS-220" in parsed_png.raw_text
        or "PIXEL" in parsed_png.raw_text.upper()
        or parsed_png.metadata.get("requires_vision") is True
    )

    # 5. DOCX
    parsed_docx = processor.process(sample_files["docx"])
    assert parsed_docx.document_format == DocumentFormat.DOCX
    assert "AC-2026-088" in parsed_docx.raw_text
    assert len(parsed_docx.tables_markdown) == 1
    assert "Cloud Hosting Plan" in parsed_docx.tables_markdown[0]

    # 6. Handwritten note (with hint)
    parsed_hw = processor.process(sample_files["handwritten"], hint_handwritten=True)
    assert parsed_hw.document_format == DocumentFormat.HANDWRITTEN
    assert parsed_hw.metadata.get("requires_vision") is True
    assert len(parsed_hw.image_paths) == 1

    # 12. Corrupted PDF
    with pytest.raises(DocumentProcessingError) as exc_info:
        processor.process(sample_files["corrupted"])
    assert exc_info.value.exception_type == "CORRUPTED_DOCUMENT"


def test_validator_rules():
    validator = InvoiceValidator(Settings(require_customer_po=False, math_tolerance=1.0))

    valid = InvoiceExtractionResult(
        invoice_header=InvoiceHeader(
            invoice_date="2026-12-07",
            invoice_number="INV-1001",
            vendor_name="ABC Technologies",
            vendor_address="Hyderabad",
            customer_po=None,  # optional when require_customer_po=False
        ),
        invoice_lines=[
            InvoiceLine(
                description="Laptop",
                item_code=None,
                quantity=2,
                unit_price=50000,
                taxable_amount=100000,
                line_total=100000,
            )
        ],
        tax_lines=[
            TaxLine(tax_type="CGST", tax_rate=9, taxable_amount=100000, tax_amount=9000),
            TaxLine(tax_type="SGST", tax_rate=9, taxable_amount=100000, tax_amount=9000),
        ],
        totals=InvoiceTotals(
            subtotal=100000,
            discount=None,
            total_tax=18000,
            other_charges=None,
            grand_total=118000,
            currency="INR",
        ),
    )
    assert validator.validate(valid).is_valid is True

    # Missing invoice number & vendor
    missing = valid.model_copy(deep=True)
    missing.invoice_header.invoice_number = None
    missing.invoice_header.vendor_name = None
    res_missing = validator.validate(missing)
    assert res_missing.is_valid is False
    assert res_missing.exception_type == "INCOMPLETE_DATA"
    assert "invoice_header.invoice_number" in res_missing.missing_fields
    assert "invoice_header.vendor_name" in res_missing.missing_fields

    # Bad grand total
    bad_total = valid.model_copy(deep=True)
    bad_total.totals.grand_total = 999999
    res_bad = validator.validate(bad_total)
    assert res_bad.is_valid is False
    assert res_bad.exception_type == "GRAND_TOTAL_MISMATCH"


def test_workflow_without_api_key_flags_configuration_exception(sample_files: dict[str, Path]):
    settings = Settings(gemini_api_key=None, openai_api_key=None, llm_provider="gemini")
    workflow = InvoiceAgentWorkflow(settings=settings)

    state = workflow.run(sample_files["text_pdf"])
    assert state["status"] == ProcessingStatus.EXCEPTION
    assert state["exception_type"] == "LLM_NOT_CONFIGURED"
    assert state["extraction_result"] is None


def test_workflow_corrupted_file_flags_parsing_exception(sample_files: dict[str, Path]):
    settings = Settings(gemini_api_key=None)
    workflow = InvoiceAgentWorkflow(settings=settings)

    state = workflow.run(sample_files["corrupted"])
    assert state["status"] == ProcessingStatus.EXCEPTION
    assert state["exception_type"] == "CORRUPTED_DOCUMENT"
    assert state["processing_stage"] == "DOCUMENT_PARSING"


class _StubRetryExtractor(LLMInvoiceExtractor):
    """Test double verifying LangGraph conditional retry + vision fallback without network."""

    def __init__(self) -> None:
        super().__init__(Settings(gemini_api_key="test-key"))
        self.calls = 0

    def extract(
        self,
        parsed_doc: ParsedDocument,
        retry_feedback: Optional[str] = None,
        use_vision: bool = False,
    ) -> InvoiceExtractionResult:
        self.calls += 1
        # First attempt returns bad total; second attempt corrects it
        grand_total = 14000.0 if self.calls == 1 else 14160.0
        return InvoiceExtractionResult(
            invoice_header=InvoiceHeader(
                invoice_date="2026-12-01",
                invoice_number="NSL-402",
                vendor_name="Northstar Logistics",
            ),
            invoice_lines=[
                InvoiceLine(
                    description="Freight Service",
                    quantity=3,
                    unit_price=4000,
                    taxable_amount=12000,
                    line_total=12000,
                )
            ],
            tax_lines=[
                TaxLine(tax_type="IGST", tax_rate=18, taxable_amount=12000, tax_amount=2160)
            ],
            totals=InvoiceTotals(
                subtotal=12000,
                total_tax=2160,
                grand_total=grand_total,
                currency="INR",
            ),
            metadata=ExtractionMetadata(extraction_method="stub_test"),
        )


def test_workflow_conditional_retry_recovers_on_second_attempt(sample_files: dict[str, Path]):
    stub = _StubRetryExtractor()
    workflow = InvoiceAgentWorkflow(
        extractor=stub,
        settings=Settings(gemini_api_key="test-key", max_extraction_retries=2),
    )

    state = workflow.run(sample_files["scanned_pdf"])
    assert stub.calls == 2
    assert state["retry_count"] == 1
    assert state["status"] == ProcessingStatus.COMPLETED
    assert state["extraction_result"].totals.grand_total == 14160.0
