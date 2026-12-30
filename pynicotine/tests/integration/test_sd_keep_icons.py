# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "Widgets need a display")
class KeepIconsTest(TestCase):

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")

        from gi.repository import Gdk
        from gi.repository import Gtk

        from pynicotine.gtkgui.application import GTK_GUI_FOLDER_PATH

        self.icon_theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        self.icon_theme.add_search_path(os.path.join(GTK_GUI_FOLDER_PATH, "icons"))

    def test_nobody_frees_the_icons_we_hold(self):
        """GTK closes the program if it frees an icon while a window asks for it."""

        import pynicotine

        from gi.repository import Gio
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets import sdkeepicons

        self.addCleanup(sdkeepicons._kept.clear)  # pylint: disable=protected-access
        sdkeepicons.keep_icons(self.icon_theme, pynicotine.__application_id__, ui_scale=1.25)
        kept = set(sdkeepicons._kept)  # pylint: disable=protected-access
        direction = Gtk.Widget.get_default_direction()

        # As a window asks for it
        for size in (16, 24, 32, 48, 64, 128):
            self.assertIn(
                self.icon_theme.lookup_icon(pynicotine.__application_id__, None, size, 1, direction, 0), kept)

        # As an image does, at 100 % and at 125 %
        for size in (12, 15, 16, 20, 25):
            icon = Gio.ThemedIcon.new("sd-folder-symbolic")
            self.assertIn(self.icon_theme.lookup_by_gicon(icon, size, 1, direction, 0), kept)

    def test_our_data_is_not_a_folder_of_icons(self):
        """GTK reads all icons again when one of their folders changes, and that one changes all the time."""

        from pynicotine.config import config
        from pynicotine.gtkgui.widgets import theme

        for icon_theme_path, is_there in (("", False), (os.path.join(os.sep, "my-icons"), True)):
            with (patch.object(theme, "ICON_THEME") as icon_theme, patch.object(theme, "load_custom_icons"),
                  patch.object(theme, "_keep_icons"),
                  patch.dict(config.sections, {"ui": {"icontheme": icon_theme_path}}),
                  patch.object(config, "data_folder_path", os.path.join(os.sep, "data"))):
                theme.load_icons()

            paths = [call.args[0] for call in icon_theme.add_search_path.call_args_list]
            self.assertEqual(os.path.join(os.sep, "data") in paths, is_there)
            self.assertEqual(len(paths), 2 + is_there)
