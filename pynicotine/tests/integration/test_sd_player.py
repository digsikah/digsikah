# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class PlayerTest(TestCase):

    def test_the_songs_bar_does_not_depend_on_the_title(self):
        """Whatever the title, the bar starts at the same point and is as long, and the title keeps at least the width
        it had. On a wide window the title gets more room."""

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import GLib  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import TITLE_NARROW_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import TITLE_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import TitleRow  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        scale = get_ui_scale()

        for window_width, title_width in ((700, TITLE_NARROW_WIDTH), (1500, TITLE_WIDTH)):
            places = set()

            for title in ("Time", "A very long title of a symphony with all its movements, " * 4):
                with self.subTest(window_width=window_width, title=title[:10]):
                    label = Gtk.Label(label=title, xalign=0, ellipsize=3, max_width_chars=1)
                    song_bar = Gtk.Scale(hexpand=True, draw_value=False)
                    window = Gtk.Window(default_width=int(window_width * scale), default_height=100,
                                        child=TitleRow(label, song_bar))
                    window.present()
                    done = []
                    GLib.timeout_add(250, done.append, True)

                    while not done:
                        GLib.MainContext.default().iteration(True)

                    _is_ok, bounds = song_bar.compute_bounds(window.get_child())
                    places.add((bounds.get_x(), bounds.get_width()))
                    self.assertEqual(label.get_width(), int(title_width * scale))
                    self.assertGreater(bounds.get_width(), 0)
                    window.destroy()

            self.assertEqual(len(places), 1)

    def test_the_player_goes_under_a_page_that_covers_the_sections(self):
        """A song started from "My collection" can be paused there: the player isn't left under the page."""

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import MiniPlayer  # pylint: disable=import-outside-toplevel

        section_box, status_bar, overlay_box = Gtk.Box(), Gtk.Box(), Gtk.Box()
        content = Gtk.Box()
        section_box.append(content)
        section_box.append(status_bar)
        player = MiniPlayer.__new__(MiniPlayer)
        player.player_bar = Gtk.Box()
        player._status_bar = status_bar  # pylint: disable=protected-access

        player.place(None)
        self.assertEqual(content.get_next_sibling(), player.player_bar)

        player.place(overlay_box, has_page_margin=True)
        self.assertEqual(player.player_bar.get_parent(), overlay_box)
        self.assertTrue(player.player_bar.has_css_class("sd-player-under-margin"))

        player.place(overlay_box)
        self.assertTrue(player.player_bar.has_css_class("sd-player-under-page"))
        self.assertFalse(player.player_bar.has_css_class("sd-player-under-margin"))

        player.place(None)
        self.assertEqual(player.player_bar.get_next_sibling(), status_bar)
        self.assertFalse(player.player_bar.has_css_class("sd-player-under-page"))
