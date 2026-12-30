# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Telling someone that you follow them, between two Digsikah clients."""

import os
import shutil
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sdfollownotices import FollowNotices
from pynicotine.slskmessages import PEER_MESSAGE_CLASSES
from pynicotine.slskmessages import Address
from pynicotine.slskmessages import DigsikahMessage
from pynicotine.slskmessages import GetPeerAddress
from pynicotine.slskmessages import GetUserStatus
from pynicotine.slskmessages import MessageParser
from pynicotine.slskmessages import UserStatus

THEIR_IP = "198.51.100.7"

# pylint: disable=protected-access


class FollowNoticesTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))

        core.init_components(enabled_components={
            "souldigger", "activity", "users", "notifications", "network_filter", "buddies", "follownotices",
            "pluginhandler", "chatrooms", "privatechat"})
        config.load_config(isolated_mode=True)
        config.sections["souldigger"]["backup_folder"] = os.path.join(self.temp_path, "Còpies")
        events.emit("start")

        core.users.login_status = UserStatus.ONLINE
        core.users.login_username = "me"
        self.notices = core.follownotices
        self.db = core.souldigger.db
        self.sent = []
        self.addresses_asked = []

        for target, name, function in (
            (type(core), "send_message_to_peer", lambda _self, username, msg: self.sent.append((username, msg.kind))),
            (type(core.users), "request_ip_address",
             lambda _self, username, **_kw: self.addresses_asked.append(username))
        ):
            patcher = patch.object(target, name, function)
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def follow(self, username="anna", uses_digsikah=True, is_online=True):

        if uses_digsikah:
            self.db.mark_souldigger(username)

        core.users.statuses[username] = UserStatus.ONLINE if is_online else UserStatus.OFFLINE
        self.db.follow(username)

    def receive(self, username="anna", kind=DigsikahMessage.FOLLOWS_YOU, is_verified=True, ip_address=THEIR_IP):

        msg = DigsikahMessage(kind)
        msg.username, msg.is_verified, msg.addr = username, is_verified, Address(ip_address, 2234)
        events.emit("digsikah-message", msg)

    def get_followers(self):
        return [item["data"]["user"] for item in core.activity.get_items() if item["kind"] == "follow"]

    # You follow someone #

    def test_nothing_goes_out_while_the_note_is_shown(self):

        self.follow()
        self.notices.tell("anna")
        events.emit("user-status", GetUserStatus(username="anna", status=UserStatus.ONLINE))
        self.assertEqual(self.sent, [])

        self.notices._hold_finished("anna")
        self.assertEqual(self.sent, [("anna", DigsikahMessage.FOLLOWS_YOU)])

    def test_dont_tell(self):

        self.follow()
        self.notices.tell("anna")
        self.notices.cancel("anna")
        self.notices._hold_finished("anna")
        events.emit("user-status", GetUserStatus(username="anna", status=UserStatus.ONLINE))
        self.assertEqual(self.sent, [])

    def test_unfollow_before_it_goes_out(self):

        self.follow(is_online=False)
        core.buddies.add_buddy("anna")
        self.notices.tell("anna")
        self.notices._hold_finished("anna")
        core.buddies.remove_buddy("anna")
        events.emit("user-status", GetUserStatus(username="anna", status=UserStatus.ONLINE))
        self.assertEqual(self.sent, [])

    def test_waits_until_they_are_online(self):

        self.follow(is_online=False)
        self.notices.tell("anna")
        self.notices._hold_finished("anna")
        self.assertEqual(self.sent, [])

        events.emit("user-status", GetUserStatus(username="anna", status=UserStatus.ONLINE))
        events.emit("user-status", GetUserStatus(username="anna", status=UserStatus.AWAY))
        self.assertEqual(self.sent, [("anna", DigsikahMessage.FOLLOWS_YOU)])

    def test_again_only_if_they_did_not_get_it(self):

        self.follow()
        self.notices.tell("anna")
        self.notices._hold_finished("anna")
        self.notices._server_disconnect()
        events.emit("user-status", GetUserStatus(username="anna", status=UserStatus.ONLINE))
        self.assertEqual(len(self.sent), 2)

        self.receive(kind=DigsikahMessage.FOLLOW_RECEIVED)
        self.notices._server_disconnect()
        events.emit("user-status", GetUserStatus(username="anna", status=UserStatus.ONLINE))
        self.assertEqual(len(self.sent), 2)

        # Nor if you stop following them and start again
        self.db.unfollow("anna")
        self.assertFalse(self.notices.can_tell("anna"))

    def test_gives_up_after_a_month(self):

        self.follow(is_online=False)
        self.notices.tell("anna")
        self.notices._hold_finished("anna")

        with patch.object(FollowNotices, "MAX_WAIT", -1):
            events.emit("user-status", GetUserStatus(username="anna", status=UserStatus.ONLINE))

        self.assertEqual(self.sent, [])
        self.assertIsNone(self.db.get_person("anna")["follow_notice"])

    def test_who_is_not_told(self):

        self.follow("other_program", uses_digsikah=False)
        self.assertFalse(self.notices.can_tell("other_program"))
        self.assertFalse(self.notices.can_tell("me"))

        self.follow("anna")
        self.assertTrue(self.notices.can_tell("anna"))
        config.sections["souldigger"]["follow_notices"] = False
        self.assertFalse(self.notices.can_tell("anna"))

    def test_people_you_already_followed_are_not_told(self):

        self.follow()
        events.emit("user-status", GetUserStatus(username="anna", status=UserStatus.ONLINE))
        self.assertEqual(self.sent, [])

    # Someone follows you #

    def test_once_in_the_bell(self):

        for _number in range(3):
            self.receive()

        self.assertEqual(self.get_followers(), ["anna"])
        # They get the answer each time, or they'd go on sending it
        self.assertEqual(self.sent, [("anna", DigsikahMessage.FOLLOW_RECEIVED)] * 3)
        self.assertTrue(core.souldigger.uses_souldigger("anna"))

    def test_banned_gets_nothing(self):

        core.network_filter.ban_user("anna")
        self.receive()
        self.assertEqual((self.get_followers(), self.sent), ([], []))

    def test_address_has_to_be_theirs(self):

        self.receive(is_verified=False)
        self.receive("impostor", is_verified=False, ip_address="203.0.113.9")
        self.assertEqual(self.get_followers(), [])
        self.assertEqual(self.addresses_asked, ["anna", "impostor"])

        for username in ("anna", "impostor"):
            events.emit("peer-address", GetPeerAddress(username, Address(THEIR_IP, 2234)))

        self.assertEqual(self.get_followers(), ["anna"])

    def test_two_computers_behind_the_same_router(self):

        for my_address, followers in (("93.184.216.34", []), (THEIR_IP, ["anna"])):
            core.users.public_ip_address = my_address
            self.receive(is_verified=False, ip_address="192.168.1.1")
            events.emit("peer-address", GetPeerAddress("anna", Address(THEIR_IP, 2234)))
            self.assertEqual(self.get_followers(), followers)

    def test_many_names_from_one_address(self):

        for number in range(10):
            self.receive(f"bot{number}")

        self.assertEqual(len(self.get_followers()), FollowNotices.MAX_PER_ADDRESS)

    def test_one_pop_up_for_several(self):

        with patch.object(type(core.notifications), "show_notification") as show_notification:
            self.receive("anna")
            self.receive("pol", ip_address="198.51.100.8")

        self.assertEqual(show_notification.call_count, 1)
        self.assertEqual(len(self.get_followers()), 2)

    def test_message(self):

        self.assertIs(PEER_MESSAGE_CLASSES[DigsikahMessage.CODE], DigsikahMessage)
        content = bytes(DigsikahMessage(DigsikahMessage.FOLLOWS_YOU).pack())

        # What a later version adds at the end doesn't matter
        self.assertEqual(DigsikahMessage.unpack(MessageParser(memoryview(content + b"more"))).kind,
                         DigsikahMessage.FOLLOWS_YOU)

        self.receive(kind=99)
        self.assertEqual((self.get_followers(), self.sent), ([], []))
