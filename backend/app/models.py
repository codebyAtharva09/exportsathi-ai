"""ORM models: shipments group documents; analysis produces discrepancies and generated documents."""
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .core.db import Base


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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    documents: Mapped[list["Document"]] = relationship(back_populates="shipment", cascade="all, delete-orphan")
    discrepancies: Mapped[list["Discrepancy"]] = relationship(back_populates="shipment", cascade="all, delete-orphan")


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(512))
    mime: Mapped[str] = mapped_column(String(128), default="")
    source_format: Mapped[str] = mapped_column(String(16), default="")  # pdf | excel | image | email | text
    doc_type: Mapped[str] = mapped_column(String(32), default="unknown")  # purchase_order | commercial_invoice | packing_list | shipping_instructions
    doc_type_confidence: Mapped[float] = mapped_column(Float, default=0)
    text: Mapped[str] = mapped_column(Text, default="")
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    field_confidence: Mapped[dict] = mapped_column(JSON, default=dict)
    extraction_method: Mapped[str] = mapped_column(String(32), default="rules")  # rules | rules+llm | ocr+rules
    status: Mapped[str] = mapped_column(String(32), default="processed")
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # email attachments point to the email
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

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
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | resolved | ignored
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    shipment: Mapped[Shipment] = relationship(back_populates="discrepancies")


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class IntegrationSync(Base):
    """Every exchange with XportPRO (outbound push, inbound webhook, callback), kept for audit and retry."""
    __tablename__ = "integration_sync"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    system: Mapped[str] = mapped_column(String(32), default="xportpro")
    direction: Mapped[str] = mapped_column(String(16))  # outbound | inbound | callback
    external_ref: Mapped[str] = mapped_column(String(128), default="")
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | sent | failed | received
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    response: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
