# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The menus need a display")
class RecordMenuTest(TestCase):
    """The right-click menu of an album in Following and Users like you has only what you can do with it."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui import sddiscover

        self.sddiscover = sddiscover
        self.page = Mock()
        self.page.album_columns.shows_both = True

    def get_texts(self, names=("01 - Song.flac",), is_locked=False, can_download=True, is_asked=False):

        files = [SharedFile(1, name, 1024, name.rpartition(".")[2], FileAttributes()) for name in names]
        entry = Mock(username="anna", can_download=can_download, is_asked=is_asked, item={
            "folder": "Music\\Album", "files": files, "locked": is_locked,
            "audio_files": [file_data for file_data in files if file_data.path.endswith(".flac")]})

        with patch.object(self.sddiscover, "popup_actions") as popup_actions:
            self.sddiscover.PeopleRecords.on_record_menu(self.page, None, entry, 0, 0)

        return [[command[0] for command in section] for section in popup_actions.call_args.args[1]]

    def test_commands(self):

        place = [_("Show in their folders"), _("Copy slsk:// link")]

        self.assertEqual(self.get_texts(), [[_("Download record"), _("Download record to…")], place])
        self.assertEqual(self.get_texts(names=("Comic.cbr",)),
                         [[_("Download the folder"), _("Download the folder to…")], place])
        self.assertEqual(self.get_texts(is_locked=True), [[_("Request access")], place])
        self.assertEqual(self.get_texts(can_download=False), [[], place])
        self.assertEqual(self.get_texts(is_asked=True), [[], place])
        # You have some of it: the same as the button over its songs
        with patch.object(self.sddiscover.core, "ownedfiles", Mock(), create=True):
            self.assertEqual(self.get_texts(), [[_("Download what's missing"), _("Download what's missing to…")], place])

        # Their list isn't here, or they no longer share it
        self.assertEqual(self.get_texts(names=()), [[], []])

    def test_only_what_you_do_not_have_is_downloaded(self):
        """From its row or its menu, as from its songs. In the folder you choose, the record keeps its own."""

        files = [SharedFile(1, f"0{num} - Song.flac", 1024, "flac", FileAttributes()) for num in range(1, 4)]
        item = {"folder": "Music\\Album", "files": files, "audio_files": files, "locked": False}
        core = Mock()

        with patch.object(self.sddiscover, "core", core), patch.object(self.sddiscover, "show_download_note"):
            for missing, num_folder_songs in ((files[1:], 0), (None, 3)):
                core.downloads.enqueue_download.reset_mock()
                core.ownedfiles.get_missing_files.return_value = missing
                self.sddiscover.RecordRows.on_download_folder(None, "anna", item, download_folder_path="/chosen")
                calls = core.downloads.enqueue_download.call_args_list

                self.assertEqual([call.kwargs["size"] and call.kwargs["virtual_path"] for call in calls],
                                 [f"Music\\Album\\{file_data.path}" for file_data in missing or files])
                self.assertEqual({call.kwargs["num_folder_songs"] for call in calls}, {num_folder_songs})
                self.assertEqual({call.kwargs["folder_path"] for call in calls},
                                 {core.downloads.get_folder_destination.return_value})
