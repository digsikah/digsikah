# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The feed of all public rooms isn't offered: one kept by an older version, or imported, doesn't come back."""

from unittest import TestCase
from unittest.mock import patch

from pynicotine.chatrooms import ChatRooms
from pynicotine.config import config


class NoPublicFeedTest(TestCase):

    def test_not_joined_at_startup(self):

        sections = {"server": {"autojoin": [ChatRooms.GLOBAL_ROOM_NAME, "jazz"]}, "souldigger": {}}

        with patch.object(config, "sections", sections), patch.object(ChatRooms, "show_room") as show_room:
            ChatRooms()._start()  # pylint: disable=protected-access

        self.assertEqual([call.args[0] for call in show_room.call_args_list], ["jazz"])
        self.assertEqual(sections["server"]["autojoin"], ["jazz"])
