Metadata support for CavasikPlus

This folder contains a small, modular implementation to obtain and format
"Now Playing" metadata from MPRIS-compatible Linux players.

Architecture (Provider -> Formatter -> Renderer)
- Provider: talks to MPRIS on DBus, caches MediaMetadata, emits change notifications.
- Formatter: pure transformation MediaMetadata -> List[str] according to a
  configurable layout (see example config below).
- Renderer adapter: small helpers so existing render loop can obtain the
  formatted lines cheaply and schedule redraws when metadata changes.

Integration (suggested)
1. Add optional dependency: dbus-next (only needed if you use the MprisProvider).
   pip install dbus-next

2. Add configuration (example TOML / INI / whatever your project uses):

[metadata]
# enable or disable fetching metadata
enabled = true
# position relative to visualizer: "top" or "bottom"
position = "top"
# number of empty lines (or pixel spacing) between metadata and visualizer
spacing = 1
# layout: list of tokens. Supported tokens: title, artist, album, player, status, custom:<text>
layout = ["title", "artist"]
# optional max length per line
max_length = 80

3. Integration sketch (Python):

from cavasik.metadata.provider import MprisProvider
from cavasik.metadata.formatter import MetadataFormatter
from cavasik.metadata.renderer_adapter import register_provider_callback, get_formatted_lines

provider = MprisProvider()
formatter = MetadataFormatter(layout=["title", "artist"], max_length=80)

# register a callback to schedule redraws
register_provider_callback(provider, formatter, on_update=your_schedule_redraw_function)

# start provider in your application's asyncio bootstrap:
# await provider.start()

# inside your render loop call once per frame (cheap):
# lines = get_formatted_lines(provider, formatter)
# draw those lines above/below the visualizer according to your config

Notes and future work
- The MprisProvider included here is a light skeleton. It demonstrates
  the separation of concerns and how to structure the code. For production use
  you should expand the monitoring logic to pick the active player, handle
  track position/duration, and subscribe to PropertiesChanged signals
  (org.freedesktop.DBus, org.mpris.MediaPlayer2.Player).

- The formatter is intentionally simple and easy to extend. New tokens such
  as elapsed/duration/progress-bar or cover art should be implemented in the
  formatter and/or renderer adapter; renderer code should still accept only
  List[str] or be extended via a separate rendering pathway for richer UI.
