# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine import utils
from pynicotine.utils import write_file_and_backup


class SavedFilesTest(TestCase):

    def setUp(self):

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "list.json")

    def save(self, text):
        """Whether the disk was written to."""

        with patch.object(utils.os, "fsync", wraps=os.fsync) as fsync:
            write_file_and_backup(self.path, lambda file_handle: file_handle.write(text))
            return fsync.called

    def read(self, path):
        with open(path, encoding="utf-8") as file_handle:
            return file_handle.read()

    def test_the_same_isnt_written_again(self):

        self.assertTrue(self.save("à 1\n"))
        self.assertFalse(self.save("à 1\n"))
        self.assertFalse(os.path.exists(f"{self.path}.old"))

        self.assertTrue(self.save("2"))
        self.assertFalse(self.save("2"))
        self.assertEqual(self.read(self.path), "2")
        self.assertEqual(self.read(f"{self.path}.old"), "à 1\n")

    def test_it_is_written_if_the_file_changed(self):
        """Deleted, or restored from a copy."""

        self.save("1")
        os.remove(self.path)
        self.assertTrue(self.save("1"))

        with open(self.path, "w", encoding="utf-8") as file_handle:
            file_handle.write("another")

        self.assertTrue(self.save("1"))
        self.assertEqual(self.read(self.path), "1")

    def test_an_error_leaves_the_file_as_it_was(self):

        self.save("1")

        def fail(file_handle):
            file_handle.write("half")
            raise ValueError

        write_file_and_backup(self.path, fail)
        self.assertEqual(self.read(self.path), "1")
        self.assertFalse(self.save("1"))

        with patch.object(utils.os, "fsync", side_effect=OSError):
            write_file_and_backup(self.path, lambda file_handle: file_handle.write("2"))

        self.assertEqual(self.read(self.path), "1")
        self.assertTrue(self.save("2"))
