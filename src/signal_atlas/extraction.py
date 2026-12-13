"""Deterministic numeric and causal rules for replay hypotheses."""
import math
from signal_atlas.domain import Event, Extraction, ts


def number(value):
    if isinstance(value, bool):
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def rules(event: Event) -> Extraction:
    facts = event.facts
    assets = sorted(set(event.affected_assets))
    out = Extraction(event_type=event.event_type, assets=assets,
                     mechanism="No supported causal rule; abstain. Sentiment is not a return forecast.")
    if any(word in event.title.lower() for word in ("rumor", "rumour", "unconfirmed", "denies")):
        return out
    actual = number(facts.get("actual"))
    expected = number(facts.get("consensus"))
    asof = facts.get("consensus_asof")
    try:
        valid_consensus = asof and event.published_at and ts(asof) < event.published_at
    except (ValueError, TypeError):
        valid_consensus = False
    same_units = facts.get("actual_unit") and facts.get("actual_unit") == facts.get("consensus_unit")
    if event.event_type == "economic_release" and actual is not None and expected is not None and valid_consensus and same_units:
        out.surprise = actual - expected
        category = str(facts.get("category", "")).lower()
        # A deliberately narrow, falsifiable rates hypothesis. Other macro releases are ambiguous.
        if category in {"inflation rate yoy", "core inflation rate yoy", "cpi yoy"} and "TLT" in assets:
            out.assets = ["TLT"]
            out.direction = -1 if out.surprise > 0 else 1 if out.surprise < 0 else 0
            out.horizon = "minutes"
            out.hypothesized_move_bps = min(80, abs(out.surprise) * 40)
            out.mechanism = "Inflation above pre-release consensus may raise discount rates and lower duration-bond prices; hypothesis only."
            out.evidence = [f"actual={actual}; consensus={expected}; unit={facts['actual_unit']}; consensus_asof={asof}"]
    if event.event_type == "earnings" and len(assets) == 1:
        a, c = number(facts.get("eps_actual")), number(facts.get("eps_consensus"))
        ra, rc = number(facts.get("revenue_actual")), number(facts.get("revenue_consensus"))
        if valid_consensus and facts.get("eps_unit") == "USD/share" and facts.get("revenue_unit") == "USD" and all(x is not None for x in (a, c, ra, rc)):
            if (a > c and ra > rc) or (a < c and ra < rc):
                out.direction = 1 if a > c else -1
                out.surprise = a - c
                out.horizon = "days"
                out.hypothesized_move_bps = 100
                out.mechanism = "Aligned EPS and revenue surprise versus recorded pre-release consensus; valuation and guidance can invalidate this hypothesis."
                out.evidence = [f"EPS {a} vs {c}; revenue {ra} vs {rc}; consensus_asof={asof}"]
    return out
