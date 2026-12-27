# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What other users send on purpose to do harm."""

import os
import shutil
import struct
import sys
import tempfile
import time
import zlib

from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdbrowsecache
from pynicotine import sdsafety
from pynicotine.config import config
from pynicotine.portmapper import UPnP
from pynicotine.sdcollection import GENERIC_COPY_PATTERN
from pynicotine.sdprofiletext import split_collection_lines
from pynicotine.sdtastes import LABEL_PATTERN
from pynicotine.sdtitles import DISC_FOLDER_PATTERN
from pynicotine.slskmessages import UploadDenied
from pynicotine.slskmessages import MessageParser
from pynicotine.slskmessages import pack_string
from pynicotine.utils import clean_file
from pynicotine.utils import open_uri
from pynicotine.utils import safe_path_join


def make_png(width, height):
    """Only the start of a PNG: what is needed to read its size."""

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    chunk = b"IHDR" + header
    return (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(header)) + chunk
            + struct.pack(">I", zlib.crc32(chunk)) + b"\x00" * 32)


def make_jpeg(width, height):
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


class PathTest(TestCase):

    def test_paths_never_leave_the_download_folder(self):

        base_path = os.path.abspath(tempfile.gettempdir())

        for parts in (("..", "..", "secret.txt"), ("..\\..\\Windows\\win.ini",), ("C:\\Windows\\win.ini",),
                      ("/etc/passwd",), ("\\\\server\\share\\x.exe",), ("C:", "x"), ("...",),
                      ("song.mp3:hidden.exe",), ("folder/../../x",)):
            path = safe_path_join(base_path, *parts)
            self.assertEqual(os.path.commonpath([base_path, path]), base_path, parts)
            self.assertNotIn(os.sep + ".." + os.sep, path + os.sep, parts)

    def test_names_windows_keeps_for_devices(self):

        for name in ("con", "NUL.mp3", "Aux.tar.gz", "com1.flac", "LPT9", "CONIN$", "com¹.mp3"):
            self.assertTrue(clean_file(name).startswith("_"), name)

        for name in ("Concerto.mp3", "Nulla.flac", "computer.mp3", "Auxiliary"):
            self.assertEqual(clean_file(name), name)

    def test_characters_that_hide_the_real_extension(self):

        name = clean_file("song\u202e3pm.exe")
        self.assertEqual(name, "song3pm.exe")
        self.assertEqual(sdsafety.get_extension(name), "exe")

        # The marks of Arabic and Hebrew names stay
        self.assertEqual(clean_file("\u200fשיר.mp3"), "\u200fשיר.mp3")


class ProgramTest(TestCase):

    def test_programs(self):

        for path in ("C:\\Music\\song.mp3.exe", "Song.MP3.SCR", "x\\readme.txt.lnk", "a.bat", "b.cmd",
                     "c.js", "d.vbs", "e.hta", "f.ps1", "g.msi", "song\u202e3pm.exe", "tricky.exe.",
                     "tricky.exe ", "h.iso"):
            self.assertTrue(sdsafety.is_program(path), path)

    def test_not_programs(self):

        for path in ("song.flac", "song.exe.mp3", "cover.jpg", "notes.txt", "Album.cue", "no extension",
                     "archive.zip", "booklet.pdf"):
            self.assertFalse(sdsafety.is_program(path), path)

    def test_skipped_in_folders(self):

        for path in ("music\\Album\\setup.EXE", "music\\Album\\Album.lnk", "music\\Album\\more music.url"):
            self.assertTrue(sdsafety.is_skipped_in_folders(path), path)

        # Whole albums are shared as disk images
        for path in ("music\\Album\\Album.iso", "music\\Album\\Album.img", "music\\Album\\01.flac"):
            self.assertFalse(sdsafety.is_skipped_in_folders(path), path)


class LinkTest(TestCase):

    def test_safe_links(self):

        for uri in ("https://www.discogs.com/release/1", "http://example.com", "www.example.com",
                    "slsk://user/Music/Album/", "mailto:someone@example.com", "HTTPS://EXAMPLE.COM"):
            self.assertTrue(sdsafety.is_safe_link(uri), uri)

    def test_dangerous_links(self):

        for uri in ("file://C:/Windows/System32/calc.exe", "file://server/share/x.exe", "ms-msdt://x",
                    "search-ms:query=x", "javascript:alert(1)", "\\\\server\\share", "C:\\Windows\\x.exe",
                    "ms-settings:", "vbscript:x"):
            self.assertFalse(sdsafety.is_safe_link(uri), uri)

    def test_a_file_link_is_not_opened(self):

        with patch("pynicotine.utils._try_open_uri") as try_open_uri, \
                patch.object(config, "sections", {"urls": {"protocols": {}}}), patch("pynicotine.logfacility.log"):
            self.assertFalse(open_uri("file://server/share/x.exe"))
            try_open_uri.assert_not_called()

            self.assertTrue(open_uri("https://example.com"))
            try_open_uri.assert_called_once_with("https://example.com")


class PictureTest(TestCase):

    def test_sizes(self):

        self.assertEqual(sdsafety.get_picture_size(make_png(640, 480)), (640, 480))
        self.assertEqual(sdsafety.get_picture_size(make_jpeg(800, 600)), (800, 600))
        self.assertEqual(sdsafety.get_picture_size(b"GIF89a" + struct.pack("<HH", 32, 16) + b"\x00" * 8), (32, 16))
        self.assertEqual(sdsafety.get_picture_size(b"BM" + b"\x00" * 16 + struct.pack("<ii", 100, -50)), (100, 50))
        self.assertEqual(sdsafety.get_picture_size(
            b"RIFF\x00\x00\x00\x00WEBPVP8X" + b"\x00" * 8 + (299).to_bytes(3, "little") + (199).to_bytes(3, "little")),
            (300, 200))

    def test_safe_pictures(self):

        self.assertTrue(sdsafety.is_safe_picture(make_png(1024, 1024)))
        self.assertTrue(sdsafety.is_safe_picture(make_jpeg(3000, 2000)))

    def test_pictures_that_could_hang_or_close_the_program(self):

        self.assertFalse(sdsafety.is_safe_picture(make_png(30000, 30000)))   # 3.6 GB once shown
        self.assertFalse(sdsafety.is_safe_picture(make_jpeg(65000, 10)))
        self.assertFalse(sdsafety.is_safe_picture(make_png(0, 0)))
        self.assertFalse(sdsafety.is_safe_picture(b"MZ\x90\x00" + b"\x00" * 100))      # a program
        self.assertFalse(sdsafety.is_safe_picture(b"\xff\xd8\xff"))                  # broken JPEG
        self.assertFalse(sdsafety.is_safe_picture(b"\x89PNG\r\n\x1a\n"))              # broken PNG
        self.assertFalse(sdsafety.is_safe_picture(b""))
        self.assertFalse(sdsafety.is_safe_picture(make_png(10, 10) + b"\x00" * sdsafety.MAX_PICTURE_BYTES))


class CoverTest(TestCase):

    def test_covers(self):

        self.assertTrue(sdsafety.is_safe_cover(make_png(3000, 3000)))
        self.assertTrue(sdsafety.is_safe_cover(make_jpeg(7000, 7000)))    # a scan
        self.assertFalse(sdsafety.is_safe_cover(make_png(16000, 16000)))
        self.assertFalse(sdsafety.is_safe_cover(make_jpeg(60000, 60000)))
        self.assertFalse(sdsafety.is_safe_cover(b"<svg xmlns='http://www.w3.org/2000/svg'/>"))
        self.assertFalse(sdsafety.is_safe_cover(b""))


class LongTextTest(TestCase):

    def test_possible_paths(self):

        self.assertTrue(sdsafety.is_possible_path("music\\" + "\\".join(["x" * 255] * 10) + "\\01.flac"))
        self.assertFalse(sdsafety.is_possible_path("music\\" + "x" * 1000 + "\\01.flac"))
        self.assertFalse(sdsafety.is_possible_path("\\".join(["x" * 200] * 100)))

    def test_long_names_are_looked_at_quickly(self):

        start = time.monotonic()

        for text in (" " * 20000 + "!", "-" * 20000 + "!", "cd" + " " * 20000 + "!"):
            for pattern in (DISC_FOLDER_PATTERN, LABEL_PATTERN, GENERIC_COPY_PATTERN):
                self.assertIsNone(pattern.match(text))

        self.assertEqual(split_collection_lines(["Genres: " + "(1) " * 5000])[1], [])
        self.assertLess(time.monotonic() - start, 1)

    def test_reason_of_a_refused_download_is_cut(self):

        message = pack_string("music\\01.flac") + pack_string("No " * 100000)
        self.assertLessEqual(len(UploadDenied.unpack(MessageParser(memoryview(message))).reason), 301)

    def test_cells_are_never_formulas(self):

        self.assertEqual(sdsafety.get_cell_text('=HYPERLINK("http://x")'), '\'=HYPERLINK("http://x")')
        self.assertEqual(sdsafety.get_cell_text("laia"), "laia")

    def test_answers_of_a_router(self):

        self.assertEqual(UPnP.get_plain_xml(b"<root/>"), "<root/>")

        with self.assertRaises(ValueError):
            UPnP.get_plain_xml(b"<!DOCTYPE a [<!ENTITY b 'c'>]><a>&b;</a>")


class ProfileTest(TestCase):

    def test_long_profile_text_is_cut(self):

        self.assertEqual(sdsafety.limit_text("Hi", 10), "Hi")
        self.assertIsNone(sdsafety.limit_text(None, 10))

        text = sdsafety.limit_text("a" * 1_000_000, sdsafety.MAX_PROFILE_TEXT)
        self.assertEqual(len(text), sdsafety.MAX_PROFILE_TEXT + 1)
        self.assertTrue(text.endswith("…"))

    def test_profile_is_cleaned_before_the_screens_see_it(self):

        from pynicotine.slskmessages import UserInfoResponse  # pylint: disable=import-outside-toplevel
        from pynicotine.userinfo import UserInfo  # pylint: disable=import-outside-toplevel

        msg = UserInfoResponse(description="x" * 500_000, picture=make_png(40000, 40000), num_upload_slots=1,
                               num_queued_uploads=0, slot_available=True, upload_permission=None)
        msg.username = "someone"

        with patch("pynicotine.userinfo.core"):
            UserInfo._user_info_response(UserInfo.__new__(UserInfo), msg)  # pylint: disable=protected-access

        self.assertEqual(len(msg.description), sdsafety.MAX_PROFILE_TEXT + 1)
        self.assertIsNone(msg.picture)

        msg = UserInfoResponse(description="Hi!", picture=make_png(300, 300), num_upload_slots=1,
                               num_queued_uploads=0, slot_available=True, upload_permission=None)
        msg.username = "someone"

        with patch("pynicotine.userinfo.core"):
            UserInfo._user_info_response(UserInfo.__new__(UserInfo), msg)  # pylint: disable=protected-access

        self.assertEqual(msg.description, "Hi!")
        self.assertIsNotNone(msg.picture)


class MarkOfTheWebTest(TestCase):

    def test_only_on_windows(self):

        if sys.platform == "win32":
            return

        self.assertFalse(sdsafety.mark_as_downloaded(b"/tmp/nothing.mp3"))

    def test_finished_downloads_are_marked(self):

        import inspect  # pylint: disable=import-outside-toplevel
        from pynicotine.downloads import Downloads  # pylint: disable=import-outside-toplevel

        # pylint: disable=protected-access
        for method in (Downloads._move_finished_transfer, Downloads._move_album_when_whole):
            self.assertIn("sdsafety.mark_as_downloaded", inspect.getsource(method), method.__name__)


class BrowseCacheNamesTest(TestCase):
    """On Windows "Laia" and "laia" are one file name: another user mustn't replace someone's saved list."""

    def setUp(self):
        self.temp_path = tempfile.mkdtemp()
        self.old_data_folder_path = config.data_folder_path
        config.data_folder_path = self.temp_path

    def tearDown(self):
        config.data_folder_path = self.old_data_folder_path
        shutil.rmtree(self.temp_path)

    def test_each_username_has_its_own_file(self):

        names = ("laia", "Laia", "LAIA", "laia.", "laia?", "laia ", "..", "con")
        paths = {os.path.basename(sdbrowsecache.get_path(name)).lower() for name in names}
        self.assertEqual(len(paths), len(names))

        for name in names:
            self.assertEqual(os.path.dirname(sdbrowsecache.get_path(name)), sdbrowsecache.get_folder())
