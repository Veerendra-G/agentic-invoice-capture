import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class InvoiceDocumentModel(Base):
    __tablename__ = "invoice_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(64), nullable=False)
    mime_type: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    document_metadata: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    invoice: Mapped[Optional["InvoiceModel"]] = relationship(
        back_populates="document", uselist=False, cascade="all, delete-orphan"
    )
    exceptions: Mapped[List["InvoiceExceptionModel"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class InvoiceModel(Base):
    __tablename__ = "invoices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoice_documents.id", ondelete="CASCADE"), nullable=False, unique=True
    )

    # Header fields
    invoice_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    vendor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    vendor_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    customer_po: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)

    # Totals
    subtotal: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    discount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_tax: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    other_charges: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    grand_total: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # Statuses & metadata
    extraction_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UPLOADED", index=True)
    extraction_metadata: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    validation_details: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    audit_trail: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    document: Mapped["InvoiceDocumentModel"] = relationship(back_populates="invoice")
    lines: Mapped[List["InvoiceLineModel"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceLineModel.line_index"
    )
    taxes: Mapped[List["InvoiceTaxModel"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceTaxModel.id"
    )
    exceptions: Mapped[List["InvoiceExceptionModel"]] = relationship(back_populates="invoice")

    __table_args__ = (
        Index("ix_invoices_vendor_number", "vendor_name", "invoice_number"),
    )


class InvoiceLineModel(Base):
    __tablename__ = "invoice_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    invoice_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    line_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    item_code: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    quantity: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unit_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    taxable_amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    line_total: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    invoice: Mapped["InvoiceModel"] = relationship(back_populates="lines")


class InvoiceTaxModel(Base):
    __tablename__ = "invoice_taxes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    invoice_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tax_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    tax_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    taxable_amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tax_amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    invoice: Mapped["InvoiceModel"] = relationship(back_populates="taxes")


class InvoiceExceptionModel(Base):
    __tablename__ = "invoice_exceptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoice_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    invoice_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    processing_stage: Mapped[str] = mapped_column(String(64), nullable=False)
    exception_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exception_reason: Mapped[str] = mapped_column(Text, nullable=False)
    missing_fields: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    resolution_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="OPEN", index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    document: Mapped["InvoiceDocumentModel"] = relationship(back_populates="exceptions")
    invoice: Mapped[Optional["InvoiceModel"]] = relationship(back_populates="exceptions")
