# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Checking files when they finish downloading."""

import os
import shutil
import struct
import sys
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
from pynicotine.sdcheck import load_numpy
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

            with patch.object(core, "souldigger", SimpleNamespace(db=database)):
                checker = FileChecker()
                self.assertEqual(checker.get_result("pere", "music\\a.flac"), "ok")
                self.assertIsNone(checker.get_result("pere", "music\\b.flac"))
                self.assertIsNone(checker.get_result("pere", "music\\c.flac"))

        finally:
            database.close()

    def test_files_chosen_in_a_menu(self):
        """What the history doesn't know is kept for each file, and a file that changes has to be checked again."""

        database = SouldiggerDatabase(os.path.join(self.folder_path, "souldigger.db"))
        database.open()
        own_path = self.write("own.flac", b"a" * 10)
        downloaded_path = self.write("b.flac", b"b" * 10)
        stopped_path = self.write("c.flac", b"c" * 10)
        cover_path = self.write("cover.jpg", b"d")
        emitted = []

        def emit(event_name, *args):
            emitted.append((event_name, *args))

        fake_events = SimpleNamespace(connect=lambda *_args: None, emit=emit,
                                      invoke_main_thread=lambda callback, *args: callback(*args))

        def run(checker):
            """What the thread does, one file after another."""
            checker._queue.put(None)  # pylint: disable=protected-access
            checker._run()            # pylint: disable=protected-access

        try:
            database.add_transfer("down", "pere", "music\\b.flac", "done", local_path=downloaded_path)

            with (patch.object(core, "souldigger", SimpleNamespace(db=database)),
                  patch("pynicotine.sdcheck.events", fake_events),
                  patch("pynicotine.sdcheck.check_file", lambda path: "unclear" if path == own_path else "suspect"),
                  patch.object(FileChecker, "_start_thread")):
                checker = FileChecker()
                checker.check_files([(path, None, None)
                                     for path in (own_path, downloaded_path, stopped_path, cover_path)])
                self.assertFalse(checker.is_waiting(cover_path))
                checker.stop_checking([stopped_path])
                self.assertTrue(checker.is_waiting(own_path))
                self.assertFalse(checker.is_waiting(stopped_path))
                run(checker)

                self.assertFalse(checker.is_waiting(own_path))
                self.assertEqual(checker.get_file_result(own_path), "unclear")
                self.assertIsNone(checker.get_file_result(stopped_path))
                self.assertEqual(checker.get_result("pere", "music\\b.flac"), "suspect")
                self.assertEqual(emitted[-1], ("souldigger-check-finished", ["unclear", "suspect"]))
                # The bell is for what happens while you aren't looking
                self.assertNotIn("souldigger-file-checked", [event[0] for event in emitted])

                # The next session
                checker = FileChecker()
                self.assertEqual(checker.get_file_result(own_path), "unclear")
                self.assertEqual(checker.get_result("pere", "music\\b.flac"), "suspect")

                # Moved: the result goes with it
                moved_path = os.path.join(self.folder_path, "moved.flac")
                shutil.move(own_path, moved_path)
                database.move_path(own_path, moved_path)
                checker.forget_places()
                self.assertEqual(checker.get_file_result(moved_path), "unclear")

                self.write("moved.flac", b"another")
                self.assertIsNone(checker.get_file_result(moved_path))

        finally:
            database.close()

    def test_unclear_is_remembered(self):
        """In the next session too, also when the file was moved to another folder."""

        database = SouldiggerDatabase(os.path.join(self.folder_path, "souldigger.db"))
        database.open()
        path = self.write("a.flac", b"a" * 10)
        moved_path = os.path.join(self.folder_path, "Music", "a.flac")

        try:
            database.add_transfer("down", "pere", "music\\a.flac", "done", local_path=path, size=10)
            database.add_transfer("down", "pere", "other\\a.flac", "done", local_path=path + "2", size=11,
                                  check_result="not_checked")

            with (patch.object(core, "souldigger", SimpleNamespace(db=database)),
                  patch("pynicotine.sdcheck.events", SimpleNamespace(connect=lambda *_args: None,
                                                                     emit=lambda *_args: None))):
                FileChecker()._file_checked(  # pylint: disable=protected-access
                    "pere", "music\\a.flac", path, "unclear", (10, 1))
                self.assertEqual(FileChecker().get_result("pere", "music\\a.flac"), "unclear")

                database.move_path(path, moved_path)
                checker = FileChecker()
                self.assertEqual(checker.get_result("pere", "music\\a.flac"), "unclear")
                # Another file with the same name, that couldn't be checked
                self.assertEqual(checker.get_result("pere", "other\\a.flac"), "not_checked")

        finally:
            database.close()

    def test_a_point_against_is_not_fine(self):
        """FLAC Detective calls authentic a FLAC made from a 128 kbps MP3, with 16 points for its missing treble."""

        for verdict, score, expected in (
            ("AUTHENTIC", 0, "ok"),
            ("AUTHENTIC", 16, "unclear"),
            ("WARNING", 52, "unclear"),
            ("SUSPICIOUS", 55, "suspect")
        ):
            result = {"verdict": verdict, "score": score}
            module = SimpleNamespace(
                FLACAnalyzer=lambda result=result: SimpleNamespace(analyze_file=lambda _path: result))

            with patch.dict("sys.modules", {"flac_detective": module}):
                self.assertEqual(check_file("song.flac"), expected)

    def test_its_library_uses_a_single_thread(self):
        """With one for each of the processor it reserved 2.2 GB. The programs opened from Digsikah don't get it."""

        numbers = []

        class Finder:
            @staticmethod
            def find_spec(name, *_args):
                if name == "numpy":
                    numbers.append(os.environ.get("OMP_NUM_THREADS"))

        for number in (None, "4"):
            with patch.dict("os.environ"), patch.dict("sys.modules"), patch("sys.meta_path", [Finder]):
                sys.modules.pop("numpy", None)
                os.environ.pop("OMP_NUM_THREADS", None)

                if number is not None:
                    os.environ["OMP_NUM_THREADS"] = number

                self.assertIsNone(load_numpy())
                self.assertEqual(os.environ.get("OMP_NUM_THREADS"), number)

        self.assertEqual(numbers, ["1", "1"])
