"""Validated domain and LLM response schemas for fictional case review."""
from enum import Enum
from typing import Literal
from pydantic import BaseModel, Field, model_validator


class Statement(BaseModel):
    id: str
    speaker: str
    role: str
    date_given: str | None = None
    text: str


class TimeValue(BaseModel):
    raw: str
    start: str | None = None
    end: str | None = None
    precision: Literal["exact", "minute", "hour", "part_of_day", "day", "unknown"] = "unknown"
    relative_to: str | None = None


class LocationValue(BaseModel):
    raw: str
    canonical: str | None = None
    level: Literal["room", "building", "street", "area", "unknown"] = "unknown"


class QuantityValue(BaseModel):
    raw: str
    value: float | None = None
    unit: str | None = None
    approximate: bool = False


FactKind = Literal[
    "departure",
    "arrival",
    "presence",
    "headcount",
    "appearance",
    "state",
    "event",
    "sequence",
]


class Fact(BaseModel):
    id: str
    statement_id: str
    speaker: str
    kind: FactKind | None = None
    entity: str | None = None
    subject: str
    predicate: str
    object: str | None = None
    attribute_name: str | None = None
    attribute_value: str | None = None
    before_event: str | None = None
    after_event: str | None = None
    time: TimeValue | None = None
    location: LocationValue | None = None
    quantity: QuantityValue | None = None
    attributes: dict[str, str] = Field(default_factory=dict)
    polarity: Literal["affirmed", "negated"] = "affirmed"
    hedged: bool = False
    quote: str = Field(min_length=1)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    extraction_confidence: float = Field(ge=0, le=1, default=0.8)


class ContradictionType(str, Enum):
    TIME = "time"
    LOCATION = "location"
    QUANTITY = "quantity"
    SEQUENCE = "sequence"
    ATTRIBUTE = "attribute"
    PRESENCE = "presence"


class Contradiction(BaseModel):
    id: str
    type: ContradictionType
    fact_a: Fact
    fact_b: Fact
    rule_triggered: str
    normalized_a: str
    normalized_b: str
    judge_verdict: Literal["inconsistent", "compatible", "uncertain"]
    judge_explanation: str
    possible_innocent_explanations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    severity: Literal["high", "medium", "low"]
    review_status: Literal["pending", "confirmed", "dismissed", "follow_up"] = "pending"
    reviewer_note: str = ""


class Case(BaseModel):
    id: str
    title: str
    summary: str
    date: str
    fictional: Literal[True]
    statements: list[Statement]
    entity_aliases: dict[str, str] = Field(default_factory=dict)
    location_aliases: dict[str, str] = Field(default_factory=dict)
    location_levels: dict[str, str] = Field(default_factory=dict)
    location_parents: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def unique_statements(self) -> "Case":
        """Reject ambiguous source identifiers."""
        if len({s.id for s in self.statements}) != len(self.statements):
            raise ValueError("Statement IDs must be unique")
        return self


class ExtractedClaim(BaseModel):
    kind: FactKind = "event"
    entity: str = ""
    subject: str = ""
    predicate: str = ""
    object: str | None = None
    attribute_name: str | None = None
    attribute_value: str | None = None
    before_event: str | None = None
    after_event: str | None = None
    time_raw: str | None = None
    location_raw: str | None = None
    quantity_raw: str | None = None
    quantity_value: float | None = None
    quantity_unit: str | None = None
    quantity_approximate: bool = False
    attributes: dict[str, str] = Field(default_factory=dict)
    polarity: Literal["affirmed", "negated"] = "affirmed"
    hedged: bool = False
    quote: str = Field(min_length=1)
    sentence_idx: int = Field(default=0, ge=0)
    extraction_confidence: float = Field(default=0.8, ge=0, le=1)


class Hypothesis(BaseModel):
    type: ContradictionType
    rule: str
    normalized_a: str
    normalized_b: str
    strength: Literal["hard", "soft"] = "hard"


class JudgeResponse(BaseModel):
    verdict: Literal["inconsistent", "compatible", "uncertain"]
    explanation: str
    possible_innocent_explanations: list[str] = Field(default_factory=list, max_length=3)
    severity_hint: Literal["high", "medium", "low"]


class TruthItem(BaseModel):
    id: str
    type: ContradictionType
    statement_a: str
    statement_b: str
    quote_a: str
    quote_b: str
    description: str


class GroundTruth(BaseModel):
    contradictions: list[TruthItem]
    decoys: list[TruthItem]


class PairAssessment(JudgeResponse):
    type: ContradictionType | None = None
    normalized_a: str = ""
    normalized_b: str = ""

    @model_validator(mode="after")
    def require_type(self) -> "PairAssessment":
        """Require a typed proposal when the all-pairs baseline retains a flag."""
        if self.verdict != "compatible" and self.type is None:
            raise ValueError("Retained assessments require a contradiction type")
        return self


class RunResult(BaseModel):
    case: Case
    facts: list[Fact]
    flags: list[Contradiction]
    mode: Literal["hybrid", "rules_only", "llm_only"] = "hybrid"
    offline: bool
    latency_seconds: float
    llm_calls: dict[str, int]
    warnings: list[str] = Field(default_factory=list)
