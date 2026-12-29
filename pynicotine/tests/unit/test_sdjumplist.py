# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys

from unittest import skipUnless
from unittest import TestCase

from pynicotine import sdjumplist


class JumpListTest(TestCase):

    def test_icons(self):
        """One for each taskbar, and Windows can read them."""

        for name in ("quit-white.ico", "quit-black.ico"):
            with open(os.path.join(sdjumplist.ICONS_PATH, name), "rb") as file_handle:
                self.assertEqual(file_handle.read(4), b"\0\0\1\0")

    @skipUnless(sys.platform == "win32", "Only Windows has it")
    def test_windows_takes_the_list(self):

        self.assertTrue(os.path.isfile(sdjumplist.get_icon_path()))
        sdjumplist.set_tasks([("Quit Digsikah", sys.executable, "--quit", sdjumplist.get_icon_path())])
        sdjumplist.delete_tasks()
