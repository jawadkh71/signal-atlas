"""Deterministic metrics. Missing observations or costs produce nulls, never fabricated zeros."""
import math
import random
from collections import defaultdict
from statistics import mean, stdev


def trade_metrics(trades, initial_equity):
    pnl = [float(t["pnl"]) for t in trades]
    if not pnl:
        return {k: None for k in ("net_trading_pnl", "net_trading_return", "profit_factor", "win_rate", "average_realized_r", "average_win_loss_ratio")}
    gains, losses = sum(max(x, 0) for x in pnl), -sum(min(x, 0) for x in pnl)
    wins, lost = [x for x in pnl if x > 0], [-x for x in pnl if x < 0]
    rs = [t["pnl"] / t["planned_risk_usd"] for t in trades if t.get("planned_risk_usd", 0) > 0]
    return {"net_trading_pnl": sum(pnl), "net_trading_return": sum(pnl) / initial_equity,
        "profit_factor": gains / losses if losses else None, "profit_factor_no_losses": losses == 0,
        "win_rate": len(wins) / len(pnl), "average_realized_r": mean(rs) if rs else None,
        "average_win_loss_ratio": mean(wins) / mean(lost) if wins and lost else None}


def equity_metrics(daily_equity):
    if len(daily_equity) < 3 or any(x is None or x <= 0 for x in daily_equity):
        return {"maximum_drawdown": None, "daily_sharpe": None}
    high, dd = daily_equity[0], 0
    for x in daily_equity:
        high = max(high, x)
        dd = max(dd, 1 - x / high)
    returns = [b / a - 1 for a, b in zip(daily_equity, daily_equity[1:])]
    sd = stdev(returns)
    # Zero risk-free rate is an explicit benchmark assumption; not an observed yield.
    return {"maximum_drawdown": dd,
            "daily_sharpe": mean(returns) / sd * math.sqrt(252) if sd > 0 and len(returns) >= 252 else None,
            "sharpe_risk_free_assumption": 0}


def year_block_lower_bound(year_pnl, seed=1701, samples=2000):
    values = list(year_pnl.values())
    if len(values) < 5:
        return None
    rng = random.Random(seed)
    draws = sorted(sum(rng.choice(values) for _ in values) for _ in range(samples))
    return draws[int(.025 * samples)]


def economic_viability(trading_pnl, years, initial_equity, monthly_data=None, monthly_infra=None, monthly_ai=None, one_time_data=None, funding_fx_cost=None):
    costs = [monthly_data, monthly_infra, monthly_ai, one_time_data, funding_fx_cost]
    if any(x is None for x in costs) or trading_pnl is None:
        return {"status": "UNKNOWN_COSTS_OR_PERFORMANCE", "operating_cost": None, "net_economic_pnl": None}
    total = (monthly_data + monthly_infra + monthly_ai) * 12 * years + one_time_data + funding_fx_cost
    return {"status": "CALCULATED_FROM_CONFIGURED_COSTS", "operating_cost": total,
        "net_economic_pnl": trading_pnl - total, "net_economic_return": (trading_pnl - total) / initial_equity}
