# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The database opens with the program, closes with it, and makes the weekly backup."""

import os
import shutil
import tempfile
import time

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sddb import DAY
from pynicotine.sddb import SouldiggerDatabase


class SouldiggerComponentTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))

        core.init_components(enabled_components={"souldigger"})
        config.load_config(isolated_mode=True)
        config.sections["souldigger"]["backup_folder"] = os.path.join(self.temp_path, "Còpies")
        events.emit("start")

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def test_open_and_first_backup(self):

        self.assertTrue(core.souldigger.db.is_open)
        self.assertTrue(os.path.isfile(os.path.join(config.data_folder_path, "souldigger.db")))

        # First start: nothing of yours to keep yet
        self.assertFalse(os.path.exists(config.sections["souldigger"]["backup_folder"]))

        # And as soon as there is
        core.souldigger.db.follow("laia_m")
        core.souldigger._run_maintenance()
        backups = SouldiggerDatabase.list_backups(config.sections["souldigger"]["backup_folder"])
        self.assertEqual(len(backups), 1)

        self.assertFalse(core.souldigger.is_backup_due())
        self.assertTrue(core.souldigger.is_backup_due(now=time.time() + 7 * DAY))

    def test_people_i_follow_search(self):
        """People I Follow searches Digsikah's follows."""

        from pynicotine.search import Search  # pylint: disable=import-outside-toplevel

        core.souldigger.db.follow("laia_m")
        self.assertEqual(Search.get_followed_users(), ["laia_m"])

    def test_backup_now(self):

        file_path = core.souldigger.backup_now()
        self.assertTrue(os.path.isfile(file_path))

    def test_public_interest_and_marker(self):
        """The public interest is off by default; who uses Digsikah is remembered."""

        from types import SimpleNamespace
        from pynicotine.slskmessages import AddThingILike
        from pynicotine.slskmessages import RemoveThingILike

        sent = []
        events.connect("queue-network-message", sent.append)
        login = SimpleNamespace(success=True)

        self.assertFalse(config.sections["souldigger"]["public_interest"])
        events.emit("server-login", login)
        self.assertEqual(sent, [])

        config.sections["souldigger"]["public_interest"] = True
        events.emit("server-login", login)
        self.assertIsInstance(sent[0], AddThingILike)
        self.assertEqual(sent[0].item, "digsikah")
        # The interest of the test versions called Souldigger goes away
        self.assertIsInstance(sent[1], RemoveThingILike)
        self.assertEqual(sent[1].item, "souldigger")

        core.souldigger.set_public_interest(False)  # Offline: nothing to send
        self.assertEqual(len(sent), 2)
        self.assertFalse(config.sections["souldigger"]["public_interest"])

        core.souldigger.user_seen_with_marker("laia_m")
        self.assertTrue(core.souldigger.uses_souldigger("laia_m"))
        self.assertFalse(core.souldigger.uses_souldigger("anna"))


class OneFollowingListTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))

        core.init_components(enabled_components={"souldigger", "buddies", "users"})
        config.load_config(isolated_mode=True)
        config.sections["souldigger"]["backup_folder"] = os.path.join(self.temp_path, "Còpies")
        config.sections["words"]["buddies"] = False  # no chat components here
        events.emit("start")

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def test_one_list_of_people_you_follow(self):
        """Following is one list: the database and Nicotine+'s buddy list say the same."""

        database = core.souldigger.db

        # Imported people are only in the database: after logging in they also get the alerts
        database.follow("laia_m", notify_status=True)
        core.souldigger.sync_following()  # what logging in does
        self.assertIn("laia_m", core.buddies.users)
        self.assertTrue(core.buddies.users["laia_m"].notify_status)

        # /add and /rem (only the buddy list) reach the database too
        core.buddies.add_buddy("pau")
        self.assertTrue(database.get_person("pau")["following"])

        core.buddies.remove_buddy("laia_m")
        self.assertFalse(database.get_person("laia_m")["following"])
