# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.config import Config


class OldFolderTest(TestCase):
    """D-701: the data folder of Souldigger (the old name) becomes Digsikah's, without losing anything."""

    def setUp(self):
        self.temp_path = tempfile.mkdtemp()
        self.old_path = os.path.join(self.temp_path, "Souldigger")
        self.new_path = os.path.join(self.temp_path, "Digsikah")

    def tearDown(self):
        shutil.rmtree(self.temp_path)

    def test_moves_everything_and_fixes_saved_paths(self):

        os.makedirs(os.path.join(self.old_path, "config"))

        with open(os.path.join(self.old_path, "config", "config"), "w", encoding="utf-8") as file_handle:
            file_handle.write(f"[transfers]\nincompletedir = {os.path.join(self.old_path, 'incomplete')}\n")

        with open(os.path.join(self.old_path, "souldigger.db"), "wb") as file_handle:
            file_handle.write(b"database")

        self.assertTrue(Config.move_old_folder(self.old_path, self.new_path))
        self.assertFalse(os.path.exists(self.old_path))

        with open(os.path.join(self.new_path, "souldigger.db"), "rb") as file_handle:
            self.assertEqual(file_handle.read(), b"database")

        with open(os.path.join(self.new_path, "config", "config"), encoding="utf-8") as file_handle:
            self.assertIn(os.path.join(self.new_path, "incomplete"), file_handle.read())

    def test_never_overwrites_a_new_folder(self):

        os.makedirs(self.old_path)
        os.makedirs(self.new_path)

        self.assertFalse(Config.move_old_folder(self.old_path, self.new_path))
        self.assertTrue(os.path.isdir(self.old_path))

    def test_nothing_to_move(self):
        self.assertFalse(Config.move_old_folder(self.old_path, self.new_path))
        self.assertFalse(os.path.exists(self.new_path))
