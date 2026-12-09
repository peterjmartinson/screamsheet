"""Syndicated comic strip renderer — backward-compatible wrapper around ComicComponent."""
from __future__ import annotations

from ..components.briefing.comic import ComicComponent, GoComicsComponent

ComicSection = ComicComponent

__all__ = [
    "ComicComponent",
    "GoComicsComponent",
    "ComicSection",
]
