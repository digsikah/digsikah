# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Switch source: who else has the same album, with every file you need, as good or better."""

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

        for folder_path, search_term in (
            # What only one person writes in their folders finds nobody else
            ("Music\\Lossless\\1959 - Kind of Blue", "Kind of Blue"),
            ("Music\\Pink Floyd\\The Wall (1979)\\CD1", "Pink Floyd The Wall"),
            ("Music\\Miles Davis - Kind of Blue [320]", "Miles Davis Kind of Blue"),
            ("Music\\Taylor Swift\\1989", "Taylor Swift 1989")
        ):
            self.assertEqual(search_term_for(folder_path), search_term)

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

    def test_the_year_and_various_artists_dont_count(self):

        from pynicotine.sdsources import album_group_key  # pylint: disable=import-outside-toplevel

        for name in ("2004 - Christmas Gumbo", "Christmas Gumbo [2004]", "VA - Christmas Gumbo (2004)",
                     "[2004] V.A. - Christmas Gumbo", "VA_-_Christmas_Gumbo-2004", "Various Artists - 2004 - "
                     "Christmas Gumbo", "Christmas Gumbo (VA) 2004"):
            with self.subTest(name=name):
                self.assertEqual(album_group_key(f"@@a\\Music\\{name}", 12), ("christmas gumbo", 12, "2004"))

        # Part of the name
        for name, words in (("Leonard Cohen - Various Positions", "leonard cohen various positions"),
                            ("Blade Runner 2049 (2017)", "blade runner 2049"), ("Vader - Litany", "vader litany"),
                            ("Christmas Gumbo (Deluxe) (2004)", "christmas gumbo deluxe"),
                            ("Christmas Gumbo [Remastered]", "christmas gumbo remastered")):
            with self.subTest(name=name):
                self.assertEqual(album_group_key(f"@@a\\Music\\{name}", 12)[0], words)

    def test_another_year_is_another_record(self):

        from pynicotine.sdsources import AlbumKeys  # pylint: disable=import-outside-toplevel

        for names in (("Live", "Live (1969)", "Live (1999)"), ("Live (1969)", "Live (1999)", "Live")):
            keys = AlbumKeys()
            found = {name: keys.get(f"@@a\\Neil - {name}", 9) for name in names}

            with self.subTest(names=names):
                self.assertEqual(found["Live"], found["Live (1969)"])
                self.assertNotEqual(found["Live"], found["Live (1999)"])

    def test_title(self):

        from pynicotine.sdsources import album_group_title  # pylint: disable=import-outside-toplevel

        self.assertEqual(album_group_title("@@a\\Jazz\\Miles Davis - Kind of Blue (1959)"),
                         "Miles Davis — Kind of Blue (1959)")
        self.assertEqual(album_group_title("@@a\\Radiohead - OK Computer\\CD1"), "Radiohead — OK Computer · CD1")
