# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch

import gi

from pynicotine.config import config

try:
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    HAS_DISPLAY = Gtk.init_check()

except (ImportError, ValueError):
    HAS_DISPLAY = False


@skipIf(not HAS_DISPLAY or os.environ.get("GDK_BACKEND") == "broadway", "Needs GTK 4 and a display")
class AnimationsTest(TestCase):
    """Settings › Appearance › Animations: off stops everything, and on never overrules Windows."""

    def setUp(self):

        from pynicotine.gtkgui.widgets import sdaccess

        self.sdaccess = sdaccess
        self.settings = Gtk.Settings.get_default()
        self.off_in_windows = False

        for patcher in (
            patch.dict(config.sections["ui"], {"sd_animations": True}),
            patch.dict(sdaccess._state, {"reduced_motion": None}),  # pylint: disable=protected-access
            patch.object(sdaccess, "_read_reduced_motion", lambda: self.off_in_windows),
            patch.object(sdaccess, "get_high_contrast_colors", lambda: None)
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.addCleanup(self.settings.set_property, "gtk-enable-animations",
                        self.settings.props.gtk_enable_animations)

    def is_animated(self, setting):

        from pynicotine.gtkgui.sdlayout import animations_enabled

        config.sections["ui"]["sd_animations"] = setting
        self.sdaccess.refresh()

        self.assertEqual(animations_enabled(), self.settings.props.gtk_enable_animations)
        return animations_enabled()

    def test_applies_right_away(self):
        self.assertTrue(self.is_animated(True))
        self.assertFalse(self.is_animated(False))
        self.assertTrue(self.is_animated(True))

    def test_off_in_windows_stays_off(self):
        self.off_in_windows = True
        self.assertFalse(self.is_animated(True))
        self.assertFalse(self.is_animated(False))
