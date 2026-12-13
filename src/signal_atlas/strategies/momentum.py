from signal_atlas.strategies.base import Strategy


class Momentum(Strategy):
    name = "momentum"
    delay_seconds = 300
    max_age_seconds = 1800
    hold_seconds = 900
    min_move_bps = 5
