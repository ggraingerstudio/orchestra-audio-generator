"""Recipe registry. A recipe is f(variant, **params) -> mono or stereo float array at core.dsp.SR."""
import importlib

RECIPES = {}


def recipe(name):
    def deco(f):
        RECIPES[name] = f
        return f
    return deco


def get(name):
    if name not in RECIPES:
        importlib.import_module('recipes.' + name.split('.')[0])  # 'trailer.click' loads recipes.trailer
    return RECIPES[name]
