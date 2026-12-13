"""Local fills only. Intentionally contains no HTTP client or broker order endpoint."""
from datetime import timedelta
import math
from signal_atlas.domain import Signal, digest, ts


class PaperBroker:
    def __init__(self, config, store, run_id):
        self.config, self.store, self.run_id = config, store, run_id
        self.pending = {}
        self.positions = {}
        self.closed = []
        self.failed = []
        self.cash = config.initial_equity
        self.day = None
        self.day_start_equity = config.initial_equity

    def emit(self, kind, payload, key=None):
        self.store.record(self.run_id, kind, payload, key=key)

    def equity(self, book, at):
        equity = self.cash
        for p in self.positions.values():
            q = book.asof(p["asset"], at)
            if q is None or (at - q.timestamp).total_seconds() > self.config.max_quote_age_seconds:
                return None
            equity += p["quantity"] * q.bid - self.commission(q.bid, p["quantity"])
        return equity

    def commission(self, price, qty):
        return max(self.config.minimum_commission, self.config.commission_per_share * qty) + price * qty * self.config.fee_bps / 10000

    def submit(self, signal: Signal, book):
        c, now = self.config, signal.decided_at
        ident = digest([self.run_id, signal.event_id, signal.strategy, signal.asset])
        if ident in self.pending or ident in self.positions or any(p["id"] == ident for p in self.closed + self.failed):
            return "duplicate_order"
        reason = None
        equity = self.equity(book, now)
        day = now.date().isoformat()
        if self.day != day and equity is not None:
            self.day, self.day_start_equity = day, equity
        gross = sum(p["entry_price"] * p["quantity"] for p in self.positions.values())
        reserved = sum(p["notional"] for p in self.pending.values())
        if self.store.killed():
            reason = "kill_switch"
        elif signal.asset not in c.assets:
            reason = "asset_not_allowlisted"
        elif signal.direction < 0:
            reason = "short_borrow_unavailable"
        elif equity is None:
            reason = "unpriced_open_risk"
        elif equity <= self.day_start_equity - c.daily_loss_limit:
            reason = "daily_loss_limit"
        elif len(self.positions) + len(self.pending) >= c.max_open_positions:
            reason = "position_limit"
        elif any(p["asset"] == signal.asset for p in list(self.positions.values()) + list(self.pending.values())):
            reason = "asset_already_exposed"
        risk_budget = (equity or 0) * c.risk_per_trade_fraction
        notional = min(c.max_order_notional, max(0, c.max_gross_notional - gross - reserved),
                       max(0, self.cash * c.max_cash_allocation - reserved), risk_budget / (signal.stop_bps / 10000))
        if notional <= 0:
            reason = reason or "exposure_or_cash_limit"
        if reason:
            self.emit("order_rejected", {"id": ident, "reason": reason, "signal": signal.model_dump(mode="json")}, key=ident)
            return reason
        self.pending[ident] = {"id": ident, "asset": signal.asset, "notional": notional,
            "signal": signal.model_dump(mode="json"), "eligible_at": (now + timedelta(milliseconds=c.order_latency_ms)).isoformat(),
            "expires_at": (now + timedelta(seconds=c.order_timeout_seconds)).isoformat()}
        self.emit("order_submitted", self.pending[ident], key=ident)
        return None

    def invalidate_event(self, event_id, at):
        for ident, order in list(self.pending.items()):
            if order["signal"]["event_id"] == event_id:
                self.fail(ident, "subsequent_contradictory_report", at)
        for position in self.positions.values():
            if position["event_id"] == event_id:
                position["exit_due_at"] = at.isoformat()
                position["forced_exit_reason"] = "subsequent_contradictory_report"

    def fail(self, ident, reason, at):
        p = self.pending.pop(ident)
        p.update(reason=reason, failed_at=at.isoformat())
        self.failed.append(p)
        self.emit("order_failed", p, key=ident)

    def advance(self, at):
        for ident, p in list(self.pending.items()):
            if self.store.killed():
                self.fail(ident, "kill_switch", at)
            elif at > ts(p["expires_at"]):
                self.fail(ident, "no_executable_quote_before_timeout", at)

    def on_quote(self, q, book):
        now, c = q.received_at, self.config
        self.advance(now)
        latest = book.asof(q.asset, now)
        if latest is not None and latest.timestamp > q.timestamp:
            return
        killed = self.store.killed()
        # Exit first, using the observed bid. Overnight gaps flow through at their actual price.
        for ident, p in list(self.positions.items()):
            if p["asset"] != q.asset:
                continue
            stop = q.bid <= p["stop_price"]
            target = q.bid >= p["target_price"]
            if now < ts(p["exit_due_at"]) and not killed and not stop and not target:
                if not p.get("exit_eligible_at"):
                    continue
            if not p.get("exit_eligible_at"):
                reason = "emergency_stop" if killed else "stop_loss" if stop else "take_profit" if target else p.get("forced_exit_reason", "horizon_elapsed")
                trigger = now if (killed or stop or target) else ts(p["exit_due_at"])
                p["exit_eligible_at"] = (trigger + timedelta(milliseconds=c.order_latency_ms)).isoformat()
                p["requested_exit_reason"] = reason
            if now < ts(p["exit_eligible_at"]) or q.timestamp < ts(p["exit_eligible_at"]):
                continue
            reason = book.reject(q, now, c)
            if reason:
                self.emit("exit_deferred", {"id": ident, "reason": reason, "at": now.isoformat()}, key=[ident, now.isoformat()])
                continue
            if p["quantity"] > q.bid_size:
                self.emit("exit_deferred", {"id": ident, "reason": "insufficient_displayed_exit_size", "at": now.isoformat()}, key=[ident, now.isoformat()])
                continue
            price = q.bid * (1 - c.slippage_bps / 10000)
            exit_fee = self.commission(price, p["quantity"])
            self.cash += price * p["quantity"] - exit_fee
            p.update(exit_price=price, exit_fee=exit_fee, exit_at=now.isoformat(),
                     pnl=(price - p["entry_price"]) * p["quantity"] - p["entry_fee"] - exit_fee,
                     exit_reason=p["requested_exit_reason"])
            self.closed.append(p)
            del self.positions[ident]
            self.emit("trade_closed", p, key=ident)
        for ident, p in list(self.pending.items()):
            if p["asset"] != q.asset or now < ts(p["eligible_at"]):
                continue
            # A source quote generated before submission cannot fill an order received later.
            if q.timestamp < ts(p["eligible_at"]):
                continue
            reason = book.reject(q, now, c)
            if reason:
                continue
            signal = Signal.model_validate(p["signal"])
            if abs(q.mid / signal.reference_mid - 1) * 10000 > c.gap_limit_bps:
                self.fail(ident, "entry_gap_limit", now)
                continue
            if self.store.killed():
                self.fail(ident, "kill_switch", now)
                continue
            equity = self.equity(book, now)
            if equity is None or equity <= self.day_start_equity - c.daily_loss_limit:
                self.fail(ident, "daily_loss_limit_or_unknown_equity", now)
                continue
            price = q.ask * (1 + c.slippage_bps / 10000)
            # Conservative all-or-reject orders. No invented partial fills.
            qty = max(0, (p["notional"] - c.minimum_commission) / (price * (1 + c.fee_bps / 10000) + c.commission_per_share))
            if q.market != "24/7":
                qty = math.floor(qty)  # No unsupported fractional-order execution assumptions.
            if qty <= 0:
                self.fail(ident, "below_minimum_order_size", now)
                continue
            if qty > min(q.ask_size, (q.trade_volume or 0) * c.max_participation):
                self.fail(ident, "participation_or_displayed_size_limit", now)
                continue
            fee = self.commission(price, qty)
            roundtrip_cost = 2 * fee + price * qty * (q.spread_bps + 2 * c.slippage_bps) / 10000
            risk = price * qty * signal.stop_bps / 10000 + roundtrip_cost
            reward = price * qty * signal.take_profit_bps / 10000 - roundtrip_cost
            if risk > equity * c.risk_per_trade_fraction or reward / risk < c.min_net_reward_risk:
                self.fail(ident, "risk_budget_or_net_reward_risk", now)
                continue
            self.cash -= price * qty + fee
            position = {"id": ident, "asset": q.asset, "event_id": signal.event_id,
                "strategy": signal.strategy, "event_class": signal.event_class, "quantity": qty,
                "entry_price": price, "entry_fee": fee, "entry_at": now.isoformat(),
                "stop_price": price * (1 - signal.stop_bps / 10000),
                "target_price": price * (1 + signal.take_profit_bps / 10000), "planned_risk_usd": risk,
                "exit_due_at": (now + timedelta(seconds=signal.exit_after_seconds)).isoformat()}
            self.positions[ident] = position
            del self.pending[ident]
            self.emit("trade_opened", position, key=ident)

    def snapshot(self):
        return {k: getattr(self, k) for k in ("pending", "positions", "closed", "failed", "cash", "day", "day_start_equity")}

    def restore(self, state):
        for k in ("pending", "positions", "closed", "failed", "cash", "day", "day_start_equity"):
            setattr(self, k, state[k])  # Missing/corrupt fields fail closed; never reset silently.
