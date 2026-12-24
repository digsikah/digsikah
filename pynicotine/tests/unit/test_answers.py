# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What you ask for gets an answer that you can see, and only that."""

import os
import shutil
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine.buddies import Buddy
from pynicotine.chatrooms import PrivateRoom
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.slskmessages import AddRoomMember
from pynicotine.slskmessages import CantCreateRoom
from pynicotine.slskmessages import CheckPrivileges
from pynicotine.slskmessages import GetUserStatus
from pynicotine.slskmessages import UserStatus


class AnswersTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(self.temp_path)
        config.set_config_file(os.path.join(self.temp_path, "config"))
        core.init_components(enabled_components={
            "users", "buddies", "chatrooms", "notifications", "pluginhandler"})
        core.start()

        self.notes, self.notices, self.dialogs = [], [], []
        events.connect("souldigger-note", lambda *args: self.notes.append(args))
        events.connect("show-notification", lambda _text, title=None, target=None: self.notices.append(title))
        events.connect("log-message", self._log_message)

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def _log_message(self, _timestamp, _message, title, _level):
        if title:
            self.dialogs.append(title)

    def _set_status(self, *statuses):
        for status in statuses:
            events.emit("user-status", GetUserStatus(username="marta", status=status, privileged=False))

    def test_tell_me_when_they_connect(self):
        """Not when they go away, nor when they come back or leave."""

        core.buddies.users["marta"] = Buddy(
            "marta", note="", notify_status=True, is_prioritized=False, is_trusted=False, last_seen="", country="",
            status=UserStatus.OFFLINE)

        self._set_status(UserStatus.ONLINE, UserStatus.AWAY, UserStatus.ONLINE, UserStatus.OFFLINE)
        self.assertEqual(self.notices, ["marta is online"])

        self._set_status(UserStatus.AWAY)
        self.assertEqual(len(self.notices), 2)

    def test_only_your_changes_in_a_room(self):

        core.users.login_status = UserStatus.ONLINE
        core.chatrooms.private_rooms["room"] = PrivateRoom("room", owner="me")
        core.chatrooms.request_add_room_member("room", "marta")

        for username in ("marta", "someone else's"):
            events.emit("add-room-member", AddRoomMember(room_name="room", username=username))

        events.process_thread_events()
        self.assertEqual(self.notes, [("User marta has been added to private room room", False)])

    def test_offline_changes_in_a_room(self):

        core.chatrooms.request_add_room_member("room", "marta")
        events.process_thread_events()
        self.assertEqual(self.notes, [("You're not connected. Connect and try again.", True)])

    def test_private_room_you_are_not_in(self):

        core.chatrooms.show_room("closed")
        config.sections["souldigger"]["pinned_rooms"] = ["closed"]
        events.emit("cant-create-room", CantCreateRoom(room_name="closed"))

        # It isn't asked for again the next time you open Digsikah
        self.assertNotIn("closed", core.chatrooms.joined_rooms)
        self.assertNotIn("closed", config.sections["server"]["autojoin"])
        self.assertEqual(config.sections["souldigger"]["pinned_rooms"], [])

    def test_privileges_page_always_opens(self):

        config.sections["server"]["login"] = "me"

        with patch("pynicotine.users.open_uri") as open_uri:
            core.users.request_check_privileges(should_open_url=True)
            self.assertEqual(open_uri.call_count, 1)

            core.users.login_status = UserStatus.ONLINE
            core.users.request_check_privileges(should_open_url=True)
            events.emit("check-privileges", CheckPrivileges(seconds=86400 * 30))
            self.assertEqual(open_uri.call_count, 2)

            # Asked for by the program
            core.users.request_check_privileges()
            events.emit("check-privileges", CheckPrivileges(seconds=0))
            self.assertEqual(open_uri.call_count, 2)
