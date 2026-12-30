# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import shutil
import struct
import tempfile

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import GdkPixbuf  # noqa: E402  # pylint: disable=wrong-import-position

from pynicotine.gtkgui import sdstatsdata  # noqa: E402  # pylint: disable=wrong-import-position


def create_image(color, size=32):

    pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, size, size)
    pixbuf.fill(color << 8 | 0xff)
    return pixbuf.save_to_bufferv("png", [], [])[1]


def create_song(path, album=None, color=None):
    """A FLAC with nothing but its tags and maybe a cover."""

    blocks = [(0, struct.pack(">HH", 4096, 4096) + bytes(6) + (44100 << 44 | 1 << 41 | 15 << 36).to_bytes(8, "big")
               + bytes(16))]
    comments = [f"ALBUM={album}".encode()] if album else []
    blocks.append((4, struct.pack("<II", 0, len(comments)) + b"".join(
        struct.pack("<I", len(comment)) + comment for comment in comments)))

    if color is not None:
        image = create_image(color)
        blocks.append((6, struct.pack(">II", 3, 9) + b"image/png" + struct.pack(
            ">IIIIII", 0, 32, 32, 24, 0, len(image)) + image))

    with open(path, "wb") as file_handle:
        file_handle.write(b"fLaC")

        for index, (kind, data) in enumerate(blocks):
            is_last = index == len(blocks) - 1
            file_handle.write(bytes([kind | (0x80 if is_last else 0)]) + len(data).to_bytes(3, "big") + data)


class SongCoversTest(TestCase):

    RED, GREEN, BLUE = 0xff0000, 0x00ff00, 0x0000ff

    def setUp(self):
        self.folder_path = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder_path)

    def _add_song(self, name, album=None, color=None):
        create_song(os.path.join(self.folder_path, name), album, color)

    def _add_image(self, color):
        with open(os.path.join(self.folder_path, "folder.png"), "wb") as file_handle:
            file_handle.write(create_image(color))

    def _get_color(self, name, kind="song"):

        images = sdstatsdata._read_cover(SimpleNamespace(  # pylint: disable=protected-access
            folder_paths=(self.folder_path,), file_path=os.path.join(self.folder_path, name), cover_kind=kind))
        return int.from_bytes(images[0].get_pixels()[:3], "big") if images else None

    def test_each_loose_song_has_its_own(self):

        self._add_song("1.flac", "Sweet Nothing", self.RED)
        self._add_song("2.flac", "Pick Your Poison", self.GREEN)
        self._add_song("3.flac", "Must Be A Devil")
        self._add_image(self.BLUE)

        for kind in ("song", "album"):
            self.assertEqual(
                [self._get_color(name, kind) for name in ("1.flac", "2.flac", "3.flac")], [self.RED, self.GREEN, None])

        # The folder itself still has its image
        self.assertEqual(self._get_color("1.flac", "folder"), self.BLUE)

    def test_songs_of_an_album_have_the_image_of_the_folder(self):

        self._add_song("1.flac", "Different Class (CD 1)")
        self._add_song("2.flac", "Different Class (CD 2)")
        self._add_song("3.flac")
        self._add_image(self.BLUE)
        self.assertEqual([self._get_color(name) for name in ("1.flac", "2.flac", "3.flac")], [self.BLUE] * 3)

    def test_one_inside_goes_before_the_folder(self):

        self._add_song("1.flac", "Different Class", self.RED)
        self._add_song("2.flac", "Different Class")
        self._add_image(self.BLUE)
        self.assertEqual([self._get_color("1.flac"), self._get_color("2.flac")], [self.RED, self.BLUE])
        self.assertEqual(self._get_color("1.flac", "album"), self.BLUE)

    def test_as_large_as_asked_for_but_never_enlarged(self):

        image_path = os.path.join(self.folder_path, "folder.png")
        album = SimpleNamespace(folder_paths=(self.folder_path,), file_path="", cover_kind="folder")

        for image_size, asked_size, expected_size in ((600, 320, 320), (600, 384, 384), (200, 384, 200)):
            with open(image_path, "wb") as file_handle:
                file_handle.write(create_image(self.RED, image_size))

            image = sdstatsdata._read_cover(album, asked_size)[0]  # pylint: disable=protected-access
            self.assertEqual((image.get_width(), image.get_height()), (expected_size, expected_size))


class ForgetCoversTest(TestCase):
    """After a minute without moving, the covers that are out of sight leave the memory."""

    # pylint: disable=protected-access

    def setUp(self):

        self.loader = sdstatsdata.CoverLoader(max_covers=100)
        self.addCleanup(self._stop_timer)
        self.loader._last_time = 1000

        for index in range(60):
            pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 4, 4)
            pixbuf.fill(index << 8)
            self.loader._on_read(index, (pixbuf,), index // 2)

        self.loader._on_read("without", None, None)

    @staticmethod
    def _stop_timer():

        if sdstatsdata.CoverLoader._quiet_timer_id is not None:
            sdstatsdata.GLib.source_remove(sdstatsdata.CoverLoader._quiet_timer_id)
            sdstatsdata.CoverLoader._quiet_timer_id = None

    def _wait(self, seconds):
        """Whether it looks again later."""

        with (patch.object(sdstatsdata.time, "monotonic", return_value=1000 + seconds),
              patch.object(sdstatsdata.CoverLoader, "loaders", [self.loader])):
            return sdstatsdata.CoverLoader._forget_quiet()

    def test_the_newest_stay(self):

        self.assertIsNotNone(sdstatsdata.CoverLoader._quiet_timer_id)

        self.assertTrue(self._wait(30))
        self.assertEqual(len(self.loader._covers), 61)

        self._stop_timer()
        self.assertFalse(self._wait(61))
        self.assertIsNone(sdstatsdata.CoverLoader._quiet_timer_id)
        self.assertEqual(list(self.loader._covers), [*range(20, 60), "without"])

        # Two that are the same are still known to be, and two that aren't
        self.assertTrue(self.loader.is_same_cover(0, 1))
        self.assertFalse(self.loader.is_same_cover(0, 2))

    def test_what_shows_keeps_its_image(self):

        shown_texture = self.loader._covers[0][0]
        self._stop_timer()
        self._wait(61)
        self.assertNotIn(0, self.loader._covers)
        self.assertEqual(shown_texture.get_width(), 4)
