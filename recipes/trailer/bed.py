"""The trailer's music bed (music2: analog-style instruments and the tape chain)."""
import numpy as np
from core import dsp
from recipes import recipe
from . import music2


@recipe('trailer.music2', 'The trailer music bed, timed to the trailer cut.', suggest=False)
def music_bed(variant=0):
    # music2.py ran in a fresh process: the shared noise generator at seed 7 and rng2 at 42
    dsp.reseed(7)
    music2.rng2 = np.random.default_rng(42)
    m = music2.build()
    return m / np.max(np.abs(m)) * 0.9
