# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A broken database doesn't keep Digsikah from opening: the newest backup takes its place."""

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sddb import PathMode


class DamagedDatabaseTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_path, "data", "souldigger.db")
        self.backup_path = os.path.join(self.temp_path, "Còpies")
        self.start()
        core.souldigger.db.follow("laia_m")
        core.souldigger.db.set_path_mode("/music/private", PathMode.LOCKED)

        for index in range(2000):
            core.souldigger.db.add_transfer("down", "laia_m", f"Music\\Album\\{index}.flac", "done")

        shutil.rmtree(self.backup_path, ignore_errors=True)
        core.souldigger.backup_now()
        core.quit()

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def start(self):

        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))
        core.init_components(enabled_components={"souldigger"})
        config.load_config(isolated_mode=True)
        config.sections["souldigger"]["backup_folder"] = self.backup_path
        config.sections["transfers"]["shared"] = [("Music", "/music")]
        events.emit("start")

    def break_file(self, content):
        with open(self.db_path, "wb") as handle:
            handle.write(content)

    def check_recovered(self):

        self.assertTrue(core.souldigger.db.is_open)
        self.assertEqual(core.souldigger.db.get_path_mode("/music/private"), PathMode.LOCKED)
        self.assertIsNone(core.souldigger.db.get_path_mode("/music"))
        self.assertTrue(os.path.isfile(self.db_path + ".damaged"))

    def test_not_a_database(self):
        self.break_file(b"\0" * 40000)
        self.start()
        self.check_recovered()

    def test_empty_file(self):
        self.break_file(b"")
        self.start()
        self.check_recovered()

    def test_broken_inside_after_a_power_cut(self):
        """It opens, but some part of it can't be read."""

        with open(self.db_path, "rb") as handle:
            content = handle.read()

        half = len(content) // 2
        self.break_file(content[:half] + b"\xa5" * 20000 + content[half + 20000:])

        with open(self.db_path + "-wal", "wb"):
            pass

        self.start()
        self.check_recovered()

    def test_without_backup_everything_is_locked(self):

        shutil.rmtree(self.backup_path)
        self.break_file(b"nothing")
        self.start()

        self.assertEqual(core.souldigger.db.get_path_mode("/music"), PathMode.LOCKED)

    def test_healthy_file_is_left_alone(self):

        self.start()
        self.assertIsNone(core.souldigger.db.get_path_mode("/music"))
        self.assertFalse(os.path.exists(self.db_path + ".damaged"))
