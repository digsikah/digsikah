# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch

from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile


def _create_files(folder_path, *names):
    return [SharedFile(1, f"{folder_path}\\{name}", 1024 ** 2, name.rpartition(".")[2], FileAttributes())
            for name in names]


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The folders need a display")
class FolderWithoutMusicTest(TestCase):
    """Some people share comics, books or programs: their folders are seen and downloaded as an album."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui import sdpersonprofile
        from pynicotine.gtkgui import sdrecordsongs

        self.sdpersonprofile = sdpersonprofile
        self.songs = sdrecordsongs.RecordSongs(None, None)

        for patcher in (
            patch.object(self.songs, "_is_owned", return_value=False),
            patch.dict(sdrecordsongs.config.sections, {"searches": {"sd_mark_owned": True}})
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def show(self, *names):

        files = _create_files("Comics\\Akira", *names)
        self.songs.show_record("anna", {
            "folder": "Comics\\Akira", "files": files, "locked": False,
            "audio_files": [file_data for file_data in files if file_data.path.endswith(".flac")]}, "Akira")

        label = self.songs.download_button.get_child().get_last_child().get_label()
        return self.songs.facts.get_text(), self.songs.download_button.get_visible(), label

    def test_its_files_are_there(self):

        self.assertEqual(self.show("Akira 01.cbr", "Akira 02.cbr"),
                         ("2 files · 2.00 MB", True, _("Download the folder")))
        self.assertTrue(self.show("01 - Kaneda.flac", "cover.jpg")[0].startswith("1 song"))
        self.assertEqual(self.show("01 - Kaneda.flac", "cover.jpg")[1:], (True, _("Download record")))
        self.assertFalse(self.show()[1])

    def test_an_author_of_books_is_not_an_artist(self):

        folders = {"Books\\Isaac Asimov\\Foundation (1951)": ["Foundation.epub"],
                   "Music\\Nina Simone\\Pastel Blues (1965)": ["01.flac", "02.flac"]}

        self.assertEqual(self.sdpersonprofile._count_artists(folders),  # pylint: disable=protected-access
                         {"Nina Simone": 2})

    def test_users_like_you_do_not_say_you_have_it_all(self):

        from types import SimpleNamespace
        from unittest.mock import Mock
        from pynicotine.gtkgui import sddiscover

        state = Mock()
        page = SimpleNamespace(folders_state=state)
        show = sddiscover.DiscoverPage._show_no_records  # pylint: disable=protected-access

        page.libraries = {"anna": {"public": {"Books\\Asimov": []}, "private": {}}}
        show(page, "anna")
        self.assertEqual(state.show_empty.call_args.args[0], "There's no music in their folders")

        page.libraries = {"anna": {"public": {}, "private": {}}}

        with patch("pynicotine.gtkgui.sdstatus.core") as mock_core:
            mock_core.users.watched = {}
            show(page, "anna")

        self.assertEqual(state.show_empty.call_args.args[0], "Their list is empty")

    def test_folders_are_not_called_albums_without_any_song(self):

        from types import SimpleNamespace
        from unittest.mock import Mock
        from pynicotine.gtkgui import sdfollowing

        page = SimpleNamespace(libraries={}, comparisons={})
        database = Mock()

        with patch.object(sdfollowing, "get_database", return_value=database):
            for saved, items, has_music in (
                # Without their list, what the last one said. If nobody knows, albums as always
                (None, None, True), (True, None, True), (False, None, False),
                # Their list has the last word
                (False, {"Music\\Air": {}}, True), (True, {}, False)
            ):
                with self.subTest(saved=saved, items=items):
                    database.has_followed_music.return_value = saved
                    page.libraries = {} if items is None else {"anna": {"public": [("Comics", [])], "private": []}}
                    page.comparisons = {"anna": {"items": items}}
                    self.assertIs(sdfollowing.FollowingPage.has_music(page, "anna"), has_music)

            # The list is here, but it isn't compared yet
            database.has_followed_music.return_value = False
            page.comparisons = {}
            self.assertIs(sdfollowing.FollowingPage.has_music(page, "anna"), False)

        self.assertEqual(sdfollowing.get_person_line(None, "anna", 7), "7 new albums")
        self.assertEqual(sdfollowing.get_person_line(None, "anna", 7, has_music=False), "7 new folders")
