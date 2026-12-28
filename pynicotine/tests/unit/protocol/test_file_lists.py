# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The files of a list, read all in one function: some people share millions."""

import struct

from unittest import TestCase

from pynicotine.slskmessages import MessageParser
from pynicotine.slskmessages import pack_string
from pynicotine.slskmessages import pack_uint32
from pynicotine.slskmessages import pack_uint64


def pack_file(name, size=1000, attributes=((0, 320), (1, 200)), code=1,
              extension="mp3"):

    name = name if isinstance(name, bytes) else name.encode()
    return b"".join((
        bytes((code,)), pack_uint32(len(name)), name, pack_uint64(size), pack_string(extension),
        pack_uint32(len(attributes)), *(pack_uint32(kind) + pack_uint32(value) for kind, value in attributes)))


class FileListTest(TestCase):

    @staticmethod
    def read(*files, after=b""):

        parser = MessageParser(memoryview(b"".join(files) + after))
        found = parser._unpack_file_list(len(files))  # pylint: disable=protected-access
        return found, parser

    def test_files(self):

        (first, second, third), parser = self.read(
            pack_file("01 - Cançó.mp3", size=5_000_000_000), pack_file("02.flac", extension="", attributes=()),
            pack_file("03.mp3"), after=pack_uint32(7))

        self.assertEqual((first.code, first.path, first.size), (1, "01 - Cançó.mp3", 5_000_000_000))
        self.assertEqual((first.attributes.bitrate, first.attributes.length), (320, 200))
        self.assertEqual(second.path, "02.flac")
        self.assertIsNone(second.attributes.bitrate)
        self.assertEqual(parser.unpack_uint32(), 7)
        # The same ones, once in memory
        self.assertIs(first.attributes, third.attributes)

    def test_old_clients(self):
        """Names that aren't UTF-8, and sizes over 2 GB from SoulseekNS, in the middle of the rest."""

        wrong_size = 0xFFFFFFFF_00000000 | 3_000_000_000
        found, parser = self.read(
            pack_file("01.mp3"), pack_file(b"02 - Can\xe7\xf3.mp3"), pack_file("03.mp3", size=wrong_size),
            pack_file("04.mp3"), after=pack_uint32(7))

        self.assertEqual([file.path for file in found], ["01.mp3", "02 - Cançó.mp3", "03.mp3", "04.mp3"])
        self.assertEqual(found[2].size, 3_000_000_000)
        self.assertEqual(parser.unpack_uint32(), 7)

    def test_impossible_names_are_left_out(self):
        self.assertEqual([file.path for file in self.read(pack_file("a" * 100_000), pack_file("b.mp3"))[0]], ["b.mp3"])

    def test_cut_list(self):

        content = pack_file("01.mp3")

        for length in range(len(content)):
            with self.subTest(length=length), self.assertRaises((struct.error, IndexError, ValueError)):
                self.read(content[:length])
