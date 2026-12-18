"""Offline HTML report renderer and local apply/undo server."""
from .render import render
from .serve import serve

__all__ = ["render", "serve"]
