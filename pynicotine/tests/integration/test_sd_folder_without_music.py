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
                         ("2 files", True, _("Download")))
        self.assertTrue(self.show("01 - Kaneda.flac", "cover.jpg")[0].startswith("1 song"))
        self.assertEqual(self.show("01 - Kaneda.flac", "cover.jpg")[1:], (True, _("Download")))
        self.assertFalse(self.show()[1])

    def _get_rows(self):

        rows = []
        index = 0

        while (row := self.songs.song_list.get_row_at_index(index)) is not None:
            first = row.get_child().get_first_child()
            title = first.get_next_sibling().get_first_child()
            rows.append((first.get_text() if hasattr(first, "get_text") else None, title.get_text()))
            index += 1

        return rows

    def test_songs_have_their_number_and_title(self):

        self.show("01 - Kaneda.flac", "02 - Tetsuo.flac")
        self.assertEqual(self._get_rows(), [("1", "Kaneda"), ("2", "Tetsuo")])
        self.show("Akira 01.cbr", "Akira 02.cbr", "Akira 03.cbr")
        self.assertEqual(self._get_rows(), [(None, f"Akira 0{num}.cbr") for num in range(1, 4)])

    def test_only_what_you_do_not_have_is_downloaded(self):

        downloads = []
        self.songs._on_download = lambda *args: downloads.append(args)  # pylint: disable=protected-access
        self.songs._is_owned.side_effect = lambda file_data: "Kaneda" in file_data.path  # pylint: disable=no-member
        facts, is_visible, label = self.show("01 - Kaneda.flac", "02 - Tetsuo.flac", "03 - Kei.flac")

        self.assertEqual((self.songs.status.get_text(), facts), ("You have 1 of 3 songs", " · 2.00 MB missing"))
        self.assertEqual((is_visible, label), (True, "Download the other 2"))
        self.songs.download_button.emit("clicked")
        self.assertEqual([file_data.path.rpartition("\\")[2] for file_data in downloads[0][3]],
                         ["02 - Tetsuo.flac", "03 - Kei.flac"])

        # The next one, that you don't have at all, is downloaded whole
        self.songs._is_owned.side_effect = None  # pylint: disable=no-member
        self.show("01 - Kaori.flac", "cover.jpg")
        self.songs.download_button.emit("clicked")
        self.assertIsNone(downloads[1][3])

    def test_quality_and_size_only_without_the_list(self):

        self.assertNotIn("MB", self.show("01 - Kaneda.flac")[0])
        self.songs.set_alone(True)
        self.assertIn("1.00 MB", self.songs.facts.get_text())
        self.songs.set_alone(False)
        self.assertNotIn("MB", self.songs.facts.get_text())

    def test_the_whole_album_opens_your_copy(self):

        from types import SimpleNamespace
        from pynicotine.gtkgui import sdrecordsongs

        opened = []
        self.songs._on_open_own = opened.append  # pylint: disable=protected-access
        self.songs._is_owned.return_value = True  # pylint: disable=no-member
        owned_files = SimpleNamespace(find_folder_file=lambda _files: "/music/Akira/01.flac")

        with patch.object(sdrecordsongs.core, "ownedfiles", owned_files, create=True):
            facts, can_download, _label = self.show("01 - Kaneda.flac", "02 - Tetsuo.flac")
            self.assertTrue(facts.startswith(" · 2 songs"))
            self.assertEqual((self.songs.status.get_text(), can_download), ("You have it", False))
            self.songs.own_button.emit("clicked")
            self.assertEqual(opened, ["/music/Akira/01.flac"])

            # Not shared now: there's nothing to open
            owned_files.find_folder_file = lambda _files: None
            self.show("01 - Kaneda.flac")
            self.assertFalse(self.songs.own_button.get_visible())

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
