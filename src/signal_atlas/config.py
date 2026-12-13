from typing import Literal
from pydantic import BaseModel, Field


class Settings(BaseModel):
    execution_mode: Literal["replay"] = "replay"
    initial_equity: float = Field(3000, gt=0)
    max_order_notional: float = Field(4500, gt=0)
    max_gross_notional: float = Field(5000, gt=0)
    max_open_positions: int = Field(1, gt=0)
    daily_loss_limit: float = Field(30, gt=0)
    risk_per_trade_fraction: float = Field(.005, gt=0, le=.02)
    max_cash_allocation: float = Field(.9, gt=0, le=1)
    min_net_reward_risk: float = Field(1.5, gt=0)
    commission_per_share: float = Field(.005, ge=0)
    minimum_commission: float = Field(1.0, ge=0)
    active_strategies: str = "reaction"
    max_spread_bps: float = Field(20, gt=0)
    min_trade_volume: float = Field(100, ge=0)
    max_quote_age_seconds: float = Field(10, gt=0)
    max_participation: float = Field(0.01, gt=0, le=0.1)
    fee_bps: float = Field(.5, ge=0)
    slippage_bps: float = Field(3, ge=0)
    order_latency_ms: int = Field(250, ge=0)
    order_timeout_seconds: int = Field(30, gt=0)
    gap_limit_bps: float = Field(100, gt=0)
    allowed_assets: str = "DEMO"

    @property
    def assets(self) -> set[str]:
        return {a.strip().upper() for a in self.allowed_assets.split(",") if a.strip()}

    def research_config(self):
        """Only non-secret decision parameters belong in a replay artifact."""
        return {k: v for k, v in self.model_dump(mode="json").items() if k in {
            "initial_equity", "max_order_notional", "max_gross_notional", "max_open_positions",
            "daily_loss_limit", "max_spread_bps", "min_trade_volume", "max_quote_age_seconds",
            "max_participation", "fee_bps", "slippage_bps", "order_latency_ms", "order_timeout_seconds",
            "gap_limit_bps", "allowed_assets", "execution_mode", "risk_per_trade_fraction",
            "max_cash_allocation", "min_net_reward_risk", "commission_per_share", "minimum_commission",
            "active_strategies"}}
