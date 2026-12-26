# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.gtkgui.sdlayout import get_file_icon_name


class FileIconsTest(TestCase):

    def test_songs_have_a_note_and_the_rest_a_page(self):

        for basename in ("01. Song.mp3", "Song.FLAC"):
            self.assertEqual(get_file_icon_name(basename), "sd-music-note-symbolic")

        for basename in ("cover.jpg", "list.txt", "README"):
            self.assertEqual(get_file_icon_name(basename), "sd-document-symbolic")
