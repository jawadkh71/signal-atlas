from signal_atlas.strategies.base import Strategy


class Reaction(Strategy):
    name = "reaction"
    delay_seconds = 60
    max_age_seconds = 300
    hold_seconds = 180
    min_move_bps = 0
