import heapq
from collections import Counter, defaultdict
from datetime import timedelta
from signal_atlas.domain import Event, Extraction, Quote, digest, ts
from signal_atlas.execution import PaperBroker
from signal_atlas.extraction import rules
from signal_atlas.market import MarketBook
from signal_atlas.quality import QualityGate
from signal_atlas.strategies import REGISTRY


class ResearchEngine:
    def __init__(self, config, store, run_id):
        self.config, self.store, self.run_id = config, store, run_id
        self.book, self.quality = MarketBook(), QualityGate()
        self.broker = PaperBroker(config, store, run_id)
        self.events = {}
        self.extractions = {}
        self.tasks = []
        self.counts = Counter()
        self.last_at = None
        self.equity_marks = []
        names = [n.strip() for n in config.active_strategies.split(",")]
        if any(n not in REGISTRY for n in names):
            raise ValueError("Unknown strategy name")
        self.strategies = [REGISTRY[n] for n in names]

    def audit(self, kind, data, key=None):
        self.store.record(self.run_id, kind, data, key=key)

    async def ingest(self, record):
        # Raw is saved BEFORE parsing. Malformed/unsupported input remains auditable.
        self.audit("raw", record, key=digest(record))
        try:
            kind = record["kind"]
            if kind == "event":
                obj = Event.model_validate(record["data"])
                at = obj.available_at
            elif kind == "quote":
                obj = Quote.model_validate(record["data"])
                at = obj.received_at
            else:
                self.counts["invalid_records"] += 1
                self.audit("invalid", {"reason": "unsupported_record_kind", "record_sha256": digest(record)})
                return
            if self.last_at and at < self.last_at:
                raise ValueError("Receipt order moved backwards")
        except (ValueError, KeyError, TypeError):
            self.counts["invalid_records"] += 1
            self.audit("invalid", {"reason": "schema_or_receipt_order", "record_sha256": digest(record)})
            return
        # Strictly earlier tasks run before this receipt. Equal-time tasks run afterwards.
        self.advance(at, inclusive=False)
        self.last_at = at
        if kind == "quote":
            self.book.add(obj)
            self.counts["quotes"] += 1
            self.broker.on_quote(obj, self.book)
            self.equity_marks.append((at.isoformat(), self.broker.equity(self.book, at)))
        else:
            self.counts["events"] += 1
            self.audit("event", obj.model_dump(mode="json"), key=obj.event_id)
            gate_at = obj.available_at
            # An event claiming verification in the future cannot be used at receipt.
            if gate_at > at:
                self.reject(obj, "verification_not_available_at_receipt", at)
            else:
                reason = self.quality.inspect(obj, at)
                if reason:
                    if reason == "contradictory_reports":
                        for previous in self.events.values():
                            if previous.subject_key == obj.subject_key:
                                self.broker.invalidate_event(previous.event_id, at)
                    self.reject(obj, reason, at)
                else:
                    self.counts["verified"] += 1
                    self.events[obj.event_id] = obj
                    result = rules(obj)
                    self.extractions[obj.event_id] = result
                    self.audit("extraction", {"event_id": obj.event_id, "available_at": gate_at.isoformat(),
                        **result.model_dump(mode="json")}, key=obj.event_id)
                    for s in self.strategies:
                        due = max(gate_at, obj.published_at + timedelta(seconds=s.delay_seconds))
                        heapq.heappush(self.tasks, (due, obj.event_id, s.name))
        self.advance(at)

    def reject(self, event, reason, at):
        self.counts["quality_rejected"] += 1
        self.audit("decision", {"event_id": event.event_id, "strategy": "quality", "accepted": False,
            "reason": reason, "decided_at": at.isoformat(), "asset": None}, key=[event.event_id, "quality", reason])

    def advance(self, at, inclusive=True):
        self.broker.advance(at)
        while self.tasks and (self.tasks[0][0] <= at if inclusive else self.tasks[0][0] < at):
            due, ident, name = heapq.heappop(self.tasks)
            event = self.events[ident]
            s = next(s for s in self.strategies if s.name == name)
            if event.subject_key in self.quality.conflicted:
                self.reject(event, "contradictory_reports", due)
                continue
            for d in s.decide(event, self.extractions[ident], due, self.book, self.config):
                self.counts["eligible" if d.accepted else "strategy_rejected"] += 1
                self.audit("decision", d.model_dump(mode="json"), key=[ident, name, d.asset])
                if d.signal:
                    self.broker.submit(d.signal, self.book)

    def report(self):
        groups = defaultdict(list)
        for p in self.broker.closed:
            groups[p["event_class"]].append(p["pnl"])
        pnl = sum(p["pnl"] for p in self.broker.closed)
        return {"run_id": self.run_id, "counts": dict(self.counts), "closed_trades": len(self.broker.closed),
            "open_positions": len(self.broker.positions), "pending_orders": len(self.broker.pending),
            "pending_decisions": len(self.tasks), "failed_orders": len(self.broker.failed),
            "realized_pnl": pnl if self.broker.closed else None,
            "initial_equity_assumption": self.config.initial_equity, "cash": self.broker.cash,
            "by_event_class": {k: {"trades": len(v), "pnl": sum(v), "win_rate": sum(x > 0 for x in v) / len(v)} for k, v in groups.items()},
            "cost_model": self.config.research_config(), "live_orders_enabled": False,
            "limitations": ["Unclosed positions are not treated as zero-return trades.",
                "No empirical profitability claim; hypotheses require independent evaluation.",
                "Displayed-size fills are a conservative simulation, not queue-position reconstruction."]}

    def snapshot(self):
        return {"version": 1, "events": {k: v.model_dump(mode="json") for k, v in self.events.items()},
            "extractions": {k: v.model_dump(mode="json") for k, v in self.extractions.items()},
            "seen": [v.model_dump(mode="json") for v in self.quality.seen],
            "conflicted": sorted(self.quality.conflicted),
            "quotes": {k: [q.model_dump(mode="json") for q in v[-10000:]] for k, v in self.book.quotes.items()},
            "tasks": [[t.isoformat(), i, n] for t, i, n in self.tasks], "counts": dict(self.counts),
            "last_at": self.last_at.isoformat() if self.last_at else None, "broker": self.broker.snapshot(),
            "equity_marks": self.equity_marks}

    def restore(self, data):
        if data["version"] != 1:
            raise ValueError("Unsupported checkpoint; migration required")
        self.events = {k: Event.model_validate(v) for k, v in data["events"].items()}
        self.extractions = {k: Extraction.model_validate(v) for k, v in data["extractions"].items()}
        self.quality.seen = [Event.model_validate(v) for v in data["seen"]]
        self.quality.conflicted = set(data["conflicted"])
        self.book.quotes = {k: [Quote.model_validate(q) for q in v] for k, v in data["quotes"].items()}
        self.tasks = [(ts(t), i, n) for t, i, n in data["tasks"]]
        heapq.heapify(self.tasks)
        self.counts.update(data["counts"])
        self.last_at = ts(data["last_at"]) if data["last_at"] else None
        self.broker.restore(data["broker"])
        self.equity_marks = data["equity_marks"]
