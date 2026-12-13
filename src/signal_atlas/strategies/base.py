from signal_atlas.domain import Decision, Signal


class Strategy:
    name = "base"
    delay_seconds = 0
    max_age_seconds = 0
    hold_seconds = 0
    min_move_bps = 0

    def decide(self, event, extraction, at, book, config):
        def reject(reason, asset=None, **evidence):
            return Decision(event_id=event.event_id, strategy=self.name, decided_at=at,
                            accepted=False, reason=reason, asset=asset, evidence=evidence)
        if not event.published_at or (at - event.published_at).total_seconds() > self.max_age_seconds:
            return [reject("stale_event")]
        if extraction.direction == 0:
            return [reject("no_supported_causal_edge", llm_status=extraction.llm_status)]
        if self.name == "repricing" and extraction.horizon != "days":
            return [reject("horizon_mismatch")]
        decisions = []
        for asset in extraction.assets:
            if asset not in config.assets:
                decisions.append(reject("asset_not_allowlisted", asset))
                continue
            q = book.asof(asset, at)
            reason = book.reject(q, at, config)
            if reason:
                decisions.append(reject(reason, asset))
                continue
            baseline = book.before_publication(asset, event.published_at)
            if baseline is None or (event.published_at - baseline.timestamp).total_seconds() > 60:
                decisions.append(reject("pre_news_quote_missing_or_stale", asset))
                continue
            move = (q.mid / baseline.mid - 1) * 10000 * extraction.direction
            remaining = extraction.hypothesized_move_bps - max(0, move)
            costs = q.spread_bps + 2 * (config.fee_bps + config.slippage_bps)
            evidence = {"signed_post_news_move_bps": move, "hypothesis_bps": extraction.hypothesized_move_bps,
                        "remaining_hypothesis_bps": remaining, "round_trip_cost_bps": costs,
                        "quote_timestamp": q.timestamp.isoformat(), "quote_received_at": q.received_at.isoformat(),
                        "publication_latency_seconds": (event.received_at - event.published_at).total_seconds(),
                        "verification_latency_seconds": (event.verified_at - event.received_at).total_seconds()}
            if move < self.min_move_bps:
                decisions.append(reject("market_confirmation_missing", asset, **evidence))
            elif remaining <= costs:
                decisions.append(reject("move_already_happened_or_costs_dominate", asset, **evidence))
            else:
                signal = Signal(event_id=event.event_id, strategy=self.name, asset=asset,
                    direction=extraction.direction, decided_at=at, exit_after_seconds=self.hold_seconds,
                    reference_mid=q.mid, event_class=event.event_type, rationale=extraction.mechanism,
                    expected_remaining_bps=remaining)
                decisions.append(Decision(event_id=event.event_id, strategy=self.name, decided_at=at,
                    accepted=True, reason="eligible_hypothesis", asset=asset, signal=signal, evidence=evidence))
        return decisions or [reject("no_mapped_assets")]
