# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Rules for people who don't share."""

import os
import shutil
import tempfile
import time

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sddb import DAY
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.slskmessages import SetSlowedUsers
from pynicotine.slskmessages import UploadDenied


class FakeUploads:

    def __init__(self):
        self.active_users = {}
        self.queued_users = {}
        self.failed_users = {}
        self.cleared = []
        self.num_queue_checks = 0

    def check_queue(self):
        self.num_queue_checks += 1

    def clear_uploads(self, uploads=None, statuses=None, denied_message=None):  # pylint: disable=unused-argument

        self.cleared.append((list(uploads), denied_message))

        for upload in uploads:
            self.queued_users.get(upload.username, {}).pop(upload.virtual_path, None)


class LeechRulesTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(self.temp_path)
        config.set_config_file(os.path.join(self.temp_path, "temp_config"))

        core.init_components(enabled_components={"souldigger", "leechrules"})
        core.souldigger.db = SouldiggerDatabase(":memory:")
        core.souldigger.db.open()

        options = config.sections["souldigger"]
        options["min_shared_files"] = 10
        options["messaged_leechers"] = []
        options["heavy_downloaders"] = True
        options["heavy_downloaders_files"] = 50
        options["heavy_downloaders_action"] = "slow"

        self.uploads = core.uploads = FakeUploads()
        self.browsed = []
        core.userbrowse = SimpleNamespace(request_user_shares=self.browsed.append)
        self.messages = []
        core.privatechat = SimpleNamespace(send_message=lambda user, line: self.messages.append((user, line)))
        self.network_messages = []
        events.connect("queue-network-message", self.network_messages.append)

    def tearDown(self):

        core.uploads = core.userbrowse = core.privatechat = None
        core.souldigger.db.close()
        core.quit()
        events.process_thread_events()
        shutil.rmtree(self.temp_path)

    def know(self, *users):
        """They've downloaded from us before."""

        for user in users:
            core.souldigger.db.add_transfer("up", user, "Music\\old.flac", "done")

    def queue(self, user, virtual_path="Music\\song.flac"):

        transfer = SimpleNamespace(username=user, virtual_path=virtual_path)
        self.uploads.queued_users.setdefault(user, {})[virtual_path] = transfer
        core.leechrules.upload_queued(user)
        return transfer

    def test_the_reason_goes_with_a_file_already_started(self):
        """With a free slot, the first file starts before we know what they share."""

        upload = SimpleNamespace(username="leecher", virtual_path="Music\\song.flac")
        core.leechrules.upload_queued("leecher")
        self.uploads.active_users["leecher"] = {1: upload}
        core.leechrules.user_stats("leecher", 3)

        denied = [message for message in self.network_messages if isinstance(message, UploadDenied)]
        self.assertEqual([(message.username, message.file_path, message.reason) for message in denied],
                         [("leecher", "Music\\song.flac", "Share at least 10 files")])
        self.assertEqual(self.uploads.cleared, [([upload], "Share at least 10 files")])

    def test_leecher_is_denied_and_messaged_once(self):

        transfer = self.queue("leecher")
        core.leechrules.user_stats("leecher", 0)

        # Zero files according to the server: the real list is checked first
        self.assertEqual(self.browsed, ["leecher"])
        self.assertEqual(self.uploads.cleared, [])

        core.leechrules.user_stats("leecher", 3, source="peer")

        # The real reason, not "File not shared."
        self.assertEqual(self.uploads.cleared, [([transfer], "Share at least 10 files")])
        self.assertTrue(core.leechrules.is_denied("leecher"))
        self.assertEqual(self.messages, [("leecher", "Hey, Soulseek works because we all share. Share at least 10 "
                                                     "files and my music is yours. Cheers!")])

        # A new request in the same session is denied right away, without a new message
        second_transfer = self.queue("leecher", "Music\\other.flac")
        self.assertEqual(self.uploads.cleared[-1], ([second_transfer], "Share at least 10 files"))
        self.assertEqual(len(self.messages), 1)

    def test_block_lifts_by_itself(self):

        self.queue("leecher")
        core.leechrules.user_stats("leecher", 3, source="peer")
        self.assertIn("leecher", config.sections["souldigger"]["messaged_leechers"])

        # Next session they share enough
        self.know("leecher")
        core.leechrules._probed_users.clear()  # pylint: disable=protected-access
        self.queue("leecher", "Music\\other.flac")
        core.leechrules.user_stats("leecher", 200)

        self.assertEqual(len(self.uploads.cleared), 1)
        self.assertNotIn("leecher", config.sections["souldigger"]["messaged_leechers"])

    def test_opening_their_folders_does_not_deny_them(self):
        """The server says they share enough, but the list they show you is empty."""

        self.know("sharer")
        self.queue("sharer")
        core.leechrules.user_stats("sharer", 65)
        core.leechrules.user_stats("sharer", 0, source="peer")

        self.assertFalse(core.leechrules.is_denied("sharer"))
        self.assertEqual(self.uploads.cleared, [])
        self.assertEqual(self.messages, [])

    def test_opening_their_profile_does_not_deny_them(self):
        """The server says 0, their real list has enough, and the server says 0 again."""

        self.queue("sharer")
        core.leechrules.user_stats("sharer", 0)
        core.leechrules.user_stats("sharer", 500, source="peer")
        core.leechrules.user_stats("sharer", 0)

        self.assertFalse(core.leechrules.is_denied("sharer"))
        self.assertEqual(self.uploads.cleared, [])
        self.assertEqual(self.messages, [])

    def test_possible_bot_with_an_empty_list_is_denied(self):
        """Either the name or the number of files is enough to look at the list."""

        for user, num_files in (("paperKettle1234", 640), ("someone", 1000)):
            transfer = self.queue(user)
            core.leechrules.user_stats(user, num_files)

            self.assertEqual(self.browsed[-1], user)
            self.assertFalse(core.leechrules.is_denied(user))

            # The server repeats its number while the list is on its way
            core.leechrules.user_stats(user, num_files)
            self.assertFalse(core.leechrules.is_denied(user))

            core.leechrules.user_stats(user, 0, source="peer")
            self.assertTrue(core.leechrules.is_denied(user))
            self.assertEqual(self.uploads.cleared[-1], ([transfer], "Share at least 10 files"))

    def test_possible_bot_that_shares_is_accepted(self):

        self.queue("paperKettle1234")
        core.leechrules.user_stats("paperKettle1234", 640)
        core.leechrules.user_stats("paperKettle1234", 4, source="peer")

        self.assertFalse(core.leechrules.is_denied("paperKettle1234"))
        self.assertEqual(self.uploads.cleared, [])
        self.assertEqual(self.messages, [])

    def test_possible_bot_waits_until_the_list_arrives(self):

        self.queue("paperKettle1234")
        self.assertTrue(core.leechrules.is_held("paperKettle1234"))
        core.leechrules.user_stats("paperKettle1234", 640)

        # No answer: not denied, but nothing is sent, and asking for another file asks for the list again
        self.queue("paperKettle1234", "Music\\other.flac")
        self.assertEqual(self.browsed, ["paperKettle1234", "paperKettle1234"])
        self.assertTrue(core.leechrules.is_held("paperKettle1234"))
        self.assertFalse(core.leechrules.is_denied("paperKettle1234"))
        self.assertEqual(self.uploads.cleared, [])
        self.assertEqual(self.uploads.num_queue_checks, 0)

        core.leechrules.user_stats("paperKettle1234", 640, source="peer")
        self.assertFalse(core.leechrules.is_held("paperKettle1234"))
        self.assertEqual(self.uploads.num_queue_checks, 1)

    def test_possible_bot_by_address(self):
        """The rented servers they connect from: held whatever the name, and free with a real list."""

        for user, ip_address, is_held in (
            ("someone", "51.15.1.2", True), ("another", "51.158.200.3", True), ("third", "51.15.200.1", False),
            ("fourth", "80.1.2.3", False), ("fifth", "", False)
        ):
            self.know(user)
            core.leechrules.upload_queued(user, ip_address)
            self.assertEqual(core.leechrules.is_held(user), is_held, user)

        core.leechrules.user_stats("someone", 640)
        core.leechrules.user_stats("someone", 640, source="peer")
        self.assertFalse(core.leechrules.is_held("someone"))
        self.assertFalse(core.leechrules.is_denied("someone"))

        # Whatever number they declare
        core.leechrules.user_stats("another", 73)
        core.leechrules.user_stats("another", 0, source="peer")
        self.assertTrue(core.leechrules.is_denied("another"))

    def test_a_false_number_never_lifts_the_block(self):
        """The number of the server arrives again each time they ask for a file."""

        for user, num_files in (("paperKettle1234", 640), ("someone", 1000)):
            self.queue(user)
            core.leechrules.user_stats(user, num_files)
            core.leechrules.user_stats(user, 0, source="peer")
            num_browsed = len(self.browsed)

            self.queue(user, "Music\\other.flac")
            core.leechrules.user_stats(user, num_files)
            core.leechrules.user_stats(user, 5000)
            self.assertTrue(core.leechrules.is_denied(user))
            self.assertEqual(len(self.browsed), num_browsed)

            # Later on they may share: their list is asked for again, and only it lifts the block
            with patch("pynicotine.sdleech.FALSE_NUMBER_TIME", 0):
                core.leechrules.user_stats(user, 5000)

            self.assertEqual(self.browsed[num_browsed:], [user])
            self.assertTrue(core.leechrules.is_held(user))
            core.leechrules.user_stats(user, 60, source="peer")
            self.assertFalse(core.leechrules.is_held(user))
            self.assertFalse(core.leechrules.is_denied(user))

    def test_a_false_number_is_remembered_after_a_disconnection(self):

        self.queue("someone")
        core.leechrules.user_stats("someone", 1000)
        core.leechrules.user_stats("someone", 0, source="peer")
        core.leechrules._server_disconnect(None)  # pylint: disable=protected-access

        self.queue("someone", "Music\\other.flac")
        self.assertTrue(core.leechrules.is_held("someone"))
        core.leechrules.user_stats("someone", 73)
        self.assertTrue(core.leechrules.is_held("someone"))

    def test_possible_bot_that_declares_nothing_first(self):
        """Denied with 0 files, and a moment later the server says 1000."""

        self.queue("someone")
        core.leechrules.user_stats("someone", 0)
        core.leechrules.user_stats("someone", 0, source="peer")
        self.assertTrue(core.leechrules.is_denied("someone"))

        core.leechrules.user_stats("someone", 1000)
        self.assertEqual(self.browsed, ["someone", "someone"])
        self.assertTrue(core.leechrules.is_held("someone"))

    def test_no_files_and_no_answer_waits(self):
        """They say they share nothing and don't send their list: nothing is sent, and it's asked for again."""

        self.queue("silent")
        core.leechrules.user_stats("silent", 0)
        self.assertTrue(core.leechrules.is_held("silent"))
        self.assertFalse(core.leechrules.is_denied("silent"))

        core.leechrules._ask_held_users()  # pylint: disable=protected-access
        self.assertEqual(self.browsed, ["silent", "silent"])

        # Nothing waiting any more
        self.uploads.queued_users.clear()
        core.leechrules._ask_held_users()  # pylint: disable=protected-access
        self.assertEqual(self.browsed, ["silent", "silent"])

        core.leechrules.user_stats("silent", 500, source="peer")
        self.assertFalse(core.leechrules.is_held("silent"))
        self.assertEqual(self.uploads.num_queue_checks, 1)

    def test_only_possible_bots_are_asked_for_their_list(self):

        database = core.souldigger.db
        database.add_group_member(database.create_group("Amics"), "tallCedar5678")
        self.know("marta1987", "DarkWolf1987", "twoWords12", "someone")

        for user, num_files in (
            ("marta1987", 640), ("DarkWolf1987", 640), ("twoWords12", 640), ("someone", 1001), ("tallCedar5678", 1000)
        ):
            self.queue(user)
            core.leechrules.user_stats(user, num_files)

        self.assertEqual(self.browsed, [])
        self.assertEqual(self.uploads.cleared, [])

    def test_someone_new_waits_for_their_list(self):

        for user, num_files, is_denied in (("empty", 0, True), ("sharer", 480, False)):
            self.queue(user)
            self.assertTrue(core.leechrules.is_held(user))
            core.leechrules.user_stats(user, 500)
            self.assertEqual(self.browsed[-1], user)
            self.assertTrue(core.leechrules.is_held(user))

            core.leechrules.user_stats(user, num_files, source="peer")
            self.assertFalse(core.leechrules.is_held(user))
            self.assertEqual(core.leechrules.is_denied(user), is_denied)

        self.assertEqual(self.uploads.num_queue_checks, 1)
        self.assertEqual(len(self.uploads.cleared), 1)

        # Someone from before doesn't wait
        self.know("known")
        self.queue("known")
        self.assertFalse(core.leechrules.is_held("known"))
        core.leechrules.user_stats("known", 500)
        self.assertNotIn("known", self.browsed)

    def test_someone_new_waits_a_minute_at_most(self):

        # pylint: disable=protected-access
        self.queue("slow")
        core.leechrules.user_stats("slow", 500)
        core.leechrules._let_new_user_through("slow")
        self.assertFalse(core.leechrules.is_held("slow"))
        self.assertFalse(core.leechrules.is_denied("slow"))
        self.assertEqual(self.uploads.num_queue_checks, 1)

        # It arrives later, and it's empty
        core.leechrules.user_stats("slow", 0, source="peer")
        self.assertTrue(core.leechrules.is_denied("slow"))

        # The server hasn't said anything of them
        self.queue("unknown")
        core.leechrules._let_new_user_through("unknown")
        self.assertFalse(core.leechrules.is_held("unknown"))

        # There's a reason to wait for these: no files, or the number of the bots
        for user, num_files in (("silent", 0), ("someone", 1000)):
            self.queue(user)
            core.leechrules.user_stats(user, num_files)
            core.leechrules._let_new_user_through(user)
            self.assertTrue(core.leechrules.is_held(user))

    def test_someone_new_with_too_few_files_is_denied_at_once(self):

        self.queue("few")
        core.leechrules.user_stats("few", 3)
        self.assertTrue(core.leechrules.is_denied("few"))
        self.assertFalse(core.leechrules.is_held("few"))
        self.assertEqual(self.browsed, [])

    def test_a_disconnection_starts_the_wait_again(self):

        self.queue("new")
        core.leechrules._server_disconnect(None)  # pylint: disable=protected-access
        core.leechrules._let_new_user_through("new")  # pylint: disable=protected-access
        self.assertEqual(self.uploads.num_queue_checks, 0)
        self.queue("new")
        self.assertTrue(core.leechrules.is_held("new"))

    def test_zero_is_like_soulseek(self):

        config.sections["souldigger"]["min_shared_files"] = 0
        config.sections["souldigger"]["heavy_downloaders"] = False

        self.queue("anyone")
        core.leechrules.user_stats("anyone", 0, source="peer")

        self.assertEqual(self.uploads.cleared, [])
        self.assertEqual(self.messages, [])

    def test_my_groups_are_never_denied(self):

        database = core.souldigger.db
        database.add_group_member(database.create_group("Amics"), "marta_k")

        self.queue("marta_k")
        core.leechrules.user_stats("marta_k", 0, source="peer")

        self.assertEqual(self.uploads.cleared, [])
        self.assertEqual(self.messages, [])

    def test_heavy_downloader_is_slowed_then_released(self):

        config.sections["souldigger"]["min_shared_files"] = 0
        database = core.souldigger.db

        for number in range(51):
            database.add_transfer("up", "glutton", f"Music\\{number}.flac", "done")

        self.queue("glutton")
        core.leechrules.user_stats("glutton", 0, source="peer")

        self.assertTrue(core.leechrules.is_slowed("glutton"))
        slowed = [msg for msg in self.network_messages if isinstance(msg, SetSlowedUsers)]
        self.assertEqual(slowed[-1].usernames, frozenset({"glutton"}))
        self.assertEqual(self.uploads.cleared, [])

        # They start sharing: back to normal speed
        core.leechrules.user_stats("glutton", 30, source="peer")
        self.assertFalse(core.leechrules.is_slowed("glutton"))
        slowed = [msg for msg in self.network_messages if isinstance(msg, SetSlowedUsers)]
        self.assertEqual(slowed[-1].usernames, frozenset())

    def test_heavy_downloader_can_be_denied(self):

        config.sections["souldigger"]["min_shared_files"] = 0
        config.sections["souldigger"]["heavy_downloaders_action"] = "deny"
        database = core.souldigger.db

        for number in range(51):
            database.add_transfer("up", "glutton", f"Music\\{number}.flac", "done")

        transfer = self.queue("glutton")
        core.leechrules.user_stats("glutton", 0, source="peer")

        self.assertEqual(self.uploads.cleared, [([transfer], "Share some files first")])
        self.assertTrue(core.leechrules.is_denied("glutton"))
        self.assertFalse(core.leechrules.is_slowed("glutton"))

    def test_own_minimum_after_grace_period(self):

        core.shares = SimpleNamespace(get_num_shared_files=lambda: 4)
        self.addCleanup(setattr, core, "shares", None)
        now = time.time()

        # The first 30 days, nothing is blocked
        self.assertEqual(core.leechrules.get_own_grace_days_left(now), 30)
        self.assertFalse(core.leechrules.own_downloads_blocked(now))

        self.assertTrue(core.leechrules.own_downloads_blocked(now + 30 * DAY + 1))

        # Enough files, or a minimum of 0: never blocked
        core.shares = SimpleNamespace(get_num_shared_files=lambda: 10)
        self.assertFalse(core.leechrules.own_downloads_blocked(now + 31 * DAY))

        core.shares = SimpleNamespace(get_num_shared_files=lambda: 4)
        config.sections["souldigger"]["min_shared_files"] = 0
        self.assertFalse(core.leechrules.own_downloads_blocked(now + 31 * DAY))
