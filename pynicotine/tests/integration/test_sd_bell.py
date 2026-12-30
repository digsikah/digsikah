# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import time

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

    def test_a_suspicious_file(self):
        """Of several with the same name, the one of that person and folder."""

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.sdbell import ActivityBell
        from pynicotine.gtkgui.transfers import TransferParent

        rows = {
            "album": TransferParent("anna", folder_path="/other"),
            "other person": Transfer("bob", "Music\\Roots\\01.flac", "/other", 1),
            "other folder": Transfer("anna", "Music\\Dub\\01.flac", "/other", 1),
            "song": Transfer("anna", "Music\\Roots\\01.flac", "/other", 1)
        }
        tree_view = Mock(iterators={key: key for key in rows})
        tree_view.get_row_value.side_effect = lambda iterator, _column: rows[iterator]
        bell = SimpleNamespace(window=Mock(downloads=Mock(tree_view=tree_view)))
        ActivityBell.show_download_file(bell, "anna", "Roots", "01.flac")
        tree_view.select_row.assert_called_once_with("song")

        # Cleared from the list
        tree_view.select_row.reset_mock()
        ActivityBell.show_download_file(bell, "anna", "Roots", "02.flac")
        tree_view.select_row.assert_not_called()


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

        self.unread = []
        self.bell = ActivityBell(Mock())
        self.bell.window.sd_chrome.chat_sidebar.get_unread.side_effect = lambda: self.unread
        self.bell.populate()

    @staticmethod
    def create_item(item_id, user, kind="leech"):
        return {"id": item_id, "time": time.time(), "kind": kind, "seen": False,
                "data": {"user": user, "files": 0, "title": "Mezzanine"}}

    def get_keys(self):
        """Of the notices, without the titles and the lines between them."""
        return [row.sd_key for row in self.bell.list_box if hasattr(row, "sd_item_ids")]

    def test_reading_keeps_the_rows(self):

        rows = list(self.bell.list_box)
        self.assertEqual([row.sd_key for row in rows], [("denied",), ("line", ("item", 3)), ("item", 3)])
        self.assertTrue(rows[0].sd_dot.has_css_class("sd-unseen-dot"))

        for item in self.items:
            item["seen"] = item["kind"] == "leech"

        self.bell.on_activity_seen()
        self.assertEqual(list(self.bell.list_box), rows)
        self.assertFalse(rows[0].sd_dot.has_css_class("sd-unseen-dot"))
        self.assertTrue(rows[2].sd_dot.has_css_class("sd-unseen-dot"))

    def test_only_a_few_and_the_requests_first(self):

        self.items = [self.create_item(i, "", kind="done") for i in range(20, 1, -1)]
        self.items.append(self.create_item(1, "", kind="request"))
        self.items[-1]["data"]["request_id"] = 1
        self.core.souldigger = Mock()
        self.core.souldigger.db.get_access_request.return_value = {"state": "pending", "username": "anna"}
        self.bell.populate()
        self.assertEqual(self.get_keys(), [("item", i) for i in (1, 20, 19, 18, 17)])
        self.assertEqual(sum(row.sd_key[0] == "title" for row in self.bell.list_box), 2)

        # Without anything to do, one group, and it needs no title
        self.core.souldigger.db.get_access_request.return_value = {"state": "answered", "username": "anna"}
        self.bell.populate()
        self.assertEqual(self.get_keys(), [("item", i) for i in (20, 19, 18, 17, 16)])
        self.assertFalse(any(row.sd_key[0] == "title" for row in self.bell.list_box))

    def test_what_waits_leaves_room_for_the_rest(self):

        self.items = [self.create_item(i, "", kind="wish") for i in range(20, 10, -1)]
        self.items += [self.create_item(i, "", kind="done") for i in (3, 2, 1)]
        self.bell.populate()
        self.assertEqual(self.get_keys(), [("item", i) for i in (20, 19, 18, 3, 2)])

        # A wish that you've seen is one more thing that happened
        for item in self.items:
            item["seen"] = True

        self.bell.populate()
        self.assertEqual(self.get_keys(), [("item", i) for i in (20, 19, 18, 17, 16)])

    def test_a_message_until_you_read_it(self):
        """One line for each person, with what the notice of the ones that came while you were away says."""

        self.items = [self.create_item(3, "", kind="done"), self.create_item(2, "anna", kind="pm")]
        self.unread = [("anna", time.time() - 60, "hello?", 2), ("bob", time.time() - 120, "hi", 1)]
        self.bell.populate()
        self.assertEqual(self.get_keys(), [("item", ("pm", "anna")), ("item", ("pm", "bob")), ("item", 3)])
        row = list(self.bell.list_box)[1]
        self.assertEqual(row.sd_detail.get_text(), "2 unread messages · hello?")

        # Marking the rest as read doesn't read a message
        self.items[0]["seen"] = True
        self.bell.on_activity_seen()
        self.assertTrue(row.sd_dot.has_css_class("sd-unseen-dot"))
        self.assertFalse(self.bell.read_button.get_sensitive())

        self.bell.on_item_clicked(row)
        self.assertEqual(list(self.core.activity.mark_seen.call_args.args[0]), [2])
        self.core.privatechat.show_user.assert_called_once_with("anna")

        self.unread = []
        self.bell.populate()
        self.assertEqual(self.get_keys(), [("item", 3), ("item", 2)])
        self.assertFalse(any(button.sd_dot.has_css_class("sd-unseen-dot")
                             for button in self.bell._get_item_buttons()))  # pylint: disable=protected-access

    def test_every_kind_says_who_and_what(self):

        for kind, data, texts in (
            ("wish", {"label": "Kind of Blue", "users": 3}, ("Kind of Blue", "Wish found · 3 users have it")),
            ("wish_done", {"query": "Kind of Blue"}, ("Kind of Blue", "Wish downloaded")),
            ("pm", {"user": "anna", "count": 2}, ("anna", "2 private messages while you were away")),
            ("access_granted", {"user": "anna", "folder": "Dub"}, ("anna", "Unlocked “Dub” for you")),
            ("locked_download", {"user": "anna", "folder": "Dub"}, ("anna", "Downloaded “Dub” · locked")),
            ("music", {"artist": "Tubby", "title": "Roots"}, ("Tubby", "New music: “Roots”")),
            ("check", {"file": "1.flac", "folder": "Dub", "result": "suspect"}, ("1.flac", "Suspicious FLAC · Dub")),
            ("follow", {"user": "anna"}, ("anna", "Started following you")),
            ("version", {"version": "2.0"}, ("Digsikah 2.0", "New version")),
            ("done", {"title": "Roots", "is_album": True}, ("Roots", "Album finished"))
        ):
            self.assertEqual(self.bell.get_short_text({"kind": kind, "data": data}), texts)

        self.core.activity.get_folder_error_text.return_value = ("Can't save <here> & there", "Look at “D:\\M”")
        self.assertEqual(self.bell.get_short_text({"kind": "disk", "data": {}, "time": 1}),
                         ("Can't save <here> & there", "Look at “D:⁠\\M”"))

    def test_albums_of_an_artist_in_one_line(self):

        self.items = [self.create_item(i, "", kind="done") for i in (3, 2, 1)]

        for item, title in zip(self.items, ("Tubby — Roots", "Other — Roots", "Tubby — Dub")):
            item["data"].update(title=title, is_album=True)

        self.bell.populate()
        first, _line, second = self.bell.list_box
        self.assertEqual((first.sd_key[:2], second.sd_key), (("albums", "Tubby"), ("item", 2)))
        self.assertEqual(first.sd_item_ids, {3, 1})
        self.assertIn("Roots, Dub", first.sd_detail.get_text())

    def test_new_followers_of_a_day_in_one_line(self):

        self.items = [self.create_item(i, user, kind="follow")
                      for i, user in ((4, "anna"), (3, "bob"), (2, "carl"), (1, "dora"))]
        self.items[-1]["time"] -= 86400
        self.bell.populate()
        first, _line, second = self.bell.list_box
        self.assertEqual((first.sd_key[0], second.sd_key), ("followers", ("item", 1)))
        self.assertEqual(first.sd_item_ids, {4, 3, 2})
        self.assertEqual((first.sd_title.get_text(), first.sd_detail.get_text()),
                         ("anna, bob and 1 more", "They started following you"))

        self.items.pop(0)
        self.bell.populate()
        self.assertEqual(self.bell.list_box.get_first_child().sd_title.get_text(), "bob, carl")

    def test_a_new_follower_opens_their_page(self):

        self.bell.show_person = Mock()
        self.bell.get_action(self.create_item(1, "anna", kind="follow"))()
        self.bell.show_person.assert_called_once_with("anna")

    def test_uploads_denied_of_long_ago_stay_in_the_page(self):

        for item in self.items:
            item["time"] -= 2 * 86400

        self.bell.populate()
        self.assertEqual(self.get_keys(), [("item", 3)])

    def test_what_is_gone_leaves_and_the_order_holds(self):

        kept = self.bell.list_box.get_last_child()
        self.items = [self.create_item(7, "", kind="done"), self.items[2]]
        self.bell.populate()
        self.assertEqual(self.get_keys(), [("item", 7), ("item", 3)])
        self.assertIs(self.bell.list_box.get_last_child(), kept)
        self.assertTrue(self.bell.all_button.get_visible())

        self.items = []
        self.bell.populate()
        self.assertEqual([row.sd_key for row in self.bell.list_box], [("empty",)])
        self.assertFalse(self.bell.all_button.get_visible())


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The page needs a display")
class ActivityPageTest(TestCase):
    """The page behind the bell: every notice, by days, without making the list again under the pointer."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.sdactivitypage import ActivityPage
        from pynicotine.gtkgui.sdbell import ActivityBell

        create_item = BellRowsTest.create_item
        self.items = [create_item(5, "anna"), create_item(4, "bob"), create_item(3, "", kind="done"),
                      create_item(2, "carl"), create_item(1, "", kind="music")]
        self.items[-1]["data"] = {"artist": "Tubby", "title": "Roots"}
        self.items[-1]["time"] -= 86400
        self.core = Mock(souldigger=None)
        self.core.activity.get_items.side_effect = lambda: [dict(item) for item in self.items]
        self.core.activity.count_new.return_value = 0
        self.core.activity.db.get_recent_download_paths.return_value = []
        self.core.downloads.transfers = {}

        for target in (patch("pynicotine.gtkgui.sdbell.core", self.core), patch("pynicotine.gtkgui.sdbell.events"),
                       patch("pynicotine.gtkgui.sdactivitypage.core", self.core),
                       patch("pynicotine.gtkgui.sdactivitypage.events"),
                       patch("pynicotine.gtkgui.sdactivitytile.core", self.core),
                       patch("pynicotine.gtkgui.sdbell.is_do_not_disturb", return_value=False)):
            target.start()
            self.addCleanup(target.stop)

        bell = ActivityBell(Mock())
        bell.window.sd_chrome.chat_sidebar.get_unread.return_value = []
        self.page = ActivityPage(bell)
        self.page.refresh()

    def get_ids(self):

        rows = list(self.page._get_rows())  # pylint: disable=protected-access
        return [[row.sd_key[0] for row in rows if row.get_parent() is card.sd_list] for card in self.page.days_box]

    def fill(self):

        from gi.repository import GLib

        while self.page.fill_id is not None:
            GLib.MainContext.default().iteration(True)

    def test_days_and_uploads_denied(self):

        self.assertEqual(self.get_ids(), [[3, "denied"], [1]])
        row = list(self.page._get_rows())[1]  # pylint: disable=protected-access
        self.assertEqual(row.sd_title.get_text(), "Uploads denied to 3 users")
        self.assertEqual(row.sd_detail.get_text(), "anna, bob, carl")

        self.items = [item for item in self.items if item["data"].get("user") not in {"bob", "carl"}]
        self.page.refresh()
        self.assertEqual(row.sd_title.get_text(), "Uploads denied to anna")

        self.items = [item for item in self.items if item["kind"] != "leech"]
        self.page.refresh()
        self.assertEqual(self.get_ids(), [[3], [1]])

    def test_what_you_answered(self):

        database = Mock()
        self.core.souldigger = Mock(db=database)
        self.items = [BellRowsTest.create_item(1, "", kind="request")]
        self.items[0]["data"] = {"request_id": 1, "title": "Dub"}
        request = {"id": 1, "state": "pending", "username": "anna", "message": "please"}
        database.get_access_request.return_value = request
        self.page.refresh()
        row = next(self.page._get_rows())  # pylint: disable=protected-access
        self.assertEqual((row.sd_title.get_text(), row.sd_detail.get_text(), row.sd_button.get_visible()),
                         ("anna asks you for access to “Dub”", "please", True))

        request["state"] = "answered"

        for results, text in ((("granted",), "You gave them access"), (("denied",), "You didn't give them access"),
                              (("granted", "denied"), "You gave them access to a part")):
            database.get_access_request_items.return_value = [{"result": result} for result in results]
            self.page.refresh()
            self.assertEqual((row.sd_title.get_text(), row.sd_detail.get_text(), row.sd_button.get_visible()),
                             ("anna asked you for access to “Dub”", text, False))

    def test_the_day_goes_above_in_a_narrow_window(self):

        day = self.page.days_box.get_first_child()

        for width, is_wide in ((500, False), (3000, True)):
            self.page.on_width(width)
            self.assertEqual((day.sd_side_title.get_visible(), day.sd_top_title.get_visible()), (is_wide, not is_wide))

    def test_the_menu_of_a_person(self):
        """Right click on a message of theirs."""

        self.items.append(BellRowsTest.create_item(0, "dora", kind="pm"))
        target = "pynicotine.gtkgui.sdactivitypage.add_person_menu"

        with patch(target) as add_menu:
            self.page.refresh()
            get_username = add_menu.call_args.args[2]

        self.assertEqual(add_menu.call_count, 1)
        self.assertEqual(get_username(), "dora")

    def test_one_more_keeps_the_others(self):

        rows = list(self.page._get_rows())  # pylint: disable=protected-access
        self.items.insert(0, BellRowsTest.create_item(6, "", kind="done"))
        self.page.refresh()
        self.assertEqual(self.get_ids(), [[6, 3, "denied"], [1]])
        self.assertEqual(list(self.page._get_rows())[1:], rows)  # pylint: disable=protected-access

        self.items = self.items[-1:]
        self.page.refresh()
        self.assertEqual(self.get_ids(), [[1]])
        self.assertIs(next(self.page._get_rows()), rows[-1])  # pylint: disable=protected-access

    def test_filters(self):

        for filter_id, shown in (("downloads", [True, False]), ("wishes", [False, True]), ("users", [True, False]),
                                 ("all", [True, True])):
            self.page.on_filter(None, filter_id)
            self.assertEqual([card.get_visible() for card in self.page.days_box], shown)
            self.assertEqual(self.page.empty_card.get_visible(), not any(shown))
            self.assertEqual([key for key, button in self.page.filter_buttons.items() if button.get_active()],
                             [filter_id])

    def test_many_notices_come_a_few_at_a_time(self):

        from pynicotine.gtkgui.sdactivitypage import NUM_FIRST_ROWS

        self.items = [BellRowsTest.create_item(i, "", kind="done") for i in range(100, 0, -1)]
        self.page.on_filter(None, "wishes")
        self.page.refresh()
        self.assertLess(len(self.get_ids()[0]), NUM_FIRST_ROWS + 5)
        self.fill()
        self.assertEqual(self.get_ids(), [list(range(100, 0, -1))])
        # The ones that came later follow the filter too
        self.assertFalse(any(row.get_visible() for row in self.page._get_rows()))  # pylint: disable=protected-access

    def test_who_it_came_from(self):

        self.items[2]["data"].update(path="/m/roots", is_album=True, num_songs=2)
        paths = self.core.activity.db.get_recent_download_paths
        rows = [{"username": "anna", "virtual_path": "x", "local_path": f"/m/roots/{i}.flac", "quality": "16/44100"}
                for i in range(2)]
        paths.return_value = rows
        self.page.refresh()
        self.assertIn("anna", next(self.page._get_rows()).sd_detail.get_text())  # pylint: disable=protected-access

        # From two people, nobody in particular
        rows[1]["username"] = "bob"
        self.page.refresh()
        detail = next(self.page._get_rows()).sd_detail.get_text()  # pylint: disable=protected-access
        self.assertNotIn("anna", detail)
        self.assertNotIn("bob", detail)
