# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Checking files when they finish downloading."""

import os
import shutil
import struct
import tempfile

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pynicotine.core import core
from pynicotine.sdcheck import CHECK_BROKEN
from pynicotine.sdcheck import CHECK_NOT_CHECKED
from pynicotine.sdcheck import CHECK_OK
from pynicotine.sdcheck import check_file
from pynicotine.sdcheck import FileChecker
from pynicotine.sddb import SouldiggerDatabase


def make_mp3(declared_size, real_size, id3=False):
    """An MP3 frame with a Xing header that says how many bytes the file has."""

    header = b"\xff\xfb\x90\x64" + b"\0" * 32 + b"Xing" + struct.pack(">III", 0x3, 100, declared_size)
    tag = b"ID3\x04\0\0\0\0\0\x0a" + b"\0" * 10 if id3 else b""
    content = tag + header
    return content + b"\0" * (real_size - len(content))


class FileCheckTest(TestCase):

    def setUp(self):
        self.folder_path = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.folder_path)

    def write(self, basename, content):

        file_path = os.path.join(self.folder_path, basename)

        with open(file_path, "wb") as file_handle:
            file_handle.write(content)

        return file_path

    def test_whole_mp3_is_ok(self):
        self.assertEqual(check_file(self.write("a.mp3", make_mp3(4000, 4000))), CHECK_OK)

    def test_cut_mp3_is_broken(self):
        self.assertEqual(check_file(self.write("b.mp3", make_mp3(4000, 2000))), CHECK_BROKEN)

    def test_id3_tag_is_skipped(self):
        self.assertEqual(check_file(self.write("c.mp3", make_mp3(4000, 4020, id3=True))), CHECK_OK)
        self.assertEqual(check_file(self.write("d.mp3", make_mp3(4000, 1000, id3=True))), CHECK_BROKEN)

    def test_mp3_without_header_is_not_checked(self):
        self.assertEqual(check_file(self.write("e.mp3", b"\xff\xfb\x90\x64" + b"\0" * 500)), CHECK_NOT_CHECKED)

    def test_other_formats_are_not_checked(self):
        self.assertEqual(check_file(self.write("f.ogg", b"OggS" + b"\0" * 100)), CHECK_NOT_CHECKED)

    def test_result_goes_to_history(self):

        database = SouldiggerDatabase(os.path.join(self.folder_path, "souldigger.db"))
        database.open()

        try:
            database.add_transfer("down", "pere", "music\\a.flac", "done", local_path="/music/a.flac")
            database.set_check_result("/music/a.flac", "suspect")
            self.assertEqual(database.get_transfers(direction="down")[0]["check_result"], "suspect")

        finally:
            database.close()

    def test_results_of_earlier_sessions_are_read_from_history(self):

        database = SouldiggerDatabase(os.path.join(self.folder_path, "souldigger.db"))
        database.open()

        try:
            for name, result in (("a", "ok"), ("b", "suspect"), ("c", None)):
                database.add_transfer("down", "pere", f"music\\{name}.flac", "done", local_path=f"/music/{name}.flac",
                                      check_result=result)

            # Downloaded again and not checked yet: the old answer was about another file
            database.add_transfer("down", "pere", "music\\b.flac", "done", local_path="/music/b (1).flac")

            with patch.object(core, "souldigger", SimpleNamespace(db=database), create=True):
                checker = FileChecker()
                self.assertEqual(checker.get_result("pere", "music\\a.flac"), "ok")
                self.assertIsNone(checker.get_result("pere", "music\\b.flac"))
                self.assertIsNone(checker.get_result("pere", "music\\c.flac"))

        finally:
            database.close()
