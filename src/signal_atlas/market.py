from datetime import timedelta
import exchange_calendars as xcals
import pandas as pd
from signal_atlas.domain import Quote


class MarketBook:
    def __init__(self):
        self.quotes: dict[str, list[Quote]] = {}
        self.calendars = {}

    def add(self, quote):
        self.quotes.setdefault(quote.asset, []).append(quote)

    def asof(self, asset, at):
        eligible = [q for q in self.quotes.get(asset, []) if q.timestamp <= at and q.received_at <= at]
        return max(eligible, key=lambda q: (q.timestamp, q.received_at)) if eligible else None

    def before_publication(self, asset, at):
        eligible = [q for q in self.quotes.get(asset, []) if q.timestamp < at and q.received_at <= at]
        return max(eligible, key=lambda q: q.timestamp) if eligible else None

    def market_open(self, q, at):
        if q.market == "24/7":
            return True
        try:
            if q.market not in self.calendars:
                self.calendars[q.market] = xcals.get_calendar(q.market)
            return bool(self.calendars[q.market].is_open_on_minute(pd.Timestamp(at).floor("min")))
        except (ValueError, KeyError):
            return False

    def reject(self, q, at, config):
        if q is None:
            return "no_point_in_time_quote"
        if (at - q.timestamp).total_seconds() > config.max_quote_age_seconds or (at - q.received_at).total_seconds() > config.max_quote_age_seconds:
            return "stale_quote"
        if q.currency != "USD":
            return "unsupported_currency"
        if q.halted is not False:
            return "halted_or_status_unknown"
        if not self.market_open(q, at):
            return "market_closed_or_calendar_unknown"
        if q.spread_bps > config.max_spread_bps:
            return "spread_too_wide"
        if min(q.bid_size, q.ask_size) <= 0:
            return "no_displayed_liquidity"
        if q.trade_volume is None or q.trade_volume < config.min_trade_volume:
            return "volume_unknown_or_low"
        return None
