"""ORM models: shipments group documents; analysis produces discrepancies and generated documents."""
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .core.db import Base


class UTCDateTime(TypeDecorator):
    """SQLite drops the time zone; put UTC back so clients can show local time."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def now() -> datetime:
    return datetime.now(timezone.utc)


class Shipment(Base):
    __tablename__ = "shipments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reference: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(255), default="")
    exporter: Mapped[str] = mapped_column(String(255), default="")
    buyer: Mapped[str] = mapped_column(String(255), default="")
    destination_country: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(32), default="draft")  # draft | review | verified
    readiness_score: Mapped[float] = mapped_column(Float, default=0)
    intake: Mapped[dict] = mapped_column(JSON, default=dict)  # structured shipment details from the exporter's request
    hs_recommendation: Mapped[dict] = mapped_column(JSON, default=dict)  # top-3 candidates + clarifying question
    confirmed_hs: Mapped[str] = mapped_column(String(16), default="")  # set only by the exporter
    golden_record: Mapped[dict] = mapped_column(JSON, default=dict)  # reconciled, verified shipment data
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)  # last analysis summary
    approval: Mapped[dict] = mapped_column(JSON, default=dict)  # {by, role, at, fingerprint}; see services/approval.py
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, onupdate=now)

    documents: Mapped[list["Document"]] = relationship(back_populates="shipment", cascade="all, delete-orphan")
    discrepancies: Mapped[list["Discrepancy"]] = relationship(back_populates="shipment", cascade="all, delete-orphan")
    generated: Mapped[list["GeneratedDocument"]] = relationship(back_populates="shipment", cascade="all, delete-orphan")
    export_job: Mapped["ExportJob | None"] = relationship(back_populates="shipment", cascade="all, delete-orphan", uselist=False)


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(512))
    mime: Mapped[str] = mapped_column(String(128), default="")
    source_format: Mapped[str] = mapped_column(String(16), default="")  # pdf | excel | image | email | text
    doc_type: Mapped[str] = mapped_column(String(32), default="unknown")  # purchase_order | commercial_invoice | packing_list | shipping_instructions | proforma_invoice | supplier_invoice | shipping_bill | transport_document
    doc_type_confidence: Mapped[float] = mapped_column(Float, default=0)
    text: Mapped[str] = mapped_column(Text, default="")
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    field_confidence: Mapped[dict] = mapped_column(JSON, default=dict)
    extraction_method: Mapped[str] = mapped_column(String(32), default="rules")  # rules | rules+llm | ocr+rules
    status: Mapped[str] = mapped_column(String(32), default="processed")
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # email attachments point to the email
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)

    shipment: Mapped[Shipment] = relationship(back_populates="documents")


class Discrepancy(Base):
    __tablename__ = "discrepancies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(String(16))  # critical | warning | info
    field: Mapped[str] = mapped_column(String(64))
    item_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message: Mapped[str] = mapped_column(Text)
    values: Mapped[dict] = mapped_column(JSON, default=dict)  # {doc_type: value}
    suggestion: Mapped[dict] = mapped_column(JSON, default=dict)  # {value, reason, apply_to:[doc_ids]}
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | review | resolved | ignored
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)

    shipment: Mapped[Shipment] = relationship(back_populates="discrepancies")


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)


class GeneratedDocument(Base):
    """Every generated version is kept. `fingerprint` is the shipment data it was built from."""
    __tablename__ = "generated_documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer, default=1)
    fingerprint: Mapped[str] = mapped_column(String(16))
    approved_by: Mapped[str] = mapped_column(String(128), default="")  # empty = draft
    stored_path: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)

    shipment: Mapped[Shipment] = relationship(back_populates="generated")


class ExportJob(Base):
    """A shipment in the XportPRO replica. `data` is the approved hand-off it received; see services/xport.py."""
    __tablename__ = "export_jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id", ondelete="CASCADE"), index=True, unique=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    fingerprint: Mapped[str] = mapped_column(String(16), default="")
    shipping: Mapped[dict] = mapped_column(JSON, default=dict)  # Shipping Bill, transport document, vessel
    bank: Mapped[dict] = mapped_column(JSON, default=dict)  # documents sent, payment due
    receipts: Mapped[list] = mapped_column(JSON, default=list)  # [{id, date, amount, reference}]
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)

    shipment: Mapped[Shipment] = relationship(back_populates="export_job")


class Registration(Base):
    """An exporter's registration on file (IEC, RCMC, ...). One per kind; used to mark plan registrations as done."""
    __tablename__ = "registrations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(128), index=True)
    number: Mapped[str] = mapped_column(String(128), default="")
    valid_to: Mapped[str] = mapped_column(String(10), default="")  # ISO date, empty = no expiry
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
