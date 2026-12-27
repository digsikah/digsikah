# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The list of rooms has hundreds of them: only the ones near the part you see are built, and opening Rooms again
doesn't build them again."""

import os

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock
from unittest.mock import patch

NUM_ROOMS = 700


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The chat module needs a display")
class LongRoomsListTest(TestCase):

    def setUp(self):

        from pynicotine.config import config
        from pynicotine.core import core
        from pynicotine.gtkgui import sdchat

        self.sdchat = sdchat
        chatrooms = Mock(pages={}, joined_rooms={}, private_rooms={}, GLOBAL_ROOM_NAME="Public ",
                         sd_revoked_rooms=set())
        users = Mock(login_status=sdchat.UserStatus.ONLINE)
        sections = {"souldigger": {"pinned_rooms": ["Room 5"], "muted_rooms": [], "room_history": {}}}

        for patcher in (patch.object(core, "chatrooms", chatrooms, create=True),
                        patch.object(core, "users", users, create=True),
                        patch.object(config, "sections", sections),
                        patch.object(sdchat, "rooms_like_your_shares", return_value=[]),
                        patch.object(sdchat, "side_column", side_effect=lambda child, *_args, **_kwargs: child)):
            patcher.start()
            self.addCleanup(patcher.stop)

        class Sidebar(sdchat.ChatSidebar):

            EXPLORE_WIDTH = 0

            def __init__(self):  # pylint: disable=super-init-not-called
                self.window = SimpleNamespace(chatrooms=chatrooms)
                self.is_compact = self._filling_rooms = False
                self._filter_text = ""
                self.chat_views = {}
                self._directory_rows = {}
                self._directory_version = 0
                self._directory_filtered = None
                self._directory_found = []
                self._room_list_since = None
                self._detail_room = None
                self._build_rooms_card()

            def _current(self):
                return ("nav", "rooms")

            def get_view(self):
                return "users"

        self.sidebar = Sidebar()
        self.sidebar.server_rooms = self.get_rooms()
        self.sidebar._fill_directory()  # pylint: disable=protected-access

    @staticmethod
    def get_rooms(extra_users=0):
        return [(1000 - i + extra_users, f"Room {i}", False) for i in range(NUM_ROOMS)]

    def get_rows(self):
        return dict(self.sidebar._directory_rows)  # pylint: disable=protected-access

    def get_names(self):

        names, index = [], 0

        while (row := self.sidebar.directory_list.get_row_at_index(index)) is not None:
            names.append(row.sd_room[0])
            index += 1

        return names

    def test_only_near_rooms_are_built(self):

        built = [row for row in self.get_rows().values() if row.get_child() is not None]

        self.assertEqual(len(self.get_rows()), NUM_ROOMS)
        self.assertLessEqual(len(built), self.sidebar.NEAR_ROOMS + 1)
        self.assertTrue(self.sidebar.rooms_left.get_visible())

        # The End key: all of them, and no empty room left
        self.sidebar._show_near_rooms(show_all=True)  # pylint: disable=protected-access
        self.assertTrue(all(row.get_child() is not None for row in self.get_rows().values()))
        self.assertFalse(self.sidebar.rooms_left.get_visible())

    def test_same_rows_when_filled_again(self):

        rows = self.get_rows()
        self.sidebar.server_rooms = self.get_rooms(extra_users=7)
        self.sidebar._fill_directory()  # pylint: disable=protected-access

        self.assertEqual(self.get_rows(), rows)
        self.assertIn("1,007", rows["Room 0"].sd_line_label.get_text().replace(".", ","))

    def test_changes(self):

        # The pinned one first, then by users
        self.assertEqual(self.get_names()[:3], ["Room 5", "Room 0", "Room 1"])

        self.sidebar.server_rooms = [(5000, "New", False)] + self.get_rooms()[1:]
        self.sdchat.config.sections["souldigger"]["pinned_rooms"] = []
        self.sidebar._fill_directory()  # pylint: disable=protected-access

        self.assertEqual(self.get_names()[:6], ["New", "Room 1", "Room 2", "Room 3", "Room 4", "Room 5"])
        self.assertEqual(len(self.get_names()), NUM_ROOMS)

    def test_search_reaches_rooms_far_down(self):

        self.sidebar._filter_text = "room 69"  # pylint: disable=protected-access
        self.sidebar._update_directory_state()  # pylint: disable=protected-access

        shown = [name for name, row in self.get_rows().items() if row.sd_is_near]
        self.assertEqual(shown, ["Room 69"] + [f"Room {i}" for i in range(690, 700)])
        self.assertFalse(self.sidebar.rooms_left.get_visible())


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The chat module needs a display")
class SameRowsTest(TestCase):
    """A row of Rooms, one of your users, of Discover and of Banned users are the same piece."""

    def test_same_place_for_the_name(self):

        from gi.repository import Gtk
        from pynicotine.gtkgui.sdlistdetail import PICTURE_GAP, picture_row_box, two_line_row
        from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar

        avatar = PersonAvatar("anna", size="small").widget
        box, texts, top = picture_row_box(avatar)
        row, title, line = two_line_row("sd-lock-symbolic", "indie", "12 users")
        with_picture, _title, _line = two_line_row(None, "pol", "", picture=PersonAvatar("pol", size="small").widget)

        for content in (box, row.get_child(), with_picture.get_child()):
            self.assertEqual(content.get_spacing(), PICTURE_GAP)
            self.assertEqual(content.get_margin_start(), 0)     # the air around it is in the CSS
            self.assertEqual(content.get_margin_top(), 0)

        self.assertIs(top.get_parent(), texts)
        self.assertIs(title.get_parent().get_parent(), line.get_parent())
        self.assertIsInstance(row.get_child().get_first_child(), Gtk.Image)
        self.assertIsInstance(with_picture.get_child().get_first_child(), Gtk.Overlay)
