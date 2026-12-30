# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.transfers import Transfer
from pynicotine.transfers import TransferStatus


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The bell needs a display")
class BellFolderTest(TestCase):
    """A click on "Download finished" in the bell."""

    def test_rows_without_a_file(self):
        """The rows of a person and of an album are finished too, and they have no file to look for."""

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.sdbell import ActivityBell
        from pynicotine.gtkgui.transfers import TransferParent

        rows = {
            "user": TransferParent("anna", status=TransferStatus.FINISHED),
            "album": TransferParent("anna", folder_path="/other", status=TransferStatus.FINISHED),
            "song": Transfer("anna", "Music\\song.flac", "/other", 1, status=TransferStatus.FINISHED)
        }
        tree_view = Mock(iterators={key: key for key in rows})
        tree_view.get_row_value.side_effect = lambda iterator, _column: rows[iterator]
        bell = SimpleNamespace(window=Mock(downloads=Mock(tree_view=tree_view)))

        with patch("pynicotine.gtkgui.sdbell.core") as mock_core:
            mock_core.downloads.get_current_download_file_path.side_effect = (
                lambda transfer: "/moved/" + transfer.virtual_path.rpartition("\\")[-1])
            ActivityBell.show_download_folder(bell, "/moved")

        tree_view.select_row.assert_called_once_with("song")


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The bell needs a display")
class BellRowsTest(TestCase):
    """The list isn't made again under the pointer: what changes, changes in its row."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.sdbell import ActivityBell

        self.items = [self.create_item(5, "anna"), self.create_item(4, "bob"),
                      self.create_item(3, "", kind="done"), self.create_item(2, "carl")]
        self.core = Mock(souldigger=None)
        self.core.activity.get_items.side_effect = lambda: [dict(item) for item in self.items]
        self.core.activity.count_new.return_value = 0

        for target in (patch("pynicotine.gtkgui.sdbell.core", self.core), patch("pynicotine.gtkgui.sdbell.events"),
                       patch("pynicotine.gtkgui.sdbell.is_do_not_disturb", return_value=False)):
            target.start()
            self.addCleanup(target.stop)

        self.bell = ActivityBell(Mock())
        self.bell.populate()

    @staticmethod
    def create_item(item_id, user, kind="leech"):
        return {"id": item_id, "time": 1000000000, "kind": kind, "seen": False,
                "data": {"user": user, "files": 0, "title": "Mezzanine"}}

    def get_rows(self):
        return [row for row in self.bell.list_box if row.sd_key[0] != "day"]

    def test_reading_keeps_the_rows(self):

        rows = self.get_rows()
        self.assertEqual([row.sd_key for row in rows], [("item", 3), ("group", 2)])
        self.assertTrue(rows[1].sd_button.sd_dot.has_css_class("sd-unseen-dot"))

        for item in self.items:
            item["seen"] = item["kind"] == "leech"

        self.bell.on_activity_seen()
        self.assertEqual(self.get_rows(), rows)
        self.assertFalse(rows[1].sd_button.sd_dot.has_css_class("sd-unseen-dot"))
        self.assertTrue(rows[0].sd_dot.has_css_class("sd-unseen-dot"))

    def test_uploads_denied_once_a_day_and_last(self):

        for item in self.items[2:]:
            item["time"] -= 86400

        self.items += [self.create_item(1, "", kind="done")]
        self.items[-1]["time"] -= 86400
        groups = self.bell.group_items(self.items)
        self.assertEqual([[item["id"] for item, _text in group] for _day, group in groups], [[5, 4], [3], [1], [2]])

    def test_open_group_stays_open_when_one_more_comes(self):

        from gi.repository import Gtk

        rows = self.get_rows()
        rows[1].sd_button.emit("clicked")
        people = list(rows[1].sd_people)
        self.items.insert(0, self.create_item(6, "dora"))
        self.bell.populate()

        self.assertEqual(self.get_rows(), rows)
        self.assertEqual(list(rows[1].sd_people)[1:], people)
        self.assertEqual(self.bell.expanded_groups, {2})
        self.assertTrue(rows[1].sd_people.get_ancestor(Gtk.Revealer).get_reveal_child())
        self.assertIn("4", rows[1].sd_button.sd_title.get_text())

    def test_double_click_on_a_group_opens_nobody(self):

        from gi.repository import Gtk

        group = self.get_rows()[1]
        person = group.sd_people.get_first_child()
        revealer = group.sd_people.get_ancestor(Gtk.Revealer)
        revealer.get_child_revealed = lambda: False

        with patch.object(self.bell, "show_person") as show_person:
            group.sd_button.emit("clicked")
            person.emit("clicked")
            show_person.assert_not_called()

            revealer.get_child_revealed = lambda: True
            person.emit("clicked")
            show_person.assert_called_once_with("anna")

    def test_a_long_group_opens_with_the_last_people(self):

        from pynicotine.gtkgui.sdbell import MAX_PEOPLE

        # One more than it shows has a row of its own, instead of "Show 1 more"
        for num_people, num_more in ((MAX_PEOPLE + 1, 0), (MAX_PEOPLE + 7, 7)):
            self.items = [self.create_item(i, f"user{i}") for i in range(num_people, 0, -1)]
            self.bell.populate()
            group = self.get_rows()[0]
            self.assertEqual(len(list(group.sd_people)), num_people - num_more)
            self.assertEqual(len(list(group.sd_more_people)), num_more)
            self.assertEqual(group.sd_more_line.get_reveal_child(), num_more > 0)

        self.assertIn("7", group.sd_more_button.get_label())
        group.sd_button.emit("clicked")
        group.sd_more_button.emit("clicked")
        self.assertTrue(group.sd_is_whole)
        self.assertFalse(group.sd_more_line.get_reveal_child())

        # Another notice doesn't fold it again, and reading reaches those that were hidden
        self.items.insert(0, self.create_item(50, "dora"))
        self.bell.populate()
        self.assertFalse(group.sd_more_line.get_reveal_child())
        self.assertEqual(len(list(group.sd_more_people)), 8)

        for item in self.items:
            item["seen"] = True

        self.bell.on_activity_seen()
        self.assertTrue(all(person.sd_is_seen for person in group.sd_more_people))

        # Closed and opened, it starts with the last ones
        group.sd_button.emit("clicked")
        group.sd_button.emit("clicked")
        self.assertFalse(group.sd_is_whole)
        self.assertTrue(group.sd_more_line.get_reveal_child())

    def test_songs_of_a_person(self):

        songs = ["Loca", "Whenever", "Suerte"]
        self.assertIsNone(self.bell._create_person_songs([]))  # pylint: disable=protected-access

        for num_songs in (1, 3):
            line = self.bell._create_person_songs(songs[:num_songs])  # pylint: disable=protected-access
            labels = [label.get_text() for label in line]
            self.assertEqual(labels[0], "Loca")
            self.assertEqual(len(labels), min(num_songs, 2))

        self.assertIn("2", labels[1])
        self.assertEqual(line.get_tooltip_text(), "\n".join(songs))

    def test_what_is_gone_leaves_and_the_order_holds(self):

        kept = self.get_rows()[0]
        self.items = [self.create_item(7, "", kind="done"), self.items[2]]
        self.bell.populate()
        rows = self.get_rows()
        self.assertEqual([row.sd_key for row in rows], [("item", 7), ("item", 3)])
        self.assertIs(rows[1], kept)

        self.items = []
        self.bell.populate()
        self.assertEqual([row.sd_key for row in self.bell.list_box], [("empty",)])

    def test_many_notices_come_a_few_at_a_time(self):

        from gi.repository import GLib
        from pynicotine.gtkgui.sdbell import NUM_FIRST_ROWS

        self.items = [self.create_item(i, "", kind="done") for i in range(100, 0, -1)]
        self.bell.populate()
        self.assertLess(len(list(self.bell.list_box)), NUM_FIRST_ROWS + 5)

        while self.bell.fill_id is not None:
            GLib.MainContext.default().iteration(True)

        self.assertEqual([row.sd_key[1] for row in self.get_rows()], list(range(100, 0, -1)))
