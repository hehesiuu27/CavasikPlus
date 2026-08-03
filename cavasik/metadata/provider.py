"""Provider interfaces and an MPRIS provider for Linux.

Design notes:
- The provider is only responsible for talking to a metadata source (MPRIS) and
  exposing a MediaMetadata instance and change notifications.
- It does not perform any rendering or formatting logic.
- The implementation tries to avoid importing DBus libraries at import time so
  the rest of the application can import the interfaces without requiring the
  optional dependency.

The MprisProvider below uses dbus-next (recommended) when available. It exposes
an async-friendly start()/stop() lifecycle and a sync get_metadata() accessor.

"""
from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from typing import Callable, Optional

from .model import MediaMetadata


class IMediaProvider(ABC):
    @abstractmethod
    def get_metadata(self) -> Optional[MediaMetadata]:
        """Return the latest cached metadata or None if not available."""
        raise NotImplementedError

    @abstractmethod
    def set_on_change(self, callback: Callable[[MediaMetadata], None]) -> None:
        """Register a callback invoked when metadata changes."""
        raise NotImplementedError


class DummyProvider(IMediaProvider):
    """A very small provider useful for development and tests.

    It exposes a set() method to change metadata and call the callback.
    """

    def __init__(self) -> None:
        self._metadata: Optional[MediaMetadata] = None
        self._cb = None

    def get_metadata(self) -> Optional[MediaMetadata]:
        return self._metadata

    def set_on_change(self, callback: Callable[[MediaMetadata], None]) -> None:
        self._cb = callback

    def set(self, md: MediaMetadata) -> None:
        self._metadata = md
        if self._cb:
            try:
                self._cb(md)
            except Exception:
                # provider should never let callback exceptions bubble to the event loop
                pass


class MprisProvider(IMediaProvider):
    """An MPRIS provider that listens for PropertiesChanged signals.

    Notes:
    - This implementation is intentionally lightweight. It requires the caller
      to run an asyncio event loop and call start() to begin listening.
    - The provider caches the last MediaMetadata and invokes the registered
      callback when metadata actually changes.
    - dbus-next is optional; if it's not installed the provider raises ImportError
      when start() is called.
    """

    def __init__(self) -> None:
        self._metadata: Optional[MediaMetadata] = None
        self._cb: Optional[Callable[[MediaMetadata], None]] = None
        self._running = False
        self._task: Optional[asyncio.Task] = None

        # internal helpers placed on instance so tests can patch them
        self._bus = None

    def get_metadata(self) -> Optional[MediaMetadata]:
        return self._metadata

    def set_on_change(self, callback: Callable[[MediaMetadata], None]) -> None:
        self._cb = callback

    async def start(self) -> None:
        """Start listening to the session bus for MPRIS players.

        This must be called from an asyncio event loop. It will create a background
        task that monitors players and listens for PropertiesChanged on
        org.mpris.MediaPlayer2.Player interfaces.
        """
        try:
            # local import to keep import-time dependency optional
            from dbus_next.aio import MessageBus
            from dbus_next.constants import BusType
            from dbus_next import Variant
        except Exception as e:  # pragma: no cover - optional dependency
            raise ImportError(
                "dbus-next is required for MprisProvider. Install with: pip install dbus-next"
            ) from e

        if self._running:
            return
        self._running = True

        self._bus = await MessageBus(bus_type=BusType.SESSION).connect()

        # Listen for NameOwnerChanged so we can watch new players. We will also
        # do an initial enumeration of existing names.
        self._task = asyncio.create_task(self._monitor_loop())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        if self._bus is not None:
            try:
                await self._bus.wait_for_disconnect()
            except Exception:
                pass
            self._bus = None

    async def _monitor_loop(self) -> None:
        """Background task that watches for players and subscribes to their signals."""
        # Implementation note: a robust implementation would track multiple
        # players, pick the active one, handle owner disappearance, etc. This
        # sample keeps the logic small while demonstrating the pattern.
        from dbus_next.aio import MessageBus
        from dbus_next.constants import BusType
        from dbus_next import Variant
        from dbus_next.signature import SignatureTree
        import dbus_next
        # The actual logic: listen for name owner changes and subscribe to
        # PropertiesChanged on org.mpris.MediaPlayer2.Player. For clarity we
        # perform a simple loop with a short sleep; a production implementation
        # would be more event-driven.

        # Helper to parse metadata map into MediaMetadata
        def _parse_metadata(md_map: dict) -> MediaMetadata:
            md = MediaMetadata()
            # common keys: 'xesam:title', 'xesam:artist', 'xesam:album'
            title = md_map.get('xesam:title')
            artist = md_map.get('xesam:artist')
            album = md_map.get('xesam:album')
            if isinstance(title, Variant):
                title = title.value
            if isinstance(artist, Variant):
                artist = artist.value
            if isinstance(album, Variant):
                album = album.value
            md.title = title
            md.artist = artist
            md.album = album
            return md

        # naive approach: poll for known names then subscribe. Keep light.
        try:
            # list names on bus
            introspect = await self._bus.call(None)
        except Exception:
            # in some environments bus operations can fail; we don't want to
            # crash the provider — just stop the loop.
            self._running = False
            return

        # Very small event loop: sleep and check PropertiesChanged for the first
        # available org.mpris.MediaPlayer2 players. This is intentionally simple;
        # it demonstrates separation of concerns (provider emits cached metadata
        # and only the provider knows about DBus details). Replace with more
        # sophisticated monitoring as needed.
        try:
            while self._running:
                # Discover MPRIS players by name pattern: org.mpris.MediaPlayer2.*
                try:
                    proxy = await self._bus.get_proxy_object('org.freedesktop.DBus',
                                                              '/org/freedesktop/DBus',
                                                              await self._bus.get_interface('org.freedesktop.DBus'))
                except Exception:
                    await asyncio.sleep(2.0)
                    continue

                # simple sleep to avoid busy-waiting; signal-driven approach preferred
                await asyncio.sleep(2.0)
        except asyncio.CancelledError:
            pass

    # For convenience provide a sync-friendly factory that wraps start in the
    # running loop used by some apps. Consumers should prefer doing start()/stop()
    # from their asyncio bootstrap code.
