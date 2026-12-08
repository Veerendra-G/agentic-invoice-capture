from pathlib import Path
from typing import Optional

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.api.routes.invoices import get_storage, get_workflow
from app.config import Settings
from app.db.models import (
    InvoiceDocumentModel,
    InvoiceExceptionModel,
    InvoiceLineModel,
    InvoiceModel,
    InvoiceTaxModel,
)
from app.db.session import Base, _db_schema, get_db
from app.main import app
from app.schemas.invoice import (
    ExtractionMetadata,
    InvoiceExtractionResult,
    InvoiceHeader,
    InvoiceLine,
    InvoiceTotals,
    ParsedDocument,
    TaxLine,
)
from app.services.llm_extractor import LLMInvoiceExtractor
from app.storage.base import LocalStorageBackend
from app.workflow.agent_graph import InvoiceAgentWorkflow
from tests.sample_generator import generate_all_sample_invoices


class _DeterministicTestExtractor(LLMInvoiceExtractor):
    """Test extractor that maps parsed document text from generated samples into real schemas."""

    def __init__(self) -> None:
        super().__init__(Settings(gemini_api_key="test-key"))
        self.retry_mode = False

    def extract(
        self,
        parsed_doc: ParsedDocument,
        retry_feedback: Optional[str] = None,
        use_vision: bool = False,
    ) -> InvoiceExtractionResult:
        text = parsed_doc.raw_text
        if "INV-1001" in text:
            return InvoiceExtractionResult(
                invoice_header=InvoiceHeader(
                    invoice_date="2026-12-07",
                    invoice_number="INV-1001",
                    vendor_name="ABC Technologies",
                    vendor_address="Hyderabad, Telangana",
                    customer_po="PO-5001",
                ),
                invoice_lines=[
                    InvoiceLine(
                        description="Laptop",
                        quantity=2,
                        unit_price=50000,
                        taxable_amount=100000,
                        line_total=100000,
                    ),
                    InvoiceLine(
                        description="USB-C Dock",
                        quantity=1,
                        unit_price=5000,
                        taxable_amount=5000,
                        line_total=5000,
                    ),
                ],
                tax_lines=[
                    TaxLine(tax_type="CGST", tax_rate=9, taxable_amount=105000, tax_amount=9450),
                    TaxLine(tax_type="SGST", tax_rate=9, taxable_amount=105000, tax_amount=9450),
                ],
                totals=InvoiceTotals(
                    subtotal=105000,
                    total_tax=18900,
                    grand_total=123900,
                    currency="INR",
                ),
                metadata=ExtractionMetadata(extraction_method="test_structured"),
            )

        if "AC-2026-088" in text:
            return InvoiceExtractionResult(
                invoice_header=InvoiceHeader(
                    invoice_date="2026-12-05",
                    invoice_number="AC-2026-088",
                    vendor_name="Apex Cloud Services Pvt Ltd",
                    vendor_address="Bengaluru, Karnataka",
                    customer_po="PO-9921",
                ),
                invoice_lines=[
                    InvoiceLine(
                        description="Cloud Hosting Plan",
                        quantity=2,
                        unit_price=15000,
                        taxable_amount=30000,
                        line_total=30000,
                    ),
                    InvoiceLine(
                        description="Managed DB Addon",
                        quantity=1,
                        unit_price=10000,
                        taxable_amount=10000,
                        line_total=10000,
                    ),
                ],
                tax_lines=[
                    TaxLine(tax_type="CGST", tax_rate=9, taxable_amount=40000, tax_amount=3600),
                    TaxLine(tax_type="SGST", tax_rate=9, taxable_amount=40000, tax_amount=3600),
                ],
                totals=InvoiceTotals(
                    subtotal=40000,
                    total_tax=7200,
                    grand_total=47200,
                    currency="INR",
                ),
                metadata=ExtractionMetadata(extraction_method="test_structured"),
            )

        if "Delta Traders" in text:
            return InvoiceExtractionResult(
                invoice_header=InvoiceHeader(
                    invoice_date="2026-12-06",
                    invoice_number=None,
                    vendor_name="Delta Traders",
                ),
                invoice_lines=[
                    InvoiceLine(
                        description="Paper Ream",
                        quantity=10,
                        unit_price=200,
                        taxable_amount=2000,
                        line_total=2000,
                    )
                ],
                totals=InvoiceTotals(subtotal=2000, grand_total=2000, currency="INR"),
                metadata=ExtractionMetadata(extraction_method="test_structured"),
            )

        if "SIG-101" in text:
            grand = 3540.0 if self.retry_mode else 9999.0
            return InvoiceExtractionResult(
                invoice_header=InvoiceHeader(
                    invoice_date="2026-12-07",
                    invoice_number="SIG-101",
                    vendor_name="Sigma Corp",
                ),
                invoice_lines=[
                    InvoiceLine(
                        description="Keyboard",
                        quantity=2,
                        unit_price=1500,
                        taxable_amount=3000,
                        line_total=3000,
                    )
                ],
                totals=InvoiceTotals(
                    subtotal=3000,
                    total_tax=540,
                    grand_total=grand,
                    currency="INR",
                ),
                metadata=ExtractionMetadata(extraction_method="test_structured"),
            )

        return InvoiceExtractionResult()


@pytest.fixture()
def api_env(tmp_path: Path):
    db_path = tmp_path / "test_invoices.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    if _db_schema:
        engine = engine.execution_options(schema_translate_map={_db_schema: None})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    storage = LocalStorageBackend(tmp_path / "uploads")
    extractor = _DeterministicTestExtractor()
    workflow = InvoiceAgentWorkflow(
        extractor=extractor,
        settings=Settings(gemini_api_key="test-key", max_extraction_retries=1),
    )

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_workflow] = lambda: workflow

    samples = generate_all_sample_invoices(tmp_path / "samples")
    client = TestClient(app)

    yield client, TestingSessionLocal, samples, extractor

    app.dependency_overrides.clear()
    engine.dispose()


def test_batch_upload_persistence_exceptions_retry_and_manual_review(api_env):
    client, SessionMaker, samples, extractor = api_env

    # 1. Batch upload: valid PDF, valid DOCX, missing inv #, bad total, corrupted PDF
    upload_keys = ["text_pdf", "docx", "missing_invoice_number", "bad_total", "corrupted"]
    files = [
        ("files", (samples[k].name, samples[k].read_bytes(), "application/octet-stream"))
        for k in upload_keys
    ]
    resp = client.post("/api/invoices/upload", files=files)
    assert resp.status_code == 201
    data = resp.json()
    assert data["total_files"] == 5

    by_name = {r["file_name"]: r for r in data["results"]}
    assert by_name[samples["text_pdf"].name]["processing_status"] == "COMPLETED"
    assert by_name[samples["docx"].name]["processing_status"] == "COMPLETED"
    assert by_name[samples["missing_invoice_number"].name]["processing_status"] == "NEEDS_REVIEW"
    assert by_name[samples["bad_total"].name]["processing_status"] == "NEEDS_REVIEW"
    assert by_name[samples["corrupted"].name]["processing_status"] == "EXCEPTION"

    # 2. List invoices & verify dashboard stats
    list_resp = client.get("/api/invoices?page=1&page_size=10")
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["total"] == 5
    assert list_data["stats"]["completed"] == 2
    assert list_data["stats"]["needs_review"] == 2
    assert list_data["stats"]["exceptions"] == 1

    # 3. Get invoice detail & verify normalized tables
    pdf_id = by_name[samples["text_pdf"].name]["invoice_id"]
    detail_resp = client.get(f"/api/invoices/{pdf_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["invoice_header"]["invoice_number"] == "INV-1001"
    assert len(detail["invoice_lines"]) == 2
    assert len(detail["tax_lines"]) == 2
    assert detail["totals"]["grand_total"] == 123900

    # 4. Stream original document
    doc_resp = client.get(f"/api/invoices/{pdf_id}/document")
    assert doc_resp.status_code == 200
    assert doc_resp.content.startswith(b"%PDF")

    # 5. List exceptions
    exc_resp = client.get("/api/invoices/exceptions")
    assert exc_resp.status_code == 200
    assert exc_resp.json()["total"] == 3

    # 6. Retry bad_total after enabling fixed extraction -> no duplicate invoice rows!
    bad_total_id = by_name[samples["bad_total"].name]["invoice_id"]
    extractor.retry_mode = True
    retry_resp = client.post(f"/api/invoices/{bad_total_id}/retry")
    assert retry_resp.status_code == 200
    assert retry_resp.json()["processing_status"] == "COMPLETED"
    assert retry_resp.json()["totals"]["grand_total"] == 3540.0

    with SessionMaker() as db:
        assert db.scalar(select(func.count(InvoiceModel.id))) == 5
        assert db.scalar(select(func.count(InvoiceDocumentModel.id))) == 5
        assert db.scalar(select(func.count(InvoiceLineModel.id))) >= 4
        assert db.scalar(select(func.count(InvoiceTaxModel.id))) >= 4

    # 7. Manual review & approval for missing_invoice_number
    missing_id = by_name[samples["missing_invoice_number"].name]["invoice_id"]
    missing_detail = client.get(f"/api/invoices/{missing_id}").json()
    missing_detail["invoice_header"]["invoice_number"] = "DT-2026-007"
    review_resp = client.put(
        f"/api/invoices/{missing_id}/review",
        json={
            "invoice_header": missing_detail["invoice_header"],
            "invoice_lines": missing_detail["invoice_lines"],
            "tax_lines": missing_detail["tax_lines"],
            "totals": missing_detail["totals"],
            "approve": True,
        },
    )
    assert review_resp.status_code == 200
    assert review_resp.json()["processing_status"] == "COMPLETED"
    assert review_resp.json()["invoice_header"]["invoice_number"] == "DT-2026-007"
