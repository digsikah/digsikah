# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What someone can do only by saying they have a username, without proving it: they must not see what's
locked, send us files, fill the list of requests or make us write to thousands of people."""

import os
import shutil
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine.accessrequests import AccessRequests
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.downloads import Downloads
from pynicotine.events import events
from pynicotine.sddb import Digsikah
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.shares import PermissionLevel
from pynicotine.shares import Shares
from pynicotine.slskmessages import Address
from pynicotine.slskmessages import FileSearchResponse
from pynicotine.slskmessages import FolderContentsRequest
from pynicotine.slskmessages import FolderContentsResponse
from pynicotine.slskmessages import GetPeerAddress
from pynicotine.slskmessages import SharedFileListRequest
from pynicotine.slskmessages import SharedFileListResponse
from pynicotine.slskmessages import TransferDirection
from pynicotine.slskmessages import TransferRequest
from pynicotine.slskmessages import TransferResponse
from pynicotine.slskmessages import UserStatus

ADDRESS = Address("203.0.113.5", 2234)
OTHER_ADDRESS = Address("203.0.113.6", 2234)


class UnverifiedUsernamesTest(TestCase):

    # pylint: disable=protected-access

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        self.music_path = os.path.join(self.temp_path, "Music")
        self.locked_path = os.path.join(self.music_path, "Locked")

        for folder_name in ("Locked", "Open"):
            os.makedirs(os.path.join(self.music_path, folder_name))

            with open(os.path.join(self.music_path, folder_name, "01 Song.mp3"), "wb") as file_handle:
                file_handle.write(b"\0" * 100)

        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "temp_config"))
        core.init_components(enabled_components={
            "users", "shares", "uploads", "downloads", "buddies", "network_filter", "souldigger", "search",
            "accessrequests", "pluginhandler", "statistics"})
        core.souldigger.db = SouldiggerDatabase(":memory:")
        core.souldigger.db.open()

        config.sections["transfers"]["shared"] = [("Music", self.music_path)]
        config.sections["transfers"]["buddyshared"] = []
        config.sections["transfers"]["trustedshared"] = []
        core.shares.set_locked_paths([self.locked_path], PermissionLevel.BUDDY, rescan=False)
        core.shares.rescan_shares(rebuild=True, use_thread=False)
        core.shares.load_shares(core.shares.share_dbs, core.shares.share_db_paths)
        core.souldigger.db.grant(self.locked_path, username="friend")

        self.sent = []
        patcher = patch.object(
            type(core), "send_message_to_peer", lambda _core, _username, msg: self.sent.append(msg))
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        core.souldigger.db.close()
        core.quit()
        shutil.rmtree(self.temp_path)

    def get_response(self, event_name, msg, username):

        msg.username = username
        msg.addr = ADDRESS
        self.sent.clear()
        events.emit(event_name, msg)
        self.assertEqual(len(self.sent), 1)
        return self.sent[0]

    def test_answers_with_locked_files_need_verification(self):

        for username, folder_path, verified_only in (
            ("friend", "Music\\Locked", True), ("friend", "Music\\Open", False), ("stranger", "Music\\Open", False)
        ):
            with self.subTest(username=username, folder_path=folder_path):
                response = self.get_response(
                    "folder-contents-request", FolderContentsRequest(token=1, folder_path=folder_path), username)
                self.assertIsInstance(response, FolderContentsResponse)
                self.assertIs(response.verified_only, verified_only)

        for username, verified_only in (("friend", True), ("stranger", False)):
            with self.subTest(username=username):
                response = self.get_response("shared-file-list-request", SharedFileListRequest(), username)
                self.assertIsInstance(response, SharedFileListResponse)
                self.assertIs(response.verified_only, verified_only)

                self.sent.clear()
                core.search._process_search_request("song", username, 5)
                self.assertIsInstance(self.sent[0], FileSearchResponse)
                self.assertIs(self.sent[0].verified_only, verified_only)

    def test_locked_files_are_not_searched_each_time(self):

        with patch.object(
                Shares, "path_is_granted", autospec=True, side_effect=Shares.path_is_granted) as path_is_granted:
            self.get_response("folder-contents-request", FolderContentsRequest(1, "Music\\Locked"), "friend")
            num_calls = path_is_granted.call_count
            self.assertGreater(num_calls, 0)

            for _ in range(20):
                self.get_response("folder-contents-request", FolderContentsRequest(1, "Music\\Locked"), "friend")

            self.assertEqual(path_is_granted.call_count, num_calls)

        # Someone whose access ends stops seeing them at once
        for grant in core.souldigger.db.get_grants():
            core.souldigger.db.revoke_grant(grant["id"])

        response = self.get_response("folder-contents-request", FolderContentsRequest(1, "Music\\Locked"), "friend")
        self.assertFalse(response.verified_only)

    def test_requests_per_address(self):

        def ask(username, address):
            events.emit("locked-file-requested", username, "Music\\Locked\\01 Song.mp3",
                        os.path.join(self.locked_path, "01 Song.mp3"), address)

        for number in range(50):
            ask(f"invented{number}", ADDRESS.ip)

        self.assertEqual(len(core.accessrequests.get_pending()), AccessRequests.MAX_USERNAMES_PER_ADDRESS)

        ask("someone else", OTHER_ADDRESS.ip)
        self.assertEqual(len(core.accessrequests.get_pending()), AccessRequests.MAX_USERNAMES_PER_ADDRESS + 1)

    def test_automatic_messages_per_hour(self):

        with patch.object(core, "privatechat") as privatechat:
            for number in range(200):
                core.accessrequests._send_request_received_message(f"invented{number}")

            self.assertEqual(
                privatechat.send_automatic_message.call_count, AccessRequests.MAX_MESSAGES_PER_HOUR)

    def test_history_of_refused_uploads_is_limited(self):

        with patch.object(Digsikah, "MAX_REFUSED_UPLOADS_PER_DAY", 10), \
             patch.object(SouldiggerDatabase, "add_transfer") as add_transfer:
            for number in range(50):
                core.souldigger._upload_refused("banned", f"{number}" + "x" * 5000, None, None, "banned", "banned")

            self.assertEqual(add_transfer.call_count, 10)
            self.assertLessEqual(len(add_transfer.call_args.args[2]), Digsikah.MAX_REFUSED_PATH_LENGTH)

    def send_file(self, username, is_verified=False):

        msg = TransferRequest(TransferDirection.UPLOAD, 9, "Music\\Album\\New.mp3", 100)
        msg.username = username
        msg.addr = ADDRESS
        msg.is_verified = is_verified
        self.sent.clear()
        events.emit("transfer-request", msg)

    def test_files_sent_to_us(self):
        """Someone in our groups may send us files, but not whoever only says they're them."""

        core.users.login_status = UserStatus.ONLINE

        with patch.object(Downloads, "can_send_any_files", lambda _downloads, username: username == "friend"), \
             patch.object(type(core), "send_message_to_server"):
            for address, allowed in ((OTHER_ADDRESS, False), (ADDRESS, True)):
                with self.subTest(allowed=allowed):
                    self.send_file("friend")
                    self.assertFalse(self.sent)

                    events.emit("peer-address", GetPeerAddress("friend", addr=address))
                    self.assertEqual(len(self.sent), 1)
                    self.assertIsInstance(self.sent[0], TransferResponse)
                    self.assertIs(self.sent[0].allowed, allowed)

            self.send_file("stranger", is_verified=True)
            self.assertFalse(self.sent[0].allowed)
