# window.py
#
# Copyright (c) 2023, TheWisker
# All rights reserved.
#
# This source code is licensed under the BSD-style license found in the
# LICENSE file in the root directory of this source tree.

from gi.repository import Adw, Gtk, Gio, GObject, GLib

from cavasik.settings import CavasikSettings
from cavasik.drawing_area import CavasikDrawingArea
from cavasik.shortcuts import add_shortcuts

# Metadata modules (Provider -> Formatter -> Renderer adapter)
from cavasik.metadata.formatter import MetadataFormatter
from cavasik.metadata.renderer_adapter import register_provider_callback, get_formatted_lines
from cavasik.metadata.provider import MprisProvider, DummyProvider
from cavasik.metadata.model import MediaMetadata

import threading
import asyncio
import importlib


class CavasikWindow(Adw.ApplicationWindow):
    __gtype_name__ = 'CavasikWindow'

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self.settings = CavasikSettings.new(self.on_settings_changed)
        self.cava_sample = []

        # metadata related members (will be populated in build_ui)
        self._metadata_provider = None
        self._metadata_thread = None
        self.metadata_formatter = None

        self.build_ui()
        add_shortcuts(self, self.settings)
        self.connect('close-request', self.on_close_request)
        self.connect('notify::is-active', self.on_active_state_changed)

    def build_ui(self):
        self.set_title('Cavasik')
        self.set_size_request(170, 170)
        (width, height) = self.settings['size']
        self.set_default_size(width, height)
        if self.settings['maximized']:
            self.maximize()
        self.set_name('cavasik-window')
        self.toggle_sharp_corners()
        self.set_style()
        self.css_provider = Gtk.CssProvider.new()
        self.apply_colors()

        self.overlay = Gtk.Overlay.new()
        self.set_content(self.overlay)

        self.main_box = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        self.main_box.set_hexpand(True)
        self.main_box.set_vexpand(True)
        self.overlay.add_overlay(self.main_box)

        self.header = Adw.HeaderBar.new()
        self.header.add_css_class('flat')
        self.header.set_show_start_title_buttons( \
            self.settings['window-controls'])
        self.header.set_show_end_title_buttons(self.settings['window-controls'])
        self.header.set_title_widget(Gtk.Label.new(''))
        self.main_box.append(self.header)

        # Metadata display area (purely presentational)
        # We create a simple label that will be updated with the formatted lines
        # produced by the MetadataFormatter. The renderer (this UI code) only
        # knows how to draw a list of strings and is not aware of MPRIS details.
        self.metadata_box = Gtk.Box.new(Gtk.Orientation.VERTICAL, 2)
        self.metadata_box.set_hexpand(True)
        self.metadata_box.set_vexpand(False)
        self.metadata_box.set_margin_top(4)
        self.metadata_box.set_margin_bottom(4)
        self.metadata_label = Gtk.Label.new('')
        self.metadata_label.set_xalign(0.0)
        self.metadata_label.set_halign(Gtk.Align.START)
        self.metadata_label.set_valign(Gtk.Align.START)
        # allow simple markup-free multi-line text
        self.metadata_label.set_line_wrap(False)
        self.metadata_box.append(self.metadata_label)
        self.main_box.append(self.metadata_box)

        self.handle = Gtk.WindowHandle.new()
        self.handle.set_hexpand(True)
        self.handle.set_vexpand(True)
        self.main_box.append(self.handle)

        self.bin_spinner = Adw.Bin.new()
        self.bin_spinner.set_hexpand(True)
        self.bin_spinner.set_vexpand(True)
        self.handle.set_child(self.bin_spinner)

        self.spinner = Gtk.Spinner.new()
        self.spinner.set_spinning(True)
        self.spinner.set_size_request(50, -1)
        self.spinner.set_halign(Gtk.Align.CENTER)
        self.spinner.set_margin_bottom(40) # headerbar height
        self.bin_spinner.set_child(self.spinner)

        self.drawing_area = CavasikDrawingArea.new()
        self.drawing_area.spinner = self.spinner
        self.drawing_area.run()
        self.overlay.set_child(self.drawing_area)

        self.menu_button = Gtk.MenuButton.new()
        self.menu_button.set_valign(Gtk.Align.START)
        self.menu_button.set_icon_name('open-menu-symbolic')
        self.header.pack_start(self.menu_button)

        self.menu = Gio.Menu.new()
        self.menu.append(_('Preferences'), 'app.preferences')
        self.menu.append(_('Keyboard Shortcuts'), 'app.shortcuts')
        self.menu.append(_('About'), 'app.about')
        self.menu.append(_('Quit'), 'app.quit')
        self.menu_button.set_menu_model(self.menu)

        # Initialize metadata subsystem
        self._init_metadata_subsystem()

    def _init_metadata_subsystem(self):
        """Create provider/formatter and wire updates into the UI.

        Strategy:
        - If dbus-next is available we use MprisProvider and start its asyncio
          loop in a background thread.
        - Otherwise we fall back to DummyProvider so the UI still works for
          testing and development.
        - register_provider_callback schedules UI updates on the GLib main
          thread via GLib.idle_add so updates are safe.
        """
        # create formatter from default layout (can be made configurable)
        self.metadata_formatter = MetadataFormatter(layout=["title", "artist"], max_length=160)

        # choose provider depending on whether dbus-next is available
        try:
            importlib.import_module('dbus_next.aio')
            use_mpris = True
        except Exception:
            use_mpris = False

        if use_mpris:
            provider = MprisProvider()

            # start provider in background asyncio loop
            def _bg_start():
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    loop.run_until_complete(provider.start())
                except Exception:
                    # if start() fails, fallback to DummyProvider in main thread
                    return
                loop.run_forever()

            t = threading.Thread(target=_bg_start, daemon=True)
            t.start()
            self._metadata_thread = t
            self._metadata_provider = provider
        else:
            # fallback for environments without dbus-next (developer/test)
            provider = DummyProvider()
            provider.set(MediaMetadata(title="Cavasik", artist=["Ready"]))
            self._metadata_provider = provider

        # register a callback that schedules UI updates on the main loop
        def _schedule_ui_update():
            # This runs in provider thread/context; schedule the actual UI update
            # on GLib main loop.
            lines = get_formatted_lines(self._metadata_provider, self.metadata_formatter)
            text = "\n".join([l for l in lines if l])
            GLib.idle_add(self.metadata_label.set_text, text)

        # register_provider_callback will wrap the provider.set_on_change and
        # call _schedule_ui_update() whenever metadata changes.
        register_provider_callback(self._metadata_provider, self.metadata_formatter, _schedule_ui_update)

        # set initial text from cached metadata (cheap)
        _schedule_ui_update()

    def set_style(self):
        if self.settings['widgets-style'] == 'light':
            Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        else:
            Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)

    def toggle_sharp_corners(self):
        if self.settings['sharp-corners']:
            self.add_css_class('sharp-corners')
        else:
            self.remove_css_class('sharp-corners')

    def apply_colors(self):
        try:
            color_profile = self.settings['color-profiles'][ \
                self.settings['active-color-profile']]
            colors = color_profile[2]
        except:
            colors = []
        if len(colors) == 0:
            self.get_style_context().remove_provider(self.css_provider)
        elif len(colors) == 1:
            self.css_data = '''#cavasik-window {
                background-color: rgba(%d, %d, %d, %f);
            }''' % colors[0]
            self.css_provider.load_from_data(self.css_data, -1)
            self.get_style_context().add_provider(self.css_provider, \
                Gtk.STYLE_PROVIDER_PRIORITY_USER)
        elif len(colors) > 1:
            self.css_data = '''#cavasik-window {
                background: linear-gradient(to bottom, '''
            for c in colors:
                self.css_data += 'rgba(%d, %d, %d, %f), ' % c
            self.css_data = self.css_data[:-2]
            self.css_data += ');}'
            self.css_provider.load_from_data(self.css_data, -1)
            self.get_style_context().add_provider(self.css_provider, \
                Gtk.STYLE_PROVIDER_PRIORITY_USER)

    def on_settings_changed(self):
        if self.settings['borderless-window']:
            self.add_css_class('borderless-window')
        elif self.has_css_class('borderless-window'):
            self.remove_css_class('borderless-window')
        self.header.set_show_start_title_buttons( \
            self.settings['window-controls'])
        self.header.set_show_end_title_buttons( \
            self.settings['window-controls'])
        self.toggle_sharp_corners()
        self.set_style()
        self.apply_colors()
        try:
            self.on_active_state_changed()
        except:
            pass

    def on_close_request(self, obj):
        (width, height) = self.get_default_size()
        self.settings['size'] = (width, height)
        self.settings['maximized'] = self.is_maximized()
        if hasattr(self.get_application(), 'pref_win'):
            self.get_application().pref_win.close()
        # Note: provider stop is not strictly required on process exit; if you
        # want a clean shutdown implement an asyncio-safe stop that posts to the
        # provider loop and join the thread. For now we keep it simple.

    def hide_header(self):
        if not self.is_active():
            self.header.set_show_start_title_buttons(False)
            self.header.set_show_end_title_buttons(False)
            self.menu_button.set_visible(False)
        return False # we don't need to restart the function

    def on_active_state_changed(self, *args):
        if self.settings['autohide-header'] and not self.is_active():
            # The window becomes inactive for a moment when
            # the menu button is pressed, making it impossible
            # to open the menu, so the delay is required
            GObject.timeout_add(100, self.hide_header)
        else:
            self.header.set_show_start_title_buttons( \
                self.settings['window-controls'])
            self.header.set_show_end_title_buttons( \
                self.settings['window-controls'])
            self.menu_button.set_visible(True)
