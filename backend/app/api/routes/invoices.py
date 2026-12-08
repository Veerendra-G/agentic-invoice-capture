import logging
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.api import (
    BatchUploadResponse,
    ExceptionListResponse,
    InvoiceDetailResponse,
    InvoiceListResponse,
    InvoiceReviewRequest,
    UploadResponseItem,
)
from app.services.invoice_repo import InvoiceRepository
from app.services.validator import InvoiceValidator
from app.storage.base import LocalStorageBackend, StorageBackend, get_storage_backend
from app.workflow.agent_graph import InvoiceAgentWorkflow

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/invoices", tags=["invoices"])


def get_workflow(settings: Settings = Depends(get_settings)) -> InvoiceAgentWorkflow:
    return InvoiceAgentWorkflow(settings=settings)


def get_storage(settings: Settings = Depends(get_settings)) -> StorageBackend:
    return get_storage_backend(settings)


@router.post("/upload", response_model=BatchUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_invoices(
    files: List[UploadFile] = File(...),
    hint_handwritten: bool = Query(default=False),
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage),
    workflow: InvoiceAgentWorkflow = Depends(get_workflow),
) -> BatchUploadResponse:
    if not files:
        raise HTTPException(status_code=400, detail="At least one invoice file must be uploaded.")

    repo = InvoiceRepository(db)
    results: List[UploadResponseItem] = []

    for upload in files:
        filename = upload.filename or "unnamed_invoice"
        content = await upload.read()
        ext = Path(filename).suffix.lower().lstrip(".") or "unknown"
        storage_key = storage.save(filename, content)

        doc, invoice = repo.create_initial_records(
            file_name=filename,
            file_type=ext,
            mime_type=upload.content_type,
            storage_path=storage_key,
            file_size_bytes=len(content),
        )

        # Process each invoice independently so one failure never stops the batch
        try:
            local_path = (
                storage.get_absolute_path(storage_key)
                if isinstance(storage, LocalStorageBackend)
                else Path(storage_key)
            )
            state = workflow.run(local_path, hint_handwritten=hint_handwritten)
            updated = repo.persist_workflow_outcome(invoice_id=invoice.id, state=state, is_retry=False)
            results.append(
                UploadResponseItem(
                    invoice_id=updated.id,
                    document_id=doc.id,
                    file_name=filename,
                    file_type=doc.file_type,
                    processing_status=updated.processing_status,
                    exception_type=state.get("exception_type"),
                    exception_reason=state.get("exception_reason"),
                )
            )
        except Exception as exc:
            logger.exception("Unexpected error processing %s", filename)
            results.append(
                UploadResponseItem(
                    invoice_id=invoice.id,
                    document_id=doc.id,
                    file_name=filename,
                    file_type=doc.file_type,
                    processing_status="EXCEPTION",
                    exception_type="INTERNAL_ERROR",
                    exception_reason=str(exc),
                )
            )

    return BatchUploadResponse(total_files=len(results), results=results)


@router.get("", response_model=InvoiceListResponse)
def list_invoices(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> InvoiceListResponse:
    repo = InvoiceRepository(db)
    return repo.list_invoices(page=page, page_size=page_size, status=status_filter, search=search)


@router.get("/exceptions", response_model=ExceptionListResponse)
def list_exceptions(
    resolution_status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> ExceptionListResponse:
    repo = InvoiceRepository(db)
    return repo.list_exceptions(resolution_status=resolution_status)


@router.get("/{invoice_id}", response_model=InvoiceDetailResponse)
def get_invoice(invoice_id: str, db: Session = Depends(get_db)) -> InvoiceDetailResponse:
    repo = InvoiceRepository(db)
    detail = repo.get_invoice_detail(invoice_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return detail


@router.get("/{invoice_id}/document")
def get_invoice_document(
    invoice_id: str,
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage),
):
    repo = InvoiceRepository(db)
    doc = repo.get_invoice_document(invoice_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Invoice document not found.")

    if isinstance(storage, LocalStorageBackend):
        file_path = storage.get_absolute_path(doc.storage_path)
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="Stored document file is missing.")
        return FileResponse(
            path=str(file_path),
            media_type=doc.mime_type or "application/octet-stream",
            filename=doc.file_name,
        )

    data = storage.read(doc.storage_path)
    return Response(
        content=data,
        media_type=doc.mime_type or "application/octet-stream",
        headers={"Content-Disposition": f'inline; filename="{doc.file_name}"'},
    )


@router.post("/{invoice_id}/retry", response_model=InvoiceDetailResponse)
def retry_invoice(
    invoice_id: str,
    hint_handwritten: bool = Query(default=False),
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage),
    workflow: InvoiceAgentWorkflow = Depends(get_workflow),
) -> InvoiceDetailResponse:
    repo = InvoiceRepository(db)
    doc = repo.get_invoice_document(invoice_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")

    if not isinstance(storage, LocalStorageBackend):
        raise HTTPException(status_code=501, detail="Retry currently requires local storage backend.")

    file_path = storage.get_absolute_path(doc.storage_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Original document file not found in storage.")

    state = workflow.run(file_path, hint_handwritten=hint_handwritten)
    repo.persist_workflow_outcome(invoice_id=invoice_id, state=state, is_retry=True)
    detail = repo.get_invoice_detail(invoice_id)
    assert detail is not None
    return detail


@router.put("/{invoice_id}/review", response_model=InvoiceDetailResponse)
def review_invoice(
    invoice_id: str,
    payload: InvoiceReviewRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvoiceDetailResponse:
    repo = InvoiceRepository(db)
    validator = InvoiceValidator(settings)
    detail = repo.apply_manual_review(invoice_id=invoice_id, payload=payload, validator=validator)
    if detail is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return detail
