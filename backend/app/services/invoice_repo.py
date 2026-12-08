from typing import List, Optional, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    InvoiceDocumentModel,
    InvoiceExceptionModel,
    InvoiceLineModel,
    InvoiceModel,
    InvoiceTaxModel,
)
from app.schemas.api import (
    DocumentInfo,
    ExceptionListResponse,
    ExceptionRecordResponse,
    InvoiceDashboardStats,
    InvoiceDetailResponse,
    InvoiceListResponse,
    InvoiceReviewRequest,
    InvoiceSummary,
)
from app.schemas.invoice import (
    InvoiceExtractionResult,
    InvoiceHeader,
    InvoiceLine,
    InvoiceTotals,
    ProcessingStatus,
    TaxLine,
)
from app.services.validator import InvoiceValidator
from app.workflow.agent_graph import InvoiceWorkflowState


class InvoiceRepository:
    """Transactional persistence for invoices, lines, taxes, documents, and exceptions."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create_initial_records(
        self,
        *,
        file_name: str,
        file_type: str,
        mime_type: Optional[str],
        storage_path: str,
        file_size_bytes: int,
    ) -> Tuple[InvoiceDocumentModel, InvoiceModel]:
        doc = InvoiceDocumentModel(
            file_name=file_name,
            file_type=file_type,
            mime_type=mime_type,
            storage_path=storage_path,
            file_size_bytes=file_size_bytes,
            page_count=1,
        )
        self.db.add(doc)
        self.db.flush()

        invoice = InvoiceModel(
            document_id=doc.id,
            extraction_status="PENDING",
            validation_status="PENDING",
            processing_status=ProcessingStatus.PROCESSING.value,
        )
        self.db.add(invoice)
        self.db.commit()
        self.db.refresh(doc)
        self.db.refresh(invoice)
        return doc, invoice

    def persist_workflow_outcome(
        self,
        *,
        invoice_id: str,
        state: InvoiceWorkflowState,
        is_retry: bool = False,
    ) -> InvoiceModel:
        invoice = (
            self.db.execute(
                select(InvoiceModel)
                .options(
                    joinedload(InvoiceModel.document),
                    joinedload(InvoiceModel.lines),
                    joinedload(InvoiceModel.taxes),
                )
                .where(InvoiceModel.id == invoice_id)
            )
            .unique()
            .scalar_one()
        )

        parsed_doc = state.get("parsed_document")
        if parsed_doc is not None:
            invoice.document.file_type = parsed_doc.document_format.value
            invoice.document.page_count = parsed_doc.page_count
            invoice.document.document_metadata = {
                "parser_used": parsed_doc.parser_used,
                "ocr_confidence": parsed_doc.ocr_confidence,
                **(parsed_doc.metadata or {}),
            }

        extracted: Optional[InvoiceExtractionResult] = state.get("extraction_result")
        validation = state.get("validation_result")
        final_status: ProcessingStatus = state.get("status", ProcessingStatus.EXCEPTION)

        # Clear existing lines & taxes to avoid duplicates on retry
        invoice.lines.clear()
        invoice.taxes.clear()
        self.db.flush()

        if extracted is not None:
            hdr = extracted.invoice_header
            tot = extracted.totals
            invoice.invoice_date = hdr.invoice_date
            invoice.invoice_number = hdr.invoice_number
            invoice.vendor_name = hdr.vendor_name
            invoice.vendor_address = hdr.vendor_address
            invoice.customer_po = hdr.customer_po

            invoice.subtotal = tot.subtotal
            invoice.discount = tot.discount
            invoice.total_tax = tot.total_tax
            invoice.other_charges = tot.other_charges
            invoice.grand_total = tot.grand_total
            invoice.currency = tot.currency

            invoice.extraction_metadata = extracted.metadata.model_dump()
            invoice.extraction_status = "EXTRACTED"

            for idx, line in enumerate(extracted.invoice_lines):
                invoice.lines.append(
                    InvoiceLineModel(
                        line_index=idx,
                        description=line.description,
                        item_code=line.item_code,
                        quantity=line.quantity,
                        unit_price=line.unit_price,
                        taxable_amount=line.taxable_amount,
                        line_total=line.line_total,
                    )
                )

            for tax in extracted.tax_lines:
                invoice.taxes.append(
                    InvoiceTaxModel(
                        tax_type=tax.tax_type,
                        tax_rate=tax.tax_rate,
                        taxable_amount=tax.taxable_amount,
                        tax_amount=tax.tax_amount,
                    )
                )
        else:
            invoice.extraction_status = "FAILED"

        if validation is not None:
            invoice.validation_status = "VALIDATED" if validation.is_valid else "FAILED"
            invoice.validation_details = validation.model_dump()
        else:
            invoice.validation_status = "SKIPPED" if extracted is None else "PENDING"
            invoice.validation_details = {}

        invoice.processing_status = final_status.value
        invoice.audit_trail = list(state.get("audit_trail", []))

        # Manage exception records
        if final_status in {ProcessingStatus.EXCEPTION, ProcessingStatus.NEEDS_REVIEW}:
            prior_count = self.db.scalar(
                select(func.count(InvoiceExceptionModel.id)).where(
                    InvoiceExceptionModel.document_id == invoice.document_id
                )
            ) or 0
            retry_total = int(state.get("retry_count", 0)) + (prior_count if is_retry else 0)
            exc_record = InvoiceExceptionModel(
                document_id=invoice.document_id,
                invoice_id=invoice.id,
                file_name=invoice.document.file_name,
                processing_stage=state.get("processing_stage", "UNKNOWN"),
                exception_type=state.get("exception_type") or "PROCESSING_FAILED",
                exception_reason=state.get("exception_reason") or "Unknown processing error.",
                missing_fields=list(state.get("missing_fields", [])),
                retry_count=retry_total,
                resolution_status="OPEN",
            )
            self.db.add(exc_record)
        elif final_status == ProcessingStatus.COMPLETED:
            # Resolve any prior open exceptions for this document
            open_exceptions = self.db.scalars(
                select(InvoiceExceptionModel).where(
                    InvoiceExceptionModel.document_id == invoice.document_id,
                    InvoiceExceptionModel.resolution_status == "OPEN",
                )
            ).all()
            for exc in open_exceptions:
                exc.resolution_status = "RESOLVED"

        self.db.commit()
        self.db.refresh(invoice)
        return invoice

    def get_dashboard_stats(self) -> InvoiceDashboardStats:
        rows = self.db.execute(
            select(InvoiceModel.processing_status, func.count(InvoiceModel.id)).group_by(
                InvoiceModel.processing_status
            )
        ).all()
        counts = {status: cnt for status, cnt in rows}
        total = sum(counts.values())
        return InvoiceDashboardStats(
            total=total,
            completed=counts.get(ProcessingStatus.COMPLETED.value, 0),
            processing=counts.get(ProcessingStatus.PROCESSING.value, 0)
            + counts.get(ProcessingStatus.UPLOADED.value, 0),
            exceptions=counts.get(ProcessingStatus.EXCEPTION.value, 0),
            needs_review=counts.get(ProcessingStatus.NEEDS_REVIEW.value, 0),
        )

    def list_invoices(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        status: Optional[str] = None,
        search: Optional[str] = None,
    ) -> InvoiceListResponse:
        stmt = select(InvoiceModel).options(joinedload(InvoiceModel.document))
        count_stmt = select(func.count(InvoiceModel.id))

        if status:
            stmt = stmt.where(InvoiceModel.processing_status == status)
            count_stmt = count_stmt.where(InvoiceModel.processing_status == status)

        if search and search.strip():
            term = f"%{search.strip()}%"
            stmt = stmt.join(InvoiceDocumentModel).where(
                or_(
                    InvoiceModel.invoice_number.ilike(term),
                    InvoiceModel.vendor_name.ilike(term),
                    InvoiceDocumentModel.file_name.ilike(term),
                )
            )
            count_stmt = count_stmt.join(InvoiceDocumentModel).where(
                or_(
                    InvoiceModel.invoice_number.ilike(term),
                    InvoiceModel.vendor_name.ilike(term),
                    InvoiceDocumentModel.file_name.ilike(term),
                )
            )

        total = self.db.scalar(count_stmt) or 0
        offset = (page - 1) * page_size
        items = (
            self.db.execute(
                stmt.order_by(InvoiceModel.created_at.desc()).offset(offset).limit(page_size)
            )
            .unique()
            .scalars()
            .all()
        )

        summaries = [
            InvoiceSummary(
                id=inv.id,
                document_id=inv.document_id,
                file_name=inv.document.file_name,
                file_type=inv.document.file_type,
                invoice_number=inv.invoice_number,
                invoice_date=inv.invoice_date,
                vendor_name=inv.vendor_name,
                customer_po=inv.customer_po,
                grand_total=inv.grand_total,
                currency=inv.currency,
                processing_status=inv.processing_status,
                extraction_status=inv.extraction_status,
                validation_status=inv.validation_status,
                created_at=inv.created_at,
                updated_at=inv.updated_at,
            )
            for inv in items
        ]

        return InvoiceListResponse(
            items=summaries,
            total=total,
            page=page,
            page_size=page_size,
            stats=self.get_dashboard_stats(),
        )

    def get_invoice_detail(self, invoice_id: str) -> Optional[InvoiceDetailResponse]:
        inv = (
            self.db.execute(
                select(InvoiceModel)
                .options(
                    joinedload(InvoiceModel.document),
                    joinedload(InvoiceModel.lines),
                    joinedload(InvoiceModel.taxes),
                    joinedload(InvoiceModel.exceptions),
                )
                .where(InvoiceModel.id == invoice_id)
            )
            .unique()
            .scalar_one_or_none()
        )
        if inv is None:
            return None

        return InvoiceDetailResponse(
            id=inv.id,
            document=DocumentInfo(
                id=inv.document.id,
                file_name=inv.document.file_name,
                file_type=inv.document.file_type,
                mime_type=inv.document.mime_type,
                file_size_bytes=inv.document.file_size_bytes,
                page_count=inv.document.page_count,
                created_at=inv.document.created_at,
            ),
            invoice_header=InvoiceHeader(
                invoice_date=inv.invoice_date,
                invoice_number=inv.invoice_number,
                vendor_name=inv.vendor_name,
                vendor_address=inv.vendor_address,
                customer_po=inv.customer_po,
            ),
            invoice_lines=[
                InvoiceLine(
                    description=line.description,
                    item_code=line.item_code,
                    quantity=line.quantity,
                    unit_price=line.unit_price,
                    taxable_amount=line.taxable_amount,
                    line_total=line.line_total,
                )
                for line in inv.lines
            ],
            tax_lines=[
                TaxLine(
                    tax_type=t.tax_type,
                    tax_rate=t.tax_rate,
                    taxable_amount=t.taxable_amount,
                    tax_amount=t.tax_amount,
                )
                for t in inv.taxes
            ],
            totals=InvoiceTotals(
                subtotal=inv.subtotal,
                discount=inv.discount,
                total_tax=inv.total_tax,
                other_charges=inv.other_charges,
                grand_total=inv.grand_total,
                currency=inv.currency,
            ),
            processing_status=inv.processing_status,
            extraction_status=inv.extraction_status,
            validation_status=inv.validation_status,
            extraction_metadata=inv.extraction_metadata or {},
            validation_details=inv.validation_details or {},
            audit_trail=inv.audit_trail or [],
            exceptions=[
                ExceptionRecordResponse(
                    id=e.id,
                    document_id=e.document_id,
                    invoice_id=e.invoice_id,
                    file_name=e.file_name,
                    processing_stage=e.processing_stage,
                    exception_type=e.exception_type,
                    exception_reason=e.exception_reason,
                    missing_fields=e.missing_fields or [],
                    retry_count=e.retry_count,
                    resolution_status=e.resolution_status,
                    processing_status=inv.processing_status,
                    created_at=e.created_at,
                    updated_at=e.updated_at,
                )
                for e in sorted(inv.exceptions, key=lambda x: x.created_at, reverse=True)
            ],
            created_at=inv.created_at,
            updated_at=inv.updated_at,
        )

    def list_exceptions(self, resolution_status: Optional[str] = None) -> ExceptionListResponse:
        stmt = select(InvoiceExceptionModel).options(joinedload(InvoiceExceptionModel.invoice))
        if resolution_status:
            stmt = stmt.where(InvoiceExceptionModel.resolution_status == resolution_status)
        rows = (
            self.db.execute(stmt.order_by(InvoiceExceptionModel.created_at.desc()))
            .unique()
            .scalars()
            .all()
        )
        items = [
            ExceptionRecordResponse(
                id=e.id,
                document_id=e.document_id,
                invoice_id=e.invoice_id,
                file_name=e.file_name,
                processing_stage=e.processing_stage,
                exception_type=e.exception_type,
                exception_reason=e.exception_reason,
                missing_fields=e.missing_fields or [],
                retry_count=e.retry_count,
                resolution_status=e.resolution_status,
                processing_status=e.invoice.processing_status if e.invoice else None,
                created_at=e.created_at,
                updated_at=e.updated_at,
            )
            for e in rows
        ]
        return ExceptionListResponse(items=items, total=len(items))

    def get_invoice_document(self, invoice_id: str) -> Optional[InvoiceDocumentModel]:
        inv = (
            self.db.execute(
                select(InvoiceModel)
                .options(joinedload(InvoiceModel.document))
                .where(InvoiceModel.id == invoice_id)
            )
            .unique()
            .scalar_one_or_none()
        )
        return inv.document if inv else None

    def apply_manual_review(
        self,
        invoice_id: str,
        payload: InvoiceReviewRequest,
        validator: InvoiceValidator,
    ) -> Optional[InvoiceDetailResponse]:
        inv = (
            self.db.execute(
                select(InvoiceModel)
                .options(
                    joinedload(InvoiceModel.document),
                    joinedload(InvoiceModel.lines),
                    joinedload(InvoiceModel.taxes),
                    joinedload(InvoiceModel.exceptions),
                )
                .where(InvoiceModel.id == invoice_id)
            )
            .unique()
            .scalar_one_or_none()
        )
        if inv is None:
            return None

        extracted = InvoiceExtractionResult(
            invoice_header=payload.invoice_header,
            invoice_lines=payload.invoice_lines,
            tax_lines=payload.tax_lines,
            totals=payload.totals,
        )
        validation = validator.validate(extracted)

        inv.invoice_date = payload.invoice_header.invoice_date
        inv.invoice_number = payload.invoice_header.invoice_number
        inv.vendor_name = payload.invoice_header.vendor_name
        inv.vendor_address = payload.invoice_header.vendor_address
        inv.customer_po = payload.invoice_header.customer_po

        inv.subtotal = payload.totals.subtotal
        inv.discount = payload.totals.discount
        inv.total_tax = payload.totals.total_tax
        inv.other_charges = payload.totals.other_charges
        inv.grand_total = payload.totals.grand_total
        inv.currency = payload.totals.currency

        inv.lines.clear()
        inv.taxes.clear()
        self.db.flush()

        for idx, line in enumerate(payload.invoice_lines):
            inv.lines.append(
                InvoiceLineModel(
                    line_index=idx,
                    description=line.description,
                    item_code=line.item_code,
                    quantity=line.quantity,
                    unit_price=line.unit_price,
                    taxable_amount=line.taxable_amount,
                    line_total=line.line_total,
                )
            )
        for tax in payload.tax_lines:
            inv.taxes.append(
                InvoiceTaxModel(
                    tax_type=tax.tax_type,
                    tax_rate=tax.tax_rate,
                    taxable_amount=tax.taxable_amount,
                    tax_amount=tax.tax_amount,
                )
            )

        inv.validation_details = validation.model_dump()
        inv.validation_status = "VALIDATED" if validation.is_valid else "FAILED"
        inv.extraction_status = "MANUALLY_CORRECTED"

        trail = list(inv.audit_trail or [])
        if payload.approve and validation.is_valid:
            inv.processing_status = ProcessingStatus.COMPLETED.value
            trail.append("Manual review approved and validated; marked COMPLETED.")
            for exc in inv.exceptions:
                if exc.resolution_status == "OPEN":
                    exc.resolution_status = "APPROVED"
        else:
            inv.processing_status = ProcessingStatus.NEEDS_REVIEW.value
            trail.append(
                f"Manual review saved; status remains NEEDS_REVIEW ({validation.summary_reason or 'awaiting approval'})."
            )
        inv.audit_trail = trail

        self.db.commit()
        return self.get_invoice_detail(invoice_id)
