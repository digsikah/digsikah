# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.config import config


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class WindowSizeTest(TestCase):
    """The size of the window saved for when it isn't maximized."""

    def setUp(self):
        from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

        if mainwindow.GTK_API_VERSION < 4:
            self.skipTest("GTK 4 only")

        self.mainwindow = mainwindow

    def _repair(self, size, monitor_sizes):

        monitors = []

        for width, height in monitor_sizes:
            monitor = Mock()
            monitor.get_geometry.return_value = Mock(width=width, height=height)
            monitors.append(monitor)

        with patch.dict(config.sections["ui"], {"width": size[0], "height": size[1]}), \
                patch.object(self.mainwindow, "get_ui_scale", return_value=1.25), \
                patch.object(self.mainwindow.Gdk.Display, "get_default") as get_default:
            get_default.return_value.get_monitors.return_value = monitors
            self.mainwindow.MainWindow._repair_window_size()  # pylint: disable=protected-access

            return config.sections["ui"]["width"], config.sections["ui"]["height"]

    def test_size_of_the_whole_screen(self):
        """The size of the maximized window (the screen without the taskbar), saved as the normal one, is replaced."""

        self.assertEqual(self._repair((2560, 1380), [(2560, 1440)]), (1375, 900))

    def test_other_sizes_are_kept(self):

        for size, monitor_sizes in (((1375, 900), [(2560, 1440)]),
                                    ((1290, 1380), [(2560, 1440)]),
                                    ((2560, 900), [(2560, 1440)]),
                                    ((1920, 1040), [(1920, 1080), (2560, 1440)]),
                                    ((2560, 1380), [])):
            with self.subTest(size=size, monitors=monitor_sizes):
                self.assertEqual(self._repair(size, monitor_sizes), size)

    def test_saves_the_size_from_before_maximizing(self):
        """While it's being minimized or maximized, the window may say it isn't maximized and still fill the screen."""

        window = Mock()
        window.is_maximized.return_value = False
        window.get_width.return_value = 2560
        window.get_height.return_value = 1380
        window.get_position.return_value = None
        window.widget.get_default_size.return_value = (1400, 950)

        with patch.dict(config.sections["ui"], {"width": 0, "height": 0, "maximized": True}):
            self.mainwindow.MainWindow.save_window_state(window)
            self.assertEqual((config.sections["ui"]["width"], config.sections["ui"]["height"]), (1400, 950))
