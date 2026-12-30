# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import time

from unittest import TestCase

from pynicotine.config import config
from pynicotine import sdrename


class RenameNamesTest(TestCase):
    """Names made from tags must be names Windows can create."""

    def setUp(self):
        self.old_section = config.sections.get("souldigger")
        config.sections["souldigger"] = {
            "rename_folder_pattern": sdrename.DEFAULT_FOLDER_PATTERN,
            "rename_file_pattern": sdrename.DEFAULT_FILE_PATTERN,
            "rename_clean_untagged": True
        }

    def tearDown(self):
        if self.old_section is None:
            config.sections.pop("souldigger", None)
        else:
            config.sections["souldigger"] = self.old_section

    def test_slash_in_a_tag_is_not_a_folder(self):
        values = {"artist": "AC/DC", "album": "Back\\in Black", "year": "1980", "track": "01", "title": "T.N.T."}
        self.assertEqual(sdrename.get_folder_parts("x", values), ["AC_DC", "1980 - Back_in Black"])
        self.assertEqual(sdrename.get_file_name("/x/a.flac", values), "01 - T.N.T.flac")

    def test_windows_device_names(self):
        values = {"artist": "Con", "album": "NUL", "year": "", "track": "", "title": "aux"}
        self.assertEqual(sdrename.get_folder_parts("x", values), ["_Con", "_NUL"])
        self.assertEqual(sdrename.get_file_name("/x/a.mp3", values), "_aux.mp3")

    def test_long_tags_fit_in_a_path_part(self):
        values = {"artist": "A" * 300, "album": "ñ" * 300, "year": "2004", "track": "01", "title": "é" * 300}

        for part in sdrename.get_folder_parts("x", values):
            self.assertLessEqual(len(part.encode()), sdrename.MAX_PART_BYTES)

        self.assertLessEqual(len(sdrename.get_file_name("/x/a.flac", values).encode()), 255)

    def test_dots_and_spaces(self):
        values = {"artist": "..", "album": " . ", "year": "", "track": "", "title": "..."}

        for part in sdrename.get_folder_parts("x", values) or []:
            self.assertNotIn(part, {".", ".."})
            self.assertFalse(part.endswith((".", " ")))

    def test_missing_tag_leaves_nothing_behind(self):
        values = {"artist": "Air", "album": "Moon Safari", "title": "Remember", "format": "FLAC"}

        for pattern, name in (
            ("{artist} - {album} ({year})", "Air - Moon Safari"),
            ("{artist} - {year} - {album}", "Air - Moon Safari"),
            ("{artist} - {album} ({year}, {format})", "Air - Moon Safari (FLAC)"),
            ("{artist} - {album} ({format}, {year})", "Air - Moon Safari (FLAC)"),
            ("{artist} - {album} ({year}) [{format}]", "Air - Moon Safari [FLAC]"),
            ("{artist} - {album} [{genre} {year}]", "Air - Moon Safari"),
            ("{year} - {album} - {genre}", "Moon Safari")
        ):
            with self.subTest(pattern=pattern):
                self.assertEqual(sdrename.get_folder_parts("x", values, pattern=pattern), [name])

        self.assertEqual(sdrename.get_folder_parts("x", values, pattern="{genre}\\{artist}\\{album} ({year})"),
                         ["Air", "Moon Safari"])
        self.assertEqual(
            sdrename.get_file_name("a.mp3", {"title": "Remember", "track": "03"},
                                   pattern="{track} - {artist} - {title}"),
            "03 - Remember.mp3")

    def test_many_spaces_take_no_time(self):

        start_time = time.monotonic()
        values = {"artist": "a" + " " * 5000 + "b", "album": "", "year": "", "title": "", "track": ""}
        sdrename.get_folder_parts("x", values)
        self.assertLess(time.monotonic() - start_time, 2)

    def test_brackets_and_dashes_of_a_tag_stay(self):
        values = {"artist": "Sigur Rós", "album": "( )", "year": "2002", "title": "Untitled - 1", "track": "01"}
        self.assertEqual(sdrename.get_folder_parts("x", values), ["Sigur Rós", "2002 - ( )"])
        self.assertEqual(sdrename.get_file_name("a.mp3", values), "01 - Untitled - 1.mp3")

    def test_every_format_offered_in_settings(self):
        values = {"artist": "Air", "album": "Moon Safari", "year": "1998", "track": "03", "title": "Remember"}
        self.assertEqual(
            [sdrename.get_folder_parts("x", values, pattern=pattern) for pattern in sdrename.FOLDER_FORMATS],
            [["Air", "1998 - Moon Safari"], ["Air", "Moon Safari"], ["Air - Moon Safari"],
             ["Air - Moon Safari (1998)"]])
        self.assertEqual(
            [sdrename.get_file_name("a.mp3", values, pattern=pattern) for pattern in sdrename.FILE_FORMATS],
            ["03 - Remember.mp3", "03 - Air - Remember.mp3", "Air - Remember.mp3"])
