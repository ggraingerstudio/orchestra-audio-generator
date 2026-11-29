"""python -m pytest tests  (or: python tests/test_render.py)"""
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import render  # noqa: E402


def cue(recipe, params=None):
    return dict(id='x', generator=dict(recipe=recipe, params=params or {}), wet=0.2, reverb='room')


def test_take_depends_only_on_its_seed():
    c = cue('trailer.pencil')  # pure noise: the case the shared generator used to break
    t = dict(id='a', variant=0, seed=11)
    first = render.render_take(c, t)
    render.render_take(cue('trailer.click'), dict(id='b', variant=1, seed=99))  # advance everything in between
    assert np.array_equal(first, render.render_take(c, t))
    assert not np.array_equal(first, render.render_take(c, dict(t, seed=12)))


def test_take_cache_reuses_and_rekeys():
    with tempfile.TemporaryDirectory() as d:
        c, t = cue('trailer.click'), dict(id='a', variant=0, seed=1)
        y = render.take_audio(d, c, t)
        files = list(Path(d, 'takes', 'x').glob('*.wav'))
        assert len(files) == 1 and np.allclose(y, render.take_audio(d, c, t))
        render.take_audio(d, cue('trailer.pop', dict(pitch=1.3)), t)  # new params, new file
        assert len(list(Path(d, 'takes', 'x').glob('*.wav'))) == 2


if __name__ == '__main__':
    test_take_depends_only_on_its_seed()
    test_take_cache_reuses_and_rekeys()
    print('ok')
