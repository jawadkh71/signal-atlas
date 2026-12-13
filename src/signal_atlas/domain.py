import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ts(value: str | datetime) -> datetime:
    d = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if d.tzinfo is None:
        raise ValueError("Timezone required; never guess a timestamp timezone")
    return d.astimezone(timezone.utc)


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, allow_nan=False).encode()).hexdigest()


def implementation_digest():
    from pathlib import Path
    root = Path(__file__).parent
    return digest({p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in sorted(root.rglob("*.py"))})


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Event(StrictModel):
    event_id: str
    source: str
    url: str
    title: str
    body: str = ""
    published_at: datetime | None
    received_at: datetime
    verified_at: datetime | None = None
    event_type: str = "unknown"
    affected_assets: list[str] = Field(default_factory=list)
    facts: dict[str, Any] = Field(default_factory=dict)
    verification: str = "unverified"
    origin: str = ""
    subject_key: str = ""
    revision: bool = False

    @field_validator("published_at", "received_at", "verified_at")
    @classmethod
    def aware(cls, v):
        return ts(v) if v is not None else None

    @field_validator("url")
    @classmethod
    def safe_url(cls, v):
        if not v.startswith("https://"):
            raise ValueError("HTTPS source URL required")
        return v

    @property
    def available_at(self):
        return max(x for x in (self.published_at, self.received_at, self.verified_at) if x)


class Quote(StrictModel):
    asset: str
    source: str
    timestamp: datetime
    received_at: datetime
    bid: float = Field(gt=0)
    ask: float = Field(gt=0)
    bid_size: float = Field(ge=0)
    ask_size: float = Field(ge=0)
    # Incremental observed trade volume since the preceding quote, in asset units.
    trade_volume: float | None = Field(default=None, ge=0)
    market: str = "XNYS"
    currency: str = "USD"
    halted: bool | None = None
    feed: str = "unknown"

    @field_validator("timestamp", "received_at")
    @classmethod
    def aware(cls, v):
        return ts(v)

    @model_validator(mode="after")
    def valid(self):
        if self.ask < self.bid:
            raise ValueError("Crossed quote")
        if self.timestamp > self.received_at:
            raise ValueError("Source time is after receipt; clock skew must be resolved")
        return self

    @property
    def mid(self):
        return (self.bid + self.ask) / 2

    @property
    def spread_bps(self):
        return (self.ask - self.bid) / self.mid * 10000


class Extraction(StrictModel):
    event_type: str
    assets: list[str]
    direction: Literal[-1, 0, 1] = 0
    surprise: float | None = None
    horizon: Literal["minutes", "days", "unknown"] = "unknown"
    mechanism: str
    # A hypothesis parameter, never represented as estimated profit or calibrated probability.
    hypothesized_move_bps: float = Field(0, ge=0, le=1000)
    evidence: list[str] = Field(default_factory=list)
    llm_status: str = "disabled"
    llm_audit: dict[str, Any] = Field(default_factory=dict)


class Signal(StrictModel):
    event_id: str
    strategy: str
    asset: str
    direction: Literal[-1, 1]
    decided_at: datetime
    exit_after_seconds: int
    reference_mid: float
    event_class: str
    rationale: str
    expected_remaining_bps: float
    stop_bps: float = Field(25, gt=0)
    take_profit_bps: float = Field(75, gt=0)


class Decision(StrictModel):
    event_id: str
    strategy: str
    decided_at: datetime
    accepted: bool
    reason: str
    asset: str | None = None
    signal: Signal | None = None
    evidence: dict[str, Any] = Field(default_factory=dict)
