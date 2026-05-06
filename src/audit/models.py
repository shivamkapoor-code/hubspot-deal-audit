from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Verdict(StrEnum):
    SHOULD_BE_ASSIGNED = "Should Be Assigned"
    POSSIBLE_NEEDS_SUBJECTIVE_REVIEW = "Possible — Needs Subjective Review"
    NEEDS_DATA_REVIEW = "Needs Data Review"
    CORRECTLY_UNASSIGNED = "Correctly Unassigned"


class ActivityChannel(StrEnum):
    INBOUND_CALL = "InboundCall"
    OUTBOUND_CALL = "OutboundCall"
    EMAIL = "Email"
    SMS = "SMS"
    NOTE = "Note"


class SubjectiveJudgment(StrEnum):
    QUALIFIES = "qualifies"
    DOES_NOT_QUALIFY = "does_not_qualify"
    AMBIGUOUS = "ambiguous"
    DEFERRED = "deferred"  # Phase 1 stub: not yet judged by LLM


class Deal(BaseModel):
    reference_id: str
    customer_name: str
    customer_email: str | None = None
    hubspot_contact_id: str | None = None
    delivery_date: datetime | None = None
    sale_pending_date: datetime | None = None
    close_date: datetime | None = None


class Activity(BaseModel):
    id: str
    timestamp: datetime
    channel: ActivityChannel
    advisor_id: str | None = None
    advisor_name: str | None = None
    duration_seconds: int | None = None  # calls only
    direction: Literal["inbound", "outbound"] | None = None
    body: str | None = None


class Advisor(BaseModel):
    name: str
    hubspot_user_id: str
    active_from: date
    active_to: date | None = None


class AuditResult(BaseModel):
    deal: Deal
    verdict: Verdict
    suggested_advisor: str | None = None
    suggested_hubspot_id: str | None = None
    reason: str | None = None
    evidence: list[str] = Field(default_factory=list)
    anchor_event: Literal["delivered", "sale-pending", "closed"] | None = None
    anchor_date: datetime | None = None
