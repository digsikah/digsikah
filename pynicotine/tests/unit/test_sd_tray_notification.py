# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import ctypes

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch

try:
    import gi
    gi.require_version("Gtk", "4.0")
    from pynicotine.gtkgui.widgets.trayicon import Win32Implementation
    HAS_GTK = True

except (ImportError, ValueError):
    HAS_GTK = False


@skipIf(not HAS_GTK, "Needs GTK 4")
class TrayNotificationTest(TestCase):
    """What Digsikah asks of Windows for its notifications, with a pretended Windows."""

    def setUp(self):

        self.sent = []
        tray = self.tray = Win32Implementation.__new__(Win32Implementation)
        tray._h_wnd = 1  # pylint: disable=protected-access
        tray._h_icon = None  # pylint: disable=protected-access
        tray._notify_id = SimpleNamespace(  # pylint: disable=protected-access
            u_flags=tray.NIF_ICON | tray.NIF_INFO, dw_info_flags=0, sz_info="", sz_info_title="")
        tray.is_visible = True

        def notify(_action, data):
            self.sent.append((bool(data.u_flags & tray.NIF_INFO), bool(data.u_flags & tray.NIF_REALTIME),
                              data.sz_info))

        windll = SimpleNamespace(shell32=SimpleNamespace(Shell_NotifyIconW=notify))

        for patcher in (
            patch.object(ctypes, "windll", windll, create=True),
            patch.object(ctypes, "byref", lambda data: data),
            patch("pynicotine.sdsounds.get_pack", return_value="")
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_updating_the_icon_keeps_the_notification(self):

        self.tray.show_notification("Title", "Text")
        self.tray._update_notify_icon()  # pylint: disable=protected-access
        self.assertEqual([has_info for has_info, _is_realtime, _text in self.sent], [True, False])

    def test_an_important_one_waits_its_turn(self):

        self.tray.show_notification("Title", "Text", high_priority=True)
        self.tray.show_notification("Title", "Text")
        self.assertEqual(self.sent, [(True, False, "Text"), (True, True, "Text")])
