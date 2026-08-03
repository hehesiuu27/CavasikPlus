"""Renderer adapter helpers.

This module provides small, renderer-agnostic helpers to bridge the formatted
lines produced by MetadataFormatter and whatever drawing code the visualizer
uses.

Important: The renderer should only ever depend on a List[str] input. This
adapter exists to make integration easier but does not embed any rendering
logic itself.
"""
from typing import Callable, List, Optional
from .model import MediaMetadata
from .formatter import MetadataFormatter
from .provider import IMediaProvider


def get_formatted_lines(provider: IMediaProvider, formatter: MetadataFormatter) -> List[str]:
    """Return the formatted lines using the provider's cached metadata.

    This is intentionally synchronous and cheap (no DBus calls or heavy work).
    Call this once per render-frame; the provider must ensure get_metadata() is
    cheap and cached.
    """
    md = provider.get_metadata()
    return formatter.format(md)


def register_provider_callback(provider: IMediaProvider, formatter: MetadataFormatter, on_update: Callable[[], None]) -> None:
    """Register a callback on the provider so that when metadata changes the
    application can schedule a redraw.

    The on_update callback should be a zero-argument function that schedules a
    repaint on the render thread (for example by setting a flag the render
    loop checks). Provider callbacks can be invoked from other threads or
    asyncio tasks so the application should ensure thread-safety where
    necessary.
    """

    def _cb(md: MediaMetadata) -> None:
        # formatter isn't used here; we only notify that data changed. The
        # render loop should call get_formatted_lines() when it redraws.
        try:
            on_update()
        except Exception:
            # never let provider callbacks raise into the provider implementation
            pass

    provider.set_on_change(_cb)
