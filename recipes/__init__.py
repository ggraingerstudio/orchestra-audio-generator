"""Recipe registry. A recipe is f(variant, **params) -> mono or stereo float array at core.dsp.SR.

Each recipe carries a one-line `about` (what it sounds like, what it is for) and its parameters
with their defaults, read from the function. `suggest=False` keeps a recipe out of the catalog
the cue suggester sees (for recipes tied to one project, such as the trailer's hum).
"""
import importlib
import inspect

RECIPES = {}
META = {}
PACKS = ['trailer']


def recipe(name, about='', suggest=True):
    def deco(f):
        RECIPES[name] = f
        params = {k: p.default for k, p in inspect.signature(f).parameters.items()
                  if k != 'variant' and p.default is not inspect.Parameter.empty}
        META[name] = dict(about=about, suggest=suggest, params=params)
        return f
    return deco


def get(name):
    if name not in RECIPES:
        importlib.import_module('recipes.' + name.split('.')[0])  # 'trailer.click' loads recipes.trailer
    return RECIPES[name]


def catalog():
    """Every suggestable recipe: {name: {about, params}}."""
    for p in PACKS:
        importlib.import_module('recipes.' + p)
    return {k: dict(about=m['about'], params=m['params']) for k, m in sorted(META.items()) if m['suggest']}
