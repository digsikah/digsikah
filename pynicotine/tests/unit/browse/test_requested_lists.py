# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock
from unittest.mock import patch

from pynicotine import userbrowse
from pynicotine.events import events
from pynicotine.slskmessages import ONLY_COUNT
from pynicotine.slskmessages import AddAllowedResponse
from pynicotine.slskmessages import ConnectionType
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile
from pynicotine.slskmessages import SharedFileListCount
from pynicotine.slskmessages import SharedFileListRequest
from pynicotine.slskmessages import SharedFileListResponse
from pynicotine.slskmessages import UserStatus

FOLDERS = [("Music\\Artist - Album", [SharedFile(1, "01 - Song.mp3", 5, "mp3", FileAttributes())])]


class RequestedListsTest(TestCase):
    """The list of someone can be very long: it's asked for once, and not at all if a page already has it."""

    def setUp(self):

        self.requested = []
        self.allowed = set()
        self.pluginhandler = MagicMock()
        core = SimpleNamespace(
            users=SimpleNamespace(login_username="me", login_status=UserStatus.ONLINE, watch_user=MagicMock(),
                                  unwatch_user=MagicMock(), check_souldigger_marker=MagicMock()),
            leechrules=None, pluginhandler=self.pluginhandler, send_message_to_network_thread=self.allow,
            send_message_to_server=MagicMock(),
            send_message_to_peer=lambda username, _message: self.requested.append(username))

        for patcher in (
            patch.object(userbrowse, "core", core),
            patch.object(userbrowse.UserBrowse, "_save_to_cache"),
            patch.object(userbrowse.UserBrowse, "load_saved_list", return_value=False),
            patch.dict(userbrowse.config.sections, {"server": {"login": "me"}})
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.addCleanup(events._callbacks.clear)  # pylint: disable=protected-access
        self.browse = userbrowse.UserBrowse()

    def allow(self, msg):

        if isinstance(msg, AddAllowedResponse):
            self.allowed.add(msg.response_id)
        else:
            self.allowed.discard(msg.response_id)

    def receive_count(self, username):

        msg = SharedFileListCount()
        msg.username, msg.sd_num_files, msg.sd_num_folders, msg.sd_shared_size = username, 7, 1, 70
        self.browse._shared_file_list_count(msg)  # pylint: disable=protected-access

    def receive(self, username):

        msg = SharedFileListResponse()
        msg.username, msg.public_folders, msg.private_folders = username, FOLDERS, []
        self.browse._shared_file_list_response(msg)  # pylint: disable=protected-access

    def test_two_pages_ask_once(self):

        self.browse.request_user_shares("anna")
        self.browse.browse_user("anna")
        self.assertEqual(self.requested, ["anna"])

        # The answer is for both, and then a new one can be asked for
        self.receive("anna")
        self.assertEqual(self.browse.users["anna"].num_files, 1)
        self.browse.request_user_shares("anna")
        self.assertEqual(self.requested, ["anna", "anna"])

    def test_asked_again_when_it_makes_sense(self):

        self.browse.browse_user("anna")
        self.browse.browse_user("anna", new_request=True)
        self.assertEqual(self.requested, ["anna"] * 2)

        self.browse._peer_connection_error(  # pylint: disable=protected-access
            "anna", ConnectionType.PEER, [SharedFileListRequest()])
        self.browse.request_user_shares("anna")
        self.assertEqual(self.requested, ["anna"] * 3)

        self.browse._server_disconnect(None)  # pylint: disable=protected-access
        self.browse.request_user_shares("anna")
        self.assertEqual(self.requested, ["anna"] * 4)

        with patch.object(userbrowse.UserBrowse, "ANSWER_TIMEOUT", 0):
            self.browse.request_user_shares("anna")

        self.assertEqual(self.requested, ["anna"] * 5)

    def test_a_list_another_page_has(self):

        self.browse.find_known_list = lambda username: (FOLDERS, []) if username == "anna" else None
        self.browse.browse_user("anna")
        self.assertEqual(self.requested, [])
        self.assertEqual(self.browse.users["anna"].num_files, 1)

        self.browse.browse_user("anna", new_request=True)
        self.browse.browse_user("bea")
        self.assertEqual(self.requested, ["anna", "bea"])

    def test_only_how_many_files(self):

        self.browse.count_user_shares("anna")
        self.browse.count_user_shares("anna")
        self.assertEqual(self.requested, ["anna"])
        self.assertEqual(self.allowed, {"anna", (ONLY_COUNT, "anna")})

        self.receive_count("anna")
        self.assertEqual(self.allowed, set())
        stats = self.pluginhandler.user_stats_notification.call_args.kwargs["stats"]
        self.assertEqual((stats["files"], stats["dirs"], stats["shared_size"]), (7, 1, 70))

    def test_a_page_wants_the_list_that_was_being_counted(self):

        # Before it comes: the same answer, whole
        self.browse.count_user_shares("anna")
        self.browse.browse_user("anna")
        self.assertEqual((self.requested, self.allowed), (["anna"], {"anna"}))

        # When it had just been counted: asked for again
        self.receive_count("anna")
        self.assertEqual((self.requested, self.allowed), (["anna"] * 2, {"anna"}))
        self.receive("anna")
        self.assertEqual(self.browse.users["anna"].num_files, 1)
        self.assertEqual(self.allowed, set())

    def test_a_whole_list_comes_while_counting(self):

        self.browse.count_user_shares("anna")
        self.receive("anna")
        self.browse.count_user_shares("anna")
        self.browse.count_user_shares("anna")

    def test_a_list_on_its_way_to_a_page_is_not_only_counted(self):

        self.browse.request_user_shares("anna")
        self.browse.count_user_shares("anna")
        self.assertEqual((self.requested, self.allowed), (["anna"], {"anna"}))

        self.browse.count_user_shares("bea")
        self.browse._peer_connection_error(  # pylint: disable=protected-access
            "bea", ConnectionType.PEER, [SharedFileListRequest()])
        self.assertEqual(self.allowed, {"anna"})
