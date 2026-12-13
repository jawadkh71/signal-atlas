from signal_atlas.strategies.base import Strategy


class Repricing(Strategy):
    name = "repricing"
    delay_seconds = 1800
    max_age_seconds = 172800
    hold_seconds = 259200
    min_move_bps = 0
