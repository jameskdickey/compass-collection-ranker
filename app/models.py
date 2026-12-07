"""Structured, validated schemas shared by every module.

AI output is parsed into these models; the scoring engine only ever sees
validated objects, never free text.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field


def new_id() -> str:
    return uuid4().hex[:12]


class Classification(str, Enum):
    mandatory = "mandatory"
    deal_breaker = "deal_breaker"  # phrased as the thing to AVOID; "match" = property avoids it
    strong = "strong"
    moderate = "moderate"
    nice_to_have = "nice_to_have"
    inferred = "inferred"
    flexible = "flexible"


GATING = {Classification.mandatory, Classification.deal_breaker}


class Status(str, Enum):
    confirmed_match = "confirmed_match"
    probable_match = "probable_match"
    partial_match = "partial_match"
    alternative_match = "alternative_match"
    modification_match = "modification_match"  # potential match with modification
    unknown = "unknown"
    probable_non_match = "probable_non_match"
    confirmed_non_match = "confirmed_non_match"


STATUS_LABELS = {
    Status.confirmed_match: "Confirmed match",
    Status.probable_match: "Probable match",
    Status.partial_match: "Partial match",
    Status.alternative_match: "Alternative match",
    Status.modification_match: "Potential match with modification",
    Status.unknown: "Unknown",
    Status.probable_non_match: "Probable non-match",
    Status.confirmed_non_match: "Confirmed non-match",
}


class StructuredRule(BaseModel):
    """Deterministic check against a normalized listing field."""
    field: str  # e.g. bedrooms, bathrooms, price, sqft, garage_spaces, stories, year_built, lot_acres
    op: str  # gte | lte | eq | contains
    value: str | float | int


class Criterion(BaseModel):
    id: str = Field(default_factory=new_id)
    name: str
    definition: str = ""
    classification: Classification = Classification.moderate
    weight: int = Field(default=5, ge=1, le=10)
    explicit: bool = True
    confirmed: bool = True  # inferred criteria start unconfirmed and are NOT scored
    source: str = ""
    quote: str = ""
    source_date: Optional[str] = None
    ai_confidence: float = Field(default=0.8, ge=0, le=1)
    alternatives: list[str] = []  # phrases that satisfy the underlying objective another way
    positive_phrases: list[str] = []  # language that suggests the feature exists
    negative_phrases: list[str] = []  # language that contradicts it
    rules: list[StructuredRule] = []
    overlap_group: Optional[str] = None  # criteria sharing a group share weight


class Listing(BaseModel):
    id: str = Field(default_factory=new_id)
    mls_number: Optional[str] = None
    address: str = ""
    price: Optional[float] = None
    status: Optional[str] = None
    bedrooms: Optional[float] = None
    bathrooms: Optional[float] = None
    sqft: Optional[float] = None
    lot_acres: Optional[float] = None
    year_built: Optional[int] = None
    stories: Optional[float] = None
    garage_spaces: Optional[float] = None
    style: Optional[str] = None
    hoa: Optional[str] = None
    remarks: str = ""  # public remarks
    agent_remarks: str = ""  # agent-only, never exported to clients
    features: str = ""  # room descriptions, amenities, other structured text
    photo_url: Optional[str] = None
    listing_url: Optional[str] = None
    raw: dict = {}  # original imported row, preserved for verification
    updated_at: Optional[str] = None

    def dedupe_key(self) -> str:
        if self.mls_number:
            return "mls:" + self.mls_number.strip().lower()
        return "addr:" + " ".join(self.address.lower().replace(",", " ").split())

    def text_corpus(self) -> dict[str, str]:
        return {"public remarks": self.remarks, "agent remarks": self.agent_remarks,
                "features": self.features, "style": self.style or "", "hoa": self.hoa or ""}


class Evaluation(BaseModel):
    criterion_id: str
    status: Status
    match_value: Optional[float] = None  # only used to fine-tune alternative_match (0.8-1.0)
    confidence: float = Field(default=0.6, ge=0, le=1)
    explanation: str = ""
    evidence: str = ""  # exact quote from the listing
    evidence_source: str = ""
    contradictions: str = ""
    questions: list[str] = []
    hidden_in_fields: bool = False  # met per remarks/docs, but structured MLS fields hide or contradict it
    overridden: bool = False


class ScoringConfig(BaseModel):
    status_values: dict[str, float] = {
        "confirmed_match": 1.0, "probable_match": 0.85, "alternative_match": 0.9,
        "partial_match": 0.5, "modification_match": 0.35,
        "probable_non_match": 0.15, "confirmed_non_match": 0.0,
    }
    unknown_prior: float = 0.5  # neutral assumption for unknowns in the ranking score
    overlap_cap: float = 1.5  # a group's total weight is capped at 1.5x its heaviest member
    comment_threshold: float = 0.70
