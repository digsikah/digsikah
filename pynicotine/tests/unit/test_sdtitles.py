# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdtitles
from pynicotine.sdtitles import get_folder_title
from pynicotine.sdtitles import get_full_song_title


class TitlesTest(TestCase):

    def _with_tags(self, tags):
        """tags: {file: (album artist, artist)}"""

        patcher = patch.object(sdtitles, "_read_artists", lambda file_path: tags.get(file_path, ("", "")))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_artist_from_folders(self):

        for folder_path, title in (
            ("music\\Maldonados\\2013 - Primeres entremaliadures", "Maldonados — Primeres entremaliadures"),
            ("@@abc\\Music\\Miles Davis\\Kind of Blue", "Miles Davis — Kind of Blue"),
            ("music\\Karnivool - Themata", "Karnivool — Themata"),
            ("music\\Pink Floyd\\The Wall\\CD2", "Pink Floyd — The Wall · CD2"),
            ("music\\Janet Jackson\\Runaway (1995)\\12 Vinyl 01", "Janet Jackson — Runaway (1995) · 12 Vinyl 01"),
        ):
            self.assertEqual(get_folder_title(folder_path), title)

    def test_unknown_artist_is_not_made_up(self):

        for folder_path, title in (
            ("music\\2013 - Primeres entremaliadures", "2013 - Primeres entremaliadures"),
            ("Shared by me\\Kind of Blue", "Kind of Blue"),
            ("music\\1. PUNK\\Kind of Blue", "Kind of Blue"),
            ("music\\V.A\\[2020] Summer", "[2020] Summer"),
            ("music\\The Wall\\CD2", "The Wall · CD2"),
        ):
            self.assertEqual(get_folder_title(folder_path), title)

        self.assertEqual(get_folder_title("music\\Album", folder_name="Where you keep it"), "Where you keep it")
        self.assertEqual(get_full_song_title("music\\Album\\01. Boy.mp3"), "Boy")

    def test_tags_before_folders(self):

        self._with_tags({"1": ("", "Maldonados"), "2": ("", "Maldonados"), "3": ("", "Maldonados & Co"),
                         "va": ("Various Artists", "Someone"), "a": ("", "A"), "b": ("", "B")})

        self.assertEqual(get_folder_title("music\\Best things\\2013 - Primeres", ["1", "2", "3"]),
                         "Maldonados — Primeres")
        self.assertEqual(get_folder_title("music\\maldonados - 2013 - Primeres", ["1"]), "Maldonados — Primeres")
        self.assertEqual(get_folder_title("music\\Live - Paris", ["1"]), "Maldonados — Live - Paris")

        # Compilations, whether the tags say so or not
        self.assertEqual(get_folder_title("music\\Best things\\2020 - Summer", ["va"]), "2020 - Summer")
        self.assertEqual(get_folder_title("music\\Best things\\2020 - Summer", ["a", "b"]), "2020 - Summer")

        # Files without tags don't count
        self.assertEqual(get_folder_title("music\\Maldonados\\2013 - Primeres", ["none"]), "Maldonados — Primeres")

    def test_song(self):

        self._with_tags({"va": ("Various Artists", "Someone"), "1": ("", "Maldonados")})

        self.assertEqual(get_full_song_title("music\\2020 - Summer\\03. Sun.mp3", "va"), "Someone — Sun")
        self.assertEqual(get_full_song_title("music\\X\\02. Maldonados - Lo Ves.mp3", "1"), "Maldonados — Lo Ves")
        self.assertEqual(get_full_song_title("music\\Karnivool\\2005 - Themata\\01 - 07 - Boy.mp3"), "Karnivool — Boy")
