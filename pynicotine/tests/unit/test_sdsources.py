# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""«Switch source» (D-592): who else has the same album, with every file you need, as good or better."""

from types import SimpleNamespace
from unittest import TestCase

from pynicotine.sdsources import find_sources
from pynicotine.sdsources import search_term_for

FLAC16 = SimpleNamespace(bit_depth=16, bitrate=None)
FLAC24 = SimpleNamespace(bit_depth=24, bitrate=None)
MP3_320 = SimpleNamespace(bit_depth=None, bitrate=320)
MP3_192 = SimpleNamespace(bit_depth=None, bitrate=192)


def album(folder, extension, attributes, names=("Angel", "Risingson", "Teardrop")):
    return [(f"{folder}\\{number:02d} - {name}.{extension}", 1000, attributes)
            for number, name in enumerate(names, start=1)]


class SwitchSourceTest(TestCase):

    wanted = [("01 - Angel", "flac", FLAC16), ("02 - Risingson", "flac", FLAC16), ("03 - Teardrop", "flac", FLAC16)]

    def test_search_term(self):
        self.assertEqual(search_term_for("@@abc\\Music\\Massive Attack\\Mezzanine (1998) [FLAC]"),
                         "Massive Attack Mezzanine")

    def test_whole_album_in_same_or_better_quality_sorted(self):

        responses = [
            ("marta", True, 0, 9, album("@@m\\Mezzanine", "flac", FLAC16)),          # the user we leave
            ("slow", False, 3, 9, album("@@s\\Massive Attack\\Mezzanine", "flac", FLAC16)),
            ("fast", True, 0, 5, album("@@f\\MA - Mezzanine", "flac", FLAC24)),
            ("faster", True, 0, 8, album("@@x\\Mezzanine (1998)", "flac", FLAC16,
                                         ("Massive Attack - Angel", "Massive Attack - Risingson",
                                          "Massive Attack - Teardrop"))),
            ("mp3", True, 0, 99, album("@@p\\Mezzanine", "mp3", MP3_320)),            # worse
            ("half", True, 0, 99, album("@@h\\Mezzanine", "flac", FLAC16, ("Angel", "Teardrop")))  # incomplete
        ]
        sources = find_sources(self.wanted, responses, exclude_users={"marta"})
        self.assertEqual([source["username"] for source in sources], ["faster", "fast", "slow"])
        self.assertEqual(len(sources[0]["files"]), 3)

    def test_mp3_from_flac_or_better_bitrate(self):

        wanted = [("01 - Angel", "mp3", MP3_320)]
        responses = [("a", True, 0, 1, album("@@a\\M", "flac", FLAC16, ("Angel",))),
                     ("b", True, 0, 1, album("@@b\\M", "mp3", MP3_192, ("Angel",)))]
        self.assertEqual([source["username"] for source in find_sources(wanted, responses)], ["a"])


class AlbumGroupTest(TestCase):

    def test_same_album_same_key(self):

        from pynicotine.sdsources import album_group_key  # pylint: disable=import-outside-toplevel

        self.assertEqual(album_group_key("@@a\\Jazz\\Miles Davis - Kind of Blue (1959)", 5),
                         album_group_key("@@b\\MILES DAVIS -- Kind of Blue [1959]", 5))
        self.assertNotEqual(album_group_key("@@a\\Miles Davis - Kind of Blue", 5),
                            album_group_key("@@a\\Miles Davis - Kind of Blue", 13))
        self.assertNotEqual(album_group_key("@@a\\Radiohead - OK Computer\\CD1", 7),
                            album_group_key("@@a\\Bjork - Post\\CD1", 7))
        self.assertIsNone(album_group_key("@@a\\Music\\New folder", 5))
        self.assertIsNone(album_group_key("@@a\\Music\\CD1", 5))

    def test_title(self):

        from pynicotine.sdsources import album_group_title  # pylint: disable=import-outside-toplevel

        self.assertEqual(album_group_title("@@a\\Jazz\\Miles Davis - Kind of Blue (1959)"),
                         "Miles Davis — Kind of Blue (1959)")
        self.assertEqual(album_group_title("@@a\\Radiohead - OK Computer\\CD1"), "Radiohead — OK Computer · CD1")
