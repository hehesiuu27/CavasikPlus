"""Formatter for MediaMetadata.

The formatter is a pure transformation from MediaMetadata -> List[str]. It is
configuration-driven and intentionally ignorant of rendering details. This
keeps the renderer simple: it only renders lists of strings.

Design notes:
- The layout is a list of tokens. Each token maps to either a metadata field
  (title, artist, album, player, elapsed, duration, status) or a literal
  custom text (custom:... or text:...).
- The formatter should be easy to extend with new tokens without changing
  renderer code.
"""
from __future__ import annotations

from typing import List, Optional
from .model import MediaMetadata


class MetadataFormatter:
    def __init__(self, layout: List[str], max_length: Optional[int] = None):
        """Create a formatter.

        layout: list of tokens, e.g. ["title", "artist"] or ["player", "title"]
        max_length: optional truncation length per line (adds ellipsis if truncated)
        """
        self.layout = layout
        self.max_length = max_length

    def format(self, md: Optional[MediaMetadata]) -> List[str]:
        if md is None:
            return []
        lines: List[str] = []
        for token in self.layout:
            tok = token.strip()
            if not tok:
                continue
            if tok == "title":
                lines.append(md.title or "")
            elif tok == "artist":
                lines.append(md.artist_as_string() or "")
            elif tok == "album":
                lines.append(md.album or "")
            elif tok == "player":
                lines.append(md.player or "")
            elif tok == "status":
                lines.append("Playing" if md.playing else "Paused" if md.playing is not None else "")
            elif tok.startswith("custom:") or tok.startswith("text:"):
                # custom:some literal text
                parts = tok.split(":", 1)
                lines.append(parts[1] if len(parts) > 1 else "")
            else:
                # Unknown token: treat as literal text. This makes the layout
                # flexible and future-proof without crashing the renderer.
                lines.append(tok)

        if self.max_length:
            out: List[str] = []
            for s in lines:
                if s is None:
                    s = ""
                if len(s) > self.max_length:
                    out.append(s[: self.max_length - 1] + "…")
                else:
                    out.append(s)
            lines = out
        return lines
