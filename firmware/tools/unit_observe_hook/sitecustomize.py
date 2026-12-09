"""Start observing this process's reads when a verification asks for it, then hand on to any other sitecustomize.

Python imports a module of this name at start-up from the first folder on its
import path that holds one. A verification that observes the units it runs puts
this folder first on PYTHONPATH (unit_observe.observed_environment), and this
asks unit_observe whether this process is one to observe: a unit whose runner
named its log, or a script a task started. Every process this one starts is told
it is not, so the reads made inside a tool a unit starts are never taken as the
unit's own. Without that request it does nothing. A sitecustomize this folder
shadows, such as a distribution's own, is then loaded as it would have been.
"""

import importlib.machinery
import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))


def _observe():
    tools = os.path.dirname(_HERE)
    sys.path.insert(0, tools)
    try:
        import unit_observe
    finally:
        if sys.path and sys.path[0] == tools:
            del sys.path[0]
    unit_observe.start_if_asked()


def _next_sitecustomize():
    others = [folder for folder in sys.path if os.path.abspath(folder or ".") != _HERE]
    spec = importlib.machinery.PathFinder.find_spec("sitecustomize", others)
    if spec is not None and spec.origin and os.path.dirname(os.path.abspath(spec.origin)) != _HERE:
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)


_observe()
_next_sitecustomize()
