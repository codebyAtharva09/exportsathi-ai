"""API request/response models."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ShipmentCreate(BaseModel):
    reference: str | None = None
    title: str = ""


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    shipment_id: int
    filename: str
    source_format: str
    doc_type: str
    doc_type_confidence: float
    fields: dict[str, Any]
    field_confidence: dict[str, float]
    extraction_method: str
    status: str
    parent_id: int | None
    created_at: datetime


class DiscrepancyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    severity: str
    field: str
    item_index: int | None
    message: str
    values: dict[str, Any]
    suggestion: dict[str, Any]
    status: str
    impact: dict[str, Any] | None = None  # money effect of the finding, computed per response (services/impact.py)


class ShipmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    reference: str
    title: str
    exporter: str
    buyer: str
    destination_country: str
    status: str
    readiness_score: float
    created_at: datetime
    updated_at: datetime
    document_count: int = 0
    open_issues: int = 0
    product: str = ""
    approval_status: str = "not_approved"
    step: str = "details"
    next_action: str = ""
    at_stake: dict[str, Any] | None = None  # invoice total minus agreed total, or null
    priority: dict[str, Any] | None = None  # {score, level, reasons}: which shipment to look at first


class ShipmentDetail(ShipmentOut):
    intake: dict[str, Any] = Field(default_factory=dict)
    hs_recommendation: dict[str, Any] = Field(default_factory=dict)
    confirmed_hs: str = ""
    golden_record: dict[str, Any] = Field(default_factory=dict)
    analysis: dict[str, Any] = Field(default_factory=dict)
    approval: dict[str, Any] = Field(default_factory=dict)
    documents: list[DocumentOut] = Field(default_factory=list)
    discrepancies: list[DiscrepancyOut] = Field(default_factory=list)


class FieldsUpdate(BaseModel):
    fields: dict[str, Any]
    doc_type: str | None = None


class DiscrepancyAction(BaseModel):
    action: str = "apply"  # apply | ignore | reopen | review | edit
    value: str | float | int | None = None  # for edit: the value the user typed
    reason: str | None = Field(None, max_length=500)  # for ignore: why the difference is acceptable (required when critical)


class IntakeText(BaseModel):
    text: str = Field(min_length=3, max_length=2000)
    title: str | None = None


class IntakeUpdate(BaseModel):
    fields: dict[str, Any]


class ApprovalIn(BaseModel):
    name: str = Field(max_length=100)
    role: str = Field(default="", max_length=100)
    bank_reason: str | None = Field(None, max_length=500)  # required when the invoice names another bank account than the last approved order

    @field_validator("name")
    @classmethod
    def _a_name(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2 or not any(c.isalpha() for c in v):  # letters of any language
            raise ValueError("Enter the approver's name (at least 2 characters).")
        return v


class ExchangeRate(BaseModel):
    currency: str = Field(min_length=3, max_length=3)
    rate: float = Field(gt=0, lt=10000)  # rupees per one unit of the currency
    reference: str = Field(min_length=3, max_length=200)  # e.g. the CBIC notification number and date


class ExporterCategory(BaseModel):
    category: Literal["DTA", "AA", "EOU", "SEZ"]


class HsConfirm(BaseModel):
    hs_code: str = Field(pattern=r"^\d{8}$")
    line: str | None = Field(default=None, max_length=300, description="Goods line description. Given: the code is confirmed for that line only. "
                             "Left out: it is confirmed for every line in its heading.")


class ActionToggle(BaseModel):
    name: str
    done: bool = True


class RegistrationIn(BaseModel):
    kind: str = Field(min_length=2, max_length=128)
    number: str = Field(default="", max_length=128)
    valid_to: str | None = None
