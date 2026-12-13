from signal_atlas.strategies.reaction import Reaction
from signal_atlas.strategies.momentum import Momentum
from signal_atlas.strategies.repricing import Repricing
from signal_atlas.strategies.fomc import FomcMomentum

STRATEGIES = (Reaction(), Momentum(), Repricing())
REGISTRY = {s.name: s for s in (*STRATEGIES, FomcMomentum())}
