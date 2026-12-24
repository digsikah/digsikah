# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The chat module needs a display")
class RoomsLikeYourSharesTest(TestCase):
    """Like what you share in Find a room."""

    def rooms(self, counts, rooms):

        from pynicotine.gtkgui import sdchat

        with patch.object(sdchat._OwnShareWords, "get", return_value=counts):  # pylint: disable=protected-access
            return [name for name, _word, _num in sdchat.rooms_like_your_shares(rooms)]

    def test_two_words_need_both(self):
        counts = {"hop": 20, "soul": 9}
        rooms = [(40, "Hip Hop", False), (30, "Trip-Hop", False), (12, "Soul", False)]
        self.assertEqual(self.rooms(counts, rooms), ["Soul"])

    def test_two_words_both_match(self):
        counts = {"hip": 5, "hop": 20}
        self.assertEqual(self.rooms(counts, [(40, "Hip Hop", False)]), ["Hip Hop"])

    def test_stop_words_dont_count(self):
        counts = {"jazz": 7}
        self.assertEqual(self.rooms(counts, [(10, "Jazz Lovers", False)]), ["Jazz Lovers"])

    def test_near_empty_rooms_and_capitals(self):
        counts = {"dance": 4}
        rooms = [(3, "House", False), (8, "dance", False), (20, "Dance", False)]
        self.assertEqual(self.rooms(counts, rooms), ["Dance"])


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The chat module needs a display")
class RoomsListTest(TestCase):
    """The list of rooms, filled again when you join or leave one."""

    def test_can_be_filled_more_than_once(self):

        from pynicotine.gtkgui import sdchat

        sidebar = Mock(_refill_id=None)

        with patch.object(sdchat.GLib, "idle_add", return_value=7) as idle_add:
            for _time in range(2):
                sdchat.ChatSidebar._queue_fill_directory(sidebar)  # pylint: disable=protected-access
                sdchat.ChatSidebar._fill_directory_idle(sidebar)  # pylint: disable=protected-access

        self.assertEqual(idle_add.call_count, 2)


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The chat module needs a display")
class RoomHeaderTest(TestCase):
    """The header of a room is like the one of a conversation."""

    def test_same_header(self):

        from pynicotine.gtkgui.sdchat import create_chat_header

        room, room_info = create_chat_header("indie", icon_name="sd-chat-symbolic")
        person, person_info = create_chat_header("anna", username="anna")

        self.assertEqual(room.get_css_classes(), person.get_css_classes())
        self.assertEqual(room.get_spacing(), person.get_spacing())
        self.assertEqual(room_info.get_css_classes(), person_info.get_css_classes())
        self.assertIs(room_info.get_parent(), room.get_last_child())
        self.assertIs(person_info.get_parent(), person.get_last_child())

    def test_same_header_in_discover_and_rooms(self):
        """The box on the right of Discover, Following and Rooms has that header too, and is never too wide."""

        from gi.repository import Gdk, GLib, Gtk
        from pynicotine.gtkgui.sddiscover import PersonHead
        from pynicotine.gtkgui.sdlistdetail import DETAIL_MAX_WIDTH, DetailCard, detail_width
        from pynicotine.gtkgui.widgets.theme import get_ui_scale

        head = PersonHead(lambda *_args: None)
        detail = DetailCard()

        self.assertEqual(head.widget.get_css_classes(), detail.header.get_css_classes())
        self.assertFalse(detail.header.get_visible())

        # Join is always the button of the empty page: in the middle, or at the foot of what you saw there
        joined = []
        detail.show_item("indie", "167 users", "Join to see", "Soulseek doesn't say", "Join",
                         lambda: joined.append("indie"))
        self.assertTrue(detail.header.get_visible())
        self.assertEqual(detail.title.get_text(), "indie")
        self.assertFalse(detail.section.get_visible())
        self.assertTrue(detail.state.icon.get_visible())
        self.assertTrue(detail.state.widget.get_vexpand())
        self.assertTrue(detail.state.button.has_css_class("suggested-action"))
        detail.state.button.emit("clicked")
        self.assertEqual(joined, ["indie"])

        detail.show_item("indie", "167 users", "Join to see", "", "Join", lambda: None, section=("Seen", "Saved"))
        self.assertTrue(detail.section.get_visible())
        self.assertTrue(detail.state.button.get_visible())
        self.assertFalse(detail.state.icon.get_visible())
        self.assertFalse(detail.state.widget.get_vexpand())

        detail.show_nothing("Pick a room")
        self.assertFalse(detail.header.get_visible())
        self.assertFalse(detail.section.get_visible())
        self.assertFalse(detail.state.button.get_visible())
        self.assertTrue(detail.state.icon.get_visible())

        detail.show_nothing("")
        self.assertFalse(detail.state.widget.get_visible())

        # A big picture of theirs doesn't make the header taller
        pixels = GLib.Bytes.new(bytes(1000 * 1000 * 3))
        texture = Gdk.MemoryTexture.new(1000, 1000, Gdk.MemoryFormat.R8G8B8, pixels, 3000)
        head.widget.set_visible(True)

        with patch("pynicotine.gtkgui.sdusers.get_ban_text", return_value=None):
            head.show_person("anna", status=None, line=("Online now", None), picture=None, buttons=Gtk.Box())
            height = head.widget.measure(Gtk.Orientation.VERTICAL, -1)[1]
            head.show_person("anna", status=None, line=("Online now", None),
                             picture=Gtk.Picture(paintable=texture), buttons=Gtk.Box())

        self.assertEqual(head.widget.measure(Gtk.Orientation.VERTICAL, -1)[1], height)

        content = Gtk.Box()
        box = detail_width(content)
        window = Gtk.Window(child=box, default_width=DETAIL_MAX_WIDTH * 2)
        window.present()
        box.allocate(DETAIL_MAX_WIDTH * 2, 100, -1, None)
        self.assertEqual(content.get_width(), int(DETAIL_MAX_WIDTH * get_ui_scale()))
        window.destroy()

    def test_icons(self):

        from pynicotine.core import core
        from pynicotine.gtkgui.sdchat import get_room_icon_name

        with patch.object(core, "chatrooms") as chatrooms:
            chatrooms.GLOBAL_ROOM_NAME = "Public "
            self.assertEqual(get_room_icon_name("Public "), "sd-globe-symbolic")
            self.assertEqual(get_room_icon_name("indie"), "sd-chat-symbolic")
            self.assertEqual(get_room_icon_name("indie", is_private=True), "sd-myshares-symbolic")
