"""Frozen candidate H1: delayed SPY continuation after scheduled FOMC statements.

This is a hypothesis, not a qualified strategy. Price confirms the event; text
sentiment and post-release knowledge never set the direction.
"""
from signal_atlas.domain import Decision, Signal, ts


class FomcMomentum:
    name = "fomc_momentum"
    delay_seconds = 300
    max_age_seconds = 360
    hold_seconds = 1200

    def decide(self, event, extraction, at, book, config):
        return self._decide(event, extraction, at, book, config, confirmation=True)

    def _decide(self, event, extraction, at, book, config, confirmation):
        def reject(reason, **evidence):
            return [Decision(event_id=event.event_id, strategy=self.name, decided_at=at,
                             accepted=False, reason=reason, asset="SPY", evidence=evidence)]
        if event.event_type != "fomc_statement":
            return reject("event_outside_frozen_hypothesis")
        if event.source != "official_rss" or not event.url.startswith("https://www.federalreserve.gov/"):
            return reject("official_fomc_source_required")
        if event.facts.get("scheduled") is not True:
            return reject("scheduled_status_not_established")
        try:
            if ts(event.facts["schedule_known_at"]) >= event.published_at:
                return reject("schedule_not_point_in_time")
        except (KeyError, ValueError, TypeError):
            return reject("schedule_not_point_in_time")
        if (at - event.published_at).total_seconds() > self.max_age_seconds:
            return reject("missed_entry_window")
        if "SPY" not in config.assets:
            return reject("asset_not_allowlisted")
        q = book.asof("SPY", at)
        reason = book.reject(q, at, config)
        if reason:
            return reject(reason)
        if q.feed != "sip":
            return reject("consolidated_quotes_required")
        before = book.before_publication("SPY", event.published_at)
        if before is None or (event.published_at - before.timestamp).total_seconds() > 10:
            return reject("pre_release_quote_missing_or_stale")
        move = (q.mid / before.mid - 1) * 10000
        if confirmation and move < 10:
            return reject("positive_continuation_not_confirmed", first_five_minute_bps=move)
        if confirmation and move > 60:
            return reject("initial_move_too_extended", first_five_minute_bps=move)
        signal = Signal(event_id=event.event_id, strategy=self.name, asset="SPY", direction=1,
            decided_at=at, exit_after_seconds=self.hold_seconds, reference_mid=q.mid,
            event_class="fomc_statement", rationale="H1 frozen delayed continuation candidate; not a model return forecast",
            expected_remaining_bps=75, stop_bps=25, take_profit_bps=75)
        return [Decision(event_id=event.event_id, strategy=self.name, decided_at=at, accepted=True,
            reason="candidate_requires_execution_and_profitability_validation", asset="SPY", signal=signal,
            evidence={"first_five_minute_bps": move, "entry_after_seconds": 300,
                "stop_bps_assumption": 25, "target_bps_assumption": 75,
                "quote_timestamp": q.timestamp.isoformat(), "quote_received_at": q.received_at.isoformat()})]
