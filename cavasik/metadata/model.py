"""Metadata model for CavasikPlus.

Defines a simple, serializable container for media metadata obtained from a provider.
This module is intentionally small and dependency-free so the formatter and renderer
can import it without pulling in DBus or async deps.
"""
from dataclasses import dataclass, field
from typing import Optional, Dict, Any


@dataclass
class MediaMetadata:
    title: Optional[str] = None
    artist: Optional[str] = None  # many MPRIS players provide artist as a list
    album: Optional[str] = None
    player: Optional[str] = None
    playing: Optional[bool] = None
    position_ms: Optional[int] = None
    duration_ms: Optional[int] = None
    extras: Dict[str, Any] = field(default_factory=dict)

    def artist_as_string(self) -> Optional[str]:
        """Return artist as a comma-joined string if it is a list/tuple or the raw value."""
        if self.artist is None:
            return None
        if isinstance(self.artist, (list, tuple)):
            return ", ".join(str(a) for a in self.artist)
        return str(self.artist)
