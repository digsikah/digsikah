# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A backup brings everything back: on this computer, on a new one, and from another version."""

import os
import shutil
import sqlite3
import sys
import tempfile
import time

from contextlib import closing
from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdbackup
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sddb import BEFORE_UPDATE_FILE_NAME
from pynicotine.sddb import DAY
from pynicotine.sddb import SCHEMA_MIGRATIONS
from pynicotine.sddb import SCHEMA_VERSION
from pynicotine.sddb import DatabaseError
from pynicotine.sddb import NewerDatabaseError
from pynicotine.sddb import PathMode
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.sddb import is_from_newer_version
from pynicotine.sddb import normalize_path


class RestoreTestCase(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        self.backup_path = os.path.join(self.temp_path, "100% mus #1")
        self.old_home = self.make_folder("Users", "Laia")
        self.new_home = self.make_folder("Users", "laia_m")
        self.open_computer("old", self.old_home)

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def make_folder(self, *names):
        path = os.path.join(self.temp_path, *names)
        os.makedirs(path, exist_ok=True)
        return path

    def open_computer(self, name, home):
        """Opens the program with the data of that computer: a name not used before is a new one."""

        self.computer, self.home = name, home
        data_path = os.path.join(self.temp_path, name)

        with patch.dict(os.environ, {"HOME": home, "USERPROFILE": home}):
            config.set_data_folder(data_path)
            config.set_config_file(os.path.join(data_path, "config"))
            core.init_components(enabled_components={"souldigger", "search", "wishes"})
            events.emit("start")

        config.sections["souldigger"]["backup_folder"] = self.backup_path

    def restart(self):
        core.quit()
        self.open_computer(self.computer, self.home)

    def back_up(self):
        with patch.dict(os.environ, {"HOME": self.home, "USERPROFILE": self.home}):
            return core.souldigger.backup_now()

    def restore(self, file_path):
        summary = sdbackup.prepare(file_path, config)
        sdbackup.accept(summary, config)
        self.restart()
        return summary


class NewComputerTest(RestoreTestCase):

    def fill(self):

        self.music = self.make_folder("Users", "Laia", "Music")
        self.gems = os.path.join(self.music, "Gems")
        self.usb = os.path.join(self.temp_path, "usb", "FLAC")
        db = core.souldigger.db
        db.follow("anna", note="Vinyl", notify_status=True)
        group_id = db.create_group("Friends")
        db.add_group_member(group_id, "anna")
        db.set_path_mode(self.gems, PathMode.LOCKED)
        db.set_path_mode(self.usb, PathMode.INVISIBLE)
        db.grant(self.gems, group_id=group_id)
        db.set_public_note(self.gems, "Ask me")
        db.ban("leech", note="Rude")
        db.add_transfer("down", "anna", "Music\\a.flac", "done")
        core.wishes.db.add_wish("aphex twin", auto_download=True)

        config.sections["server"].update({"login": "laia", "passw": "secret-word"})
        config.sections["transfers"].update({
            "shared": [("Music", self.music), ("FLAC", self.usb)], "uploadslots": 7, "afterfinish": "run-me"})
        config.sections["userinfo"]["descr"] = "'Hi!\\nI like vinyl'"
        config.sections["ui"]["width"] = 4000
        config.sections["ui"]["sd_accent"] = "cirera"

        picture_path = os.path.join(config.data_folder_path, "profile-picture.png")

        with open(picture_path, "wb") as handle:
            handle.write(b"picture")

        config.sections["userinfo"]["pic"] = picture_path

    def test_everything_comes_back(self):

        self.fill()
        backup_path = self.back_up()
        core.quit()

        # The same music, with another username
        shutil.move(self.music, os.path.join(self.new_home, "Music"))
        new_music = os.path.join(self.new_home, "Music")
        self.open_computer("new", self.new_home)
        summary = self.restore(backup_path)

        self.assertEqual((summary.shared_folders, summary.locks, summary.following, summary.wishes), (2, 2, 1, 1))
        db = core.souldigger.db
        person = db.get_person("anna")
        self.assertEqual((person["following"], person["private_note"], person["notify_status"]), (1, "Vinyl", 1))
        self.assertEqual(db.get_group_members(db.get_group_id("Friends")), ["anna"])
        self.assertEqual(db.get_ban("leech")["note"], "Rude")
        self.assertEqual(db.count_all_finished("down"), 1)
        self.assertEqual(db.get_wish("aphex twin")["auto_download"], 1)

        # The locks went with the folder; the disk that isn't plugged in keeps its own
        new_gems = os.path.join(new_music, "Gems")
        self.assertEqual(config.sections["transfers"]["shared"], [("Music", new_music), ("FLAC", self.usb)])
        self.assertEqual(db.get_path_mode(new_gems), PathMode.LOCKED)
        self.assertEqual(db.get_public_note(new_gems), "Ask me")
        self.assertEqual(db.get_granted_paths("anna"), [db.normalize_path(new_gems)])
        self.assertEqual(db.get_path_mode(self.usb), PathMode.INVISIBLE)

        self.assertEqual(config.sections["transfers"]["uploadslots"], 7)
        self.assertEqual(config.sections["userinfo"]["descr"], "'Hi!\\nI like vinyl'")
        self.assertEqual(config.sections["ui"]["sd_accent"], "cirera")

        with open(config.sections["userinfo"]["pic"], "rb") as handle:
            self.assertEqual(handle.read(), b"picture")

        self.assertTrue(config.sections["userinfo"]["pic"].startswith(config.data_folder_path))

        # What stays out, and nothing left behind
        self.assertEqual(config.sections["server"]["login"], "laia")
        self.assertTrue(config.need_config())
        self.assertEqual(config.sections["transfers"]["afterfinish"], "")
        self.assertEqual(config.sections["ui"]["width"], config.defaults["ui"]["width"])
        self.assertFalse([name for name in os.listdir(config.data_folder_path) if "restore" in name or "check" in name])
        self.assertEqual(db._query("SELECT name FROM sqlite_master WHERE name LIKE 'backup_%'"), [])

    def test_no_password_in_the_file(self):

        self.fill()

        with open(self.back_up(), "rb") as handle:
            content = handle.read()

        self.assertNotIn(b"secret-word", content)
        self.assertNotIn(b"run-me", content)

    def test_same_computer_goes_back(self):
        """What came after the backup goes away, and the password of the same user stays."""

        self.fill()
        backup_path = self.back_up()
        core.souldigger.db.unfollow("anna")
        core.search.add_wish("later wish", auto_search=False)
        config.sections["transfers"]["uploadslots"] = 1
        config.sections["ui"]["sd_font_size"] = "large"
        self.restore(backup_path)

        self.assertEqual(core.souldigger.db.get_following(), ["anna"])
        self.assertIsNone(core.souldigger.db.get_wish("later wish"))
        self.assertFalse(core.search.is_wish("later wish"))
        self.assertTrue(core.search.is_wish("aphex twin"))
        self.assertEqual(config.sections["transfers"]["uploadslots"], 7)
        self.assertEqual(config.sections["ui"]["sd_font_size"], "normal")
        self.assertEqual(config.sections["server"]["passw"], "secret-word")

    def test_interrupted_and_done_again(self):

        self.fill()
        backup_path = self.back_up()
        summary = sdbackup.prepare(backup_path, config)
        core.souldigger.db.unfollow("anna")
        sdbackup.accept(summary, config)
        core.quit()

        with patch.object(sdbackup, "_restore_files", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.open_computer(self.computer, self.home)

        self.open_computer(self.computer, self.home)
        self.assertEqual(core.souldigger.db.get_following(), ["anna"])
        self.assertEqual(config.sections["transfers"]["uploadslots"], 7)

    def test_cannot_be_put_in_place(self):
        """Digsikah opens with what it had."""

        self.fill()
        summary = sdbackup.prepare(self.back_up(), config)
        core.souldigger.db.follow("marc")
        sdbackup.accept(summary, config)

        with patch.object(sdbackup, "_move_rules", side_effect=OSError("no")):
            self.restart()

        self.assertIn("marc", core.souldigger.db.get_following())
        self.assertEqual(config.sections["transfers"]["afterfinish"], "run-me")

        self.restart()
        self.assertIn("marc", core.souldigger.db.get_following())

    def test_only_looking_changes_nothing(self):

        self.fill()
        backup_path = self.back_up()
        core.souldigger.db.follow("marc")
        sdbackup.prepare(backup_path, config)
        sdbackup.cancel(config)
        self.restart()

        self.assertIn("marc", core.souldigger.db.get_following())
        self.assertEqual(os.listdir(self.backup_path), [os.path.basename(backup_path)])

    def test_file_made_to_do_harm(self):
        """Nothing in a backup can run a program or send your password elsewhere."""

        self.fill()
        backup_path = self.back_up()

        with closing(sqlite3.connect(backup_path)) as connection:
            connection.executemany("INSERT INTO backup_settings VALUES (?, ?, ?)", [
                ("server", "server", "('evil.example', 1)"), ("transfers", "afterfinish", "evil"),
                ("players", "npothercommand", "evil"), ("plugins", "enabled", "['evil']"),
                ("transfers", "uploadslots", "not a number"), ("transfers", "shared", "[(")])
            connection.execute("INSERT INTO backup_files VALUES ('../evil.txt', x'00')")
            connection.commit()

        self.restore(backup_path)
        self.assertEqual(config.sections["server"]["server"], config.defaults["server"]["server"])
        self.assertEqual(config.sections["transfers"]["afterfinish"], "run-me")  # the one of this computer
        self.assertEqual(config.sections["players"]["npothercommand"], "")
        self.assertEqual(config.sections["plugins"]["enabled"], [])
        self.assertFalse(os.path.exists(os.path.join(self.temp_path, "evil.txt")))

    def test_backup_without_settings(self):
        """Those made before the settings were in them."""

        self.fill()
        backup_path = core.souldigger.db.backup(self.backup_path)
        core.souldigger.db.unfollow("anna")
        summary = self.restore(backup_path)

        self.assertFalse(summary.has_settings)
        self.assertEqual(core.souldigger.db.get_following(), ["anna"])
        self.assertEqual(config.sections["transfers"]["uploadslots"], 7)
        self.assertEqual(config.sections["server"]["passw"], "secret-word")


class OtherVersionTest(RestoreTestCase):

    def make_old_database(self, file_path, version):

        with closing(sqlite3.connect(file_path)) as connection:
            for script in SCHEMA_MIGRATIONS[:version]:
                connection.executescript(script)

            connection.execute("INSERT INTO people (username, following, private_note) VALUES ('anna', 1, 'Vinyl')")
            connection.execute("INSERT INTO groups (name, created_at) VALUES ('Friends', 1)")
            connection.execute("INSERT INTO path_rules (path, mode, updated_at) VALUES (?, 'locked', 1)",
                               (normalize_path("/music/gems", sys.platform == "win32"),))
            connection.execute("INSERT INTO wishes (query, created_at) VALUES ('aphex twin', 1)")
            connection.execute(f"PRAGMA user_version = {version:d}")
            connection.commit()

    def check_old_data(self, db):

        self.assertEqual(db.schema_version, SCHEMA_VERSION)
        self.assertEqual(db.get_person("anna")["private_note"], "Vinyl")
        self.assertIsNotNone(db.get_group_id("Friends"))
        self.assertEqual(db.get_path_mode("/music/gems"), PathMode.LOCKED)
        self.assertIsNotNone(db.get_wish("aphex twin"))

    def test_backup_of_every_old_version(self):

        for version in range(1, SCHEMA_VERSION + 1):
            with self.subTest(version=version):
                file_path = os.path.join(self.temp_path, f"old-{version}.db")
                self.make_old_database(file_path, version)
                self.restore(file_path)
                self.check_old_data(core.souldigger.db)

    def test_copy_before_an_update(self):

        core.quit()
        database_path = os.path.join(self.temp_path, "updated", "souldigger.db")
        copy_path = os.path.join(self.temp_path, "updated", BEFORE_UPDATE_FILE_NAME)
        self.make_folder("updated")
        self.make_old_database(database_path, SCHEMA_VERSION - 1)
        self.open_computer("updated", self.old_home)
        self.check_old_data(core.souldigger.db)

        with closing(sqlite3.connect(copy_path)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION - 1)

        # Only when something changes
        os.remove(copy_path)
        self.restart()
        self.assertFalse(os.path.exists(copy_path))

    def test_newer_backup_is_refused(self):

        core.souldigger.db.follow("anna")
        backup_path = self.back_up()

        with closing(sqlite3.connect(backup_path)) as connection:
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
            connection.commit()

        with self.assertRaises(NewerDatabaseError):
            sdbackup.prepare(backup_path, config)

        self.assertFalse(is_from_newer_version())

    def test_newer_database_is_known(self):

        core.quit()

        with closing(sqlite3.connect(os.path.join(self.temp_path, "old", "souldigger.db"))) as connection:
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
            connection.commit()

        self.assertTrue(is_from_newer_version())

    def test_damaged_backup_is_refused(self):

        for index in range(3000):
            core.souldigger.db.add_transfer("down", "anna", f"Music\\{index}.flac", "done")

        backup_path = self.back_up()

        with open(backup_path, "r+b") as handle:
            handle.seek(os.path.getsize(backup_path) // 2)
            handle.write(b"\xa5" * 20000)

        with self.assertRaises(DatabaseError):
            sdbackup.prepare(backup_path, config)


class WeeklyBackupTest(RestoreTestCase):

    def test_empty_copies_dont_push_out_the_good_ones(self):
        """A new computer with the same folder in the cloud."""

        core.souldigger.db.follow("anna")
        shutil.rmtree(self.backup_path, ignore_errors=True)
        now = time.time()

        for days in range(40, 36, -1):
            core.souldigger.db.backup(self.backup_path, now=now - days * DAY)

        names = sorted(os.listdir(self.backup_path))
        core.quit()
        self.open_computer("new", self.new_home)
        core.souldigger._run_maintenance()
        self.assertEqual(sorted(os.listdir(self.backup_path)), names)

    def test_date_is_the_one_in_the_name(self):
        """Copied from another disk, or downloaded from the cloud, the file is of today."""

        core.souldigger.db.follow("anna")
        now = time.time()
        core.souldigger.db.backup(self.backup_path, now=now - 8 * DAY)
        self.assertTrue(core.souldigger.is_backup_due())

        core.souldigger.db.backup(self.backup_path, now=now - 2 * DAY)
        self.assertFalse(core.souldigger.is_backup_due())

        # Made with the clock wrong
        core.souldigger.db.backup(self.backup_path, now=now + 400 * DAY)
        self.assertTrue(core.souldigger.is_backup_due())

    def test_told_when_it_fails_for_a_week(self):

        told = []
        core.souldigger.db.follow("anna")

        with open(self.backup_path, "w", encoding="utf-8"):
            pass  # a file where the folder should be

        def schedule(**kwargs):
            if kwargs.get("callback_args"):
                told.append(kwargs["callback_args"])

        with patch("pynicotine.sddb.events") as fake_events:
            fake_events.schedule = schedule
            core.souldigger._run_maintenance()
            self.assertEqual(told, [])

            core.souldigger.db.set_meta("backup_failing_since", str(int(time.time() - 8 * DAY)))
            core.souldigger._run_maintenance()
            core.souldigger._run_maintenance()
            self.assertEqual(told, [("souldigger-backup-failed", self.backup_path)])

    def test_lost_database(self):
        """Without it nobody knows what was locked."""

        core.souldigger.db.set_path_mode("/music/gems", PathMode.LOCKED)
        self.back_up()
        core.quit()
        os.remove(os.path.join(self.temp_path, "old", "souldigger.db"))
        config.set_data_folder(os.path.join(self.temp_path, "old"))

        self.open_computer("old", self.old_home)
        self.assertEqual(core.souldigger.db.get_path_mode("/music/gems"), PathMode.LOCKED)

    def test_moved_disk(self):
        """Whole disks and folders, one in the place of the other. Windows paths, on any system."""

        for old_path, new_path, expected_path in (
            ("E:\\", "F:\\", "f:\\gems"),
            ("E:\\", "F:\\Music", "f:\\music\\gems"),
            ("E:\\Music", "F:\\", "f:\\gems")
        ):
            with self.subTest(old_path=old_path, new_path=new_path):
                database = SouldiggerDatabase(":memory:", case_insensitive_paths=True)
                database.open()
                database.set_path_mode(old_path.rstrip("\\") + "\\Gems", PathMode.LOCKED)
                database.move_path(old_path, new_path)
                self.assertEqual(list(database.get_scan_levels()), [expected_path])
                database.close()
