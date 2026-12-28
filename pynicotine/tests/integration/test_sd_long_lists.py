# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import threading

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.events import events
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The lists need a display")
class LongListsTest(TestCase):
    """Some people share hundreds of thousands of files: comparing their list with yours can't stop the program."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui import sddiscover

        self.sddiscover = sddiscover
        self.shown = []
        self.from_thread = []
        self.arrived = threading.Event()

        def call_from_thread(callback, *args):
            self.from_thread.append((threading.current_thread(), callback, args))
            self.arrived.set()

        for patcher in (
            patch.object(sddiscover, "MANY_FOLDERS", 3),
            patch.object(sddiscover, "_get_own_library", return_value=({}, {})),
            patch.object(sddiscover, "call_from_thread", call_from_thread),
            patch.dict(sddiscover.config.sections, {"interests": {"likes": []}, "searches": {"sd_mark_owned": True}})
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.page = sddiscover.PeopleRecords()
        self.addCleanup(events._callbacks.clear)  # pylint: disable=protected-access
        self.page.requested.add("anna")

    def receive(self, num_folders):

        folders = [
            (f"Music\\Artist {number} - Album (2001)",
             [SharedFile(1, f"Music\\Artist {number} - Album (2001)\\01 - Song.mp3", 5, "mp3", FileAttributes())])
            for number in range(num_folders)]

        with patch.object(self.page, "_on_list_kept", self.shown.append):
            self.page.on_shared_file_list(SimpleNamespace(username="anna", public_folders=folders, private_folders=[]))

    def test_a_short_list_at_once(self):

        self.receive(2)

        self.assertEqual(self.shown, ["anna"])
        self.assertEqual(len(self.page.comparisons["anna"]["records"]["only"]), 2)

    def test_a_long_list_in_a_thread(self):

        self.receive(5)
        self.assertTrue(self.arrived.wait(10))
        self.assertEqual(self.shown, [])
        self.assertNotIn("anna", self.page.libraries)  # still on its way

        thread, callback, args = self.from_thread.pop()
        self.assertIsNot(thread, threading.current_thread())
        callback(*args)

        self.assertEqual(self.shown, ["anna"])
        self.assertEqual(len(self.page.comparisons["anna"]["records"]["only"]), 5)

    def test_one_that_was_asked_for_again_is_left(self):

        self.receive(5)
        self.assertTrue(self.arrived.wait(10))

        with patch.object(self.page, "_show_person", create=True):
            self.page._retry_person("anna")  # pylint: disable=protected-access

        _thread, callback, args = self.from_thread.pop()
        callback(*args)

        self.assertEqual(self.shown, [])
        self.assertNotIn("anna", self.page.libraries)

    def test_all_the_songs_of_a_record_you_have_are_yours(self):
        """You have the record with as many songs, but your files have other names."""

        from pynicotine.gtkgui.sdrecordsongs import RecordSongs
        from pynicotine.sdsources import count_own_records

        self.page.own_library = ({}, count_own_records([("Artist 0 - Album (2001)", "Artist 0", 1)]))
        self.receive(2)
        comparison = self.page.comparisons["anna"]
        self.assertEqual([item["artist"] for item in comparison["common"]], ["Artist 0"])

        songs = RecordSongs(None, None)

        for item, is_owned in ((comparison["common"][0], True), (comparison["only"][0], False)):
            songs.show_record("anna", item, "Album")
            self.assertEqual(songs.download_button.get_visible(), not is_owned)
            self.assertEqual(songs.facts.get_text().startswith("You have it"), is_owned)

    def test_the_oldest_lists_go_when_there_are_too_many(self):
        """Except the one you're looking at; the artists you both have stay on the row of who they were of."""

        library = {"public": [("Music", [None] * 4)], "private": []}
        self.page.selected_username = "bea"

        with patch.object(self.sddiscover, "MAX_KEPT_FILES", 10):
            for username in ("bea", "carla", "dani", "emma"):
                self.page.libraries[username] = library
                self.page.comparisons[username] = {}
                self.page.common_artists[username] = ["Nina Simone"]
                self.page.requested.add(username)

            self.page._forget_old_lists("emma")  # pylint: disable=protected-access

        self.assertEqual(list(self.page.libraries), ["bea", "dani", "emma"])
        self.assertNotIn("carla", self.page.requested)  # so it's asked for again
        self.assertIn("carla", self.page.common_artists)

    def test_the_minute_starts_again_while_it_comes(self):

        with patch.object(self.sddiscover, "GLib") as mock_glib:
            mock_glib.timeout_add_seconds.side_effect = [1, 2]
            self.page._start_list_timer("anna")  # pylint: disable=protected-access
            events.emit("shared-file-list-progress", "anna", None, 10, 100)
            events.emit("shared-file-list-progress", "pol", None, 10, 100)

            mock_glib.source_remove.assert_called_once_with(1)
            self.assertEqual(mock_glib.timeout_add_seconds.call_count, 2)

    def test_artists_in_common_are_said_the_same_way(self):
        """Before opening their folders (what the searches found) and after, one or many."""

        page = SimpleNamespace(
            common_artists={"bea": ["Naka"]}, _item_likes={}, downloaders={}, sources={},
            _get_status=lambda _username: 0, _get_artist_name=str.title,
            _set_reason=lambda _row, reason: said.append(reason))
        row = SimpleNamespace(sd_logo=Mock(), sd_avatar=Mock())
        said = []

        with patch.object(self.sddiscover, "core"), patch.dict(
                self.sddiscover.config.sections, {"souldigger": {"likes_names": {}}}):
            for username, matches in (
                    ("anna", ["mediks"]), ("anna", ["mediks", "joost", "inna", "aqua"]), ("bea", ["inna"])):
                row.sd_username = username
                self.sddiscover.DiscoverPage._update_person_row(page, row, matches)  # pylint: disable=protected-access

        self.assertEqual(said, ["1 artist in common: Mediks", "4 artists in common: Mediks, Joost, Inna",
                                "1 artist in common: Naka"])
