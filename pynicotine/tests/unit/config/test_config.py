# SPDX-FileCopyrightText: 2021-2025 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import shutil

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.utils import encode_path

CURRENT_FOLDER_PATH = os.path.dirname(os.path.realpath(__file__))
DATA_FOLDER_PATH = os.path.join(CURRENT_FOLDER_PATH, "temp_data")


class ConfigTest(TestCase):

    def setUp(self):

        config.set_data_folder(DATA_FOLDER_PATH)
        config.set_config_file(os.path.join(DATA_FOLDER_PATH, "temp_config"))
        default_config_path = os.path.join(CURRENT_FOLDER_PATH, "config")

        if not os.path.exists(DATA_FOLDER_PATH):
            os.makedirs(DATA_FOLDER_PATH)

        shutil.copy(default_config_path, config.config_file_path)

        core.init_components(enabled_components={})

    def tearDown(self):
        core.quit()
        self.assertTrue(config.sections)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH)

    def test_load_config(self):
        """Test loading a config file."""

        self.assertEqual(config.defaults["server"]["login"], "")
        self.assertEqual(config.defaults["server"]["passw"], "")

        self.assertEqual(config.sections["server"]["login"], "user123")
        self.assertEqual(config.sections["server"]["passw"], "pass123")
        self.assertEqual(config.sections["server"]["autoreply"], "ääääääää")

    def test_write_config(self):
        """Test writing to a config file."""

        # Verify that changes are saved
        config.sections["server"]["login"] = "newname"
        config.write_configuration()

        with open(encode_path(config.config_file_path), encoding="utf-8") as file_handle:
            self.assertIn("newname", file_handle.read())

        # Verify that the backup is valid
        old_config = encode_path(f"{config.config_file_path}.old")
        self.assertTrue(os.path.exists(old_config))

        with open(old_config, encoding="utf-8") as file_handle:
            self.assertIn("user123", file_handle.read())

        # Reset
        config.sections["server"]["login"] = "user123"
        config.write_configuration()

    def test_length_column_is_shown_once(self):
        """The Duration column of Search used to be hidden: it's shown to who has it saved like that, only once."""

        columns = config.sections["columns"]["sd_file_search"]
        columns["length"] = {"visible": False, "width": 0}
        config.sections["transfers"]["sd_length_column_shown"] = False
        config._migrate_config()  # pylint: disable=protected-access
        self.assertEqual(columns["length"], {"visible": True})

        # Hidden by the person
        columns["length"]["visible"] = False
        config._migrate_config()  # pylint: disable=protected-access
        self.assertFalse(columns["length"]["visible"])

        del columns["length"]

    def test_room_flags_are_shown_once(self):
        """The flags of the people in a room used to be hidden in each room: they come back, only once."""

        rooms = config.sections["columns"]["chat_room"]
        rooms["nicotine"] = {"country": {"visible": False, "width": 0}, "user": {"visible": True, "width": 282}}
        config.sections["transfers"]["sd_room_flags_shown"] = False
        config._migrate_config()  # pylint: disable=protected-access
        self.assertEqual(rooms["nicotine"], {"user": {"visible": True, "width": 282}})

        # Hidden by the person
        rooms["nicotine"]["country"] = {"visible": False, "width": 0}
        config._migrate_config()  # pylint: disable=protected-access
        self.assertFalse(rooms["nicotine"]["country"]["visible"])

        del rooms["nicotine"]

    def test_map_of_downloads_is_shown_once(self):
        """The map and the decades of your downloads used to be hidden: they're shown, only once."""

        options = config.sections["souldigger"]
        options["stats_downloads_hidden"] = ["decades", "map", "new_artists", "genres"]
        options["stats_downloads_map_shown"] = False
        config._migrate_config()  # pylint: disable=protected-access
        self.assertEqual(options["stats_downloads_hidden"], ["new_artists", "genres"])

        # Hidden by the person
        options["stats_downloads_hidden"].append("map")
        config._migrate_config()  # pylint: disable=protected-access
        self.assertEqual(options["stats_downloads_hidden"], ["new_artists", "genres", "map"])

        options["stats_downloads_hidden"] = ["new_artists"]

    def load_with(self, text):
        """The config as it's left after opening the program with these lines saved from before."""

        with open(encode_path(config.config_file_path), "a", encoding="utf-8") as file_handle:
            file_handle.write(text)

        config.config_loaded = False
        config.load_config()

        return config.sections["souldigger"]

    def test_one_speed_for_all_slowdowns(self):
        """There was a limit for each case: the lowest one in use stays."""

        options = self.load_with(
            "\n[souldigger]\nslowdown_schedule = True\nslowdown_schedule_speed = 100\nslowdown_fullscreen = True\n"
            "slowdown_fullscreen_speed = 20\nslowdown_battery = False\nslowdown_battery_speed = 0\n")

        self.assertEqual(options["slowdown_speed"], 20)
        self.assertNotIn("slowdown_fullscreen_speed", options)

        # Next time, the one chosen by the person
        options["slowdown_speed"] = 200
        config.write_configuration()
        self.assertEqual(self.load_with("")["slowdown_speed"], 200)

        with open(encode_path(config.config_file_path), encoding="utf-8") as file_handle:
            self.assertNotIn("slowdown_schedule_speed", file_handle.read())

    def test_settings_that_are_gone(self):
        """What they did is always so, and nobody loses backups or gives away more than before."""

        options = self.load_with(
            "\n[souldigger]\nbackup_keep = 12\nprofile_default_line = False\nsplit_lines = False\n"
            "\n[transfers]\nfifoqueue = True\nrescan_shares_daily = False\n")

        self.assertEqual(options["backup_keep"], 12)
        self.assertFalse(options["profile_default_line"])
        self.assertFalse(config.sections["ctcp"]["enable"])
        self.assertNotIn("split_lines", options)
        self.assertFalse(config.sections["transfers"]["fifoqueue"])
        self.assertTrue(config.sections["transfers"]["rescan_shares_daily"])
        self.assertFalse(config.sections["logging"]["transfers"])

        options["backup_keep"] = 2
        config._migrate_config()  # pylint: disable=protected-access
        self.assertEqual(options["backup_keep"], 4)
