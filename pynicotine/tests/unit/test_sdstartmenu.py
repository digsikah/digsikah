# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys

from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdstartmenu
from pynicotine.config import config


class StartMenuTest(TestCase):

    def update(self, link_exists=False, common_exists=False, is_ours=False, target=None, is_portable=True):
        """What is written, and whether it's remembered as ours."""

        written = []

        with TemporaryDirectory() as folder_path:
            link_path, common_path = os.path.join(folder_path, "user.lnk"), os.path.join(folder_path, "common.lnk")

            for path, exists in ((link_path, link_exists), (common_path, common_exists)):
                if exists:
                    with open(path, "wb"):
                        pass

            with patch.dict(config.sections["souldigger"], {"start_menu_added": is_ours}), \
                    patch.object(sdstartmenu, "is_available", lambda: is_portable), \
                    patch.object(sdstartmenu, "get_link_path", lambda folder_id=sdstartmenu.FOLDER_PROGRAMS:
                                 link_path if folder_id == sdstartmenu.FOLDER_PROGRAMS else common_path), \
                    patch.object(sdstartmenu, "read_target", lambda _path: target), \
                    patch.object(sdstartmenu, "write_link", lambda _path, program: written.append(program)):
                sdstartmenu.update()
                return written, config.sections["souldigger"]["start_menu_added"]

    def test_when_it_is_added(self):

        here = [sys.executable]
        self.assertEqual(self.update(), (here, True))

        # Deleted by the user: it doesn't come back
        self.assertEqual(self.update(is_ours=True), ([], True))

        # The folder was moved
        self.assertEqual(self.update(link_exists=True, is_ours=True, target="/old/Digsikah.exe"), (here, True))
        self.assertEqual(self.update(link_exists=True, is_ours=True, target=sys.executable), ([], True))

        # The ones of an installed Digsikah, and an installed Digsikah itself
        self.assertEqual(self.update(link_exists=True, target="/installed/Digsikah.exe"), ([], False))
        self.assertEqual(self.update(common_exists=True), ([], False))
        self.assertEqual(self.update(is_portable=False), ([], False))

    @skipUnless(sys.platform == "win32", "Only Windows has it")
    def test_windows_takes_the_entry(self):

        with TemporaryDirectory() as folder_path:
            link_path = os.path.join(folder_path, "Digsikah.lnk")
            sdstartmenu.write_link(link_path, sys.executable)
            target = sdstartmenu.read_target(link_path)

        self.assertEqual(os.path.basename(target).lower(), os.path.basename(sys.executable).lower())
        self.assertTrue(sdstartmenu.get_link_path().endswith("Digsikah.lnk"))
