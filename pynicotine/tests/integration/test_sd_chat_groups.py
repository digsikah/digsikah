# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The conversations go under Pinned, Today, Last 7 days and Older, and a room has its initial as its picture."""

import os
import time

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock
from unittest.mock import patch

DAY = 86400


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The chat module needs a display")
class ChatGroupsTest(TestCase):

    def setUp(self):

        from pynicotine.config import config
        from pynicotine.core import core
        from pynicotine.gtkgui import sdchat

        self.sdchat = sdchat
        private_chat = Mock()
        private_chat.is_chat_request.return_value = False

        for patcher in (patch.object(core, "privatechat", private_chat),
                        patch.object(core, "chatrooms", Mock(GLOBAL_ROOM_NAME="Public ")),
                        patch.object(config, "sections", {"souldigger": {"pinned_chats": ["old_pin", "new_pin"]}})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def get_people(self, moments):

        pages = {name: SimpleNamespace(container=name, moment=moment) for name, moment in moments.items()}
        sidebar = SimpleNamespace(
            window=SimpleNamespace(privatechat=SimpleNamespace(pages=pages, unread_pages={})),
            _is_conversation=lambda _username, _page: True,
            _get_last_message=lambda page: (page.moment, "hello"))
        people = self.sdchat.ChatSidebar._get_people(sidebar, "")  # pylint: disable=protected-access
        return [(name, sidebar._groups.get(name)) for _kind, name, _value, _page in people]

    def test_conversations_by_day(self):

        now = time.time()
        people = self.get_people({
            "last_month": now - 30 * DAY, "today": now, "this_week": now - 3 * DAY, "old_pin": now - 90 * DAY,
            "new_pin": None, "about_to_write": None})

        self.assertEqual(people, [
            ("about_to_write", None), ("old_pin", "Pinned"), ("new_pin", "Pinned"), ("today", "Today"),
            ("this_week", "Last 7 days"), ("last_month", "Older")])

    def test_short_dates(self):

        def moment(*day):
            return time.mktime((*day, 12, 0, 0, 0, 0, -1))

        now = moment(2026, 12, 27)

        # pylint: disable=protected-access
        with patch("time.time", return_value=now), \
                patch.object(self.sdchat, "get_days_ago", side_effect=lambda when: round((now - when) / DAY)), \
                patch.object(self.sdchat.time, "localtime",
                             side_effect=lambda when=None, original=time.localtime: original(when or now)):
            self.assertEqual(self.sdchat._last_visit(moment(2026, 12, 17)), "You were there on Dec 17")
            self.assertEqual(self.sdchat._last_visit(moment(2025, 11, 17)), "You were there in Nov 2025")
            self.assertEqual(self.sdchat._conversation_time(moment(2026, 12, 27)), "12:00")

    def test_room_picture(self):

        from gi.repository import Gtk

        def colours():
            return [name for name in picture.widget.get_css_classes() if name.startswith("sd-person-colour-")]

        # Speech bubbles, not a letter as people have, on the colour of the room
        picture = self.sdchat.RoomPicture("! ! LGBTQ+ ! !")
        self.assertEqual(picture.icon.get_icon_name(), "sd-fl-chat-multiple-symbolic")
        self.assertEqual(len(colours()), 1)
        self.assertFalse(picture.widget.compute_expand(Gtk.Orientation.HORIZONTAL), "it takes room from the name")
        first_colour = colours()

        # It turns out to be private once you're in, and the next room isn't
        picture.set_room("friends", is_private=True)
        self.assertEqual(picture.icon.get_icon_name(), "sd-lock-symbolic")
        self.assertEqual(colours(), [])
        self.assertTrue(picture.widget.has_css_class("sd-room-picture-private"))

        picture.set_room("! ! LGBTQ+ ! !")
        self.assertEqual(picture.icon.get_icon_name(), "sd-fl-chat-multiple-symbolic")
        self.assertEqual(colours(), first_colour)
        self.assertFalse(picture.widget.has_css_class("sd-room-picture-private"))
