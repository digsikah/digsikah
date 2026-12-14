# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.config import config
from pynicotine import sdrename


class RenameNamesTest(TestCase):
    """D-589: names made from tags must be names Windows can create."""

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
