# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A shared folder in a disk that is unplugged, or in a network drive that goes away."""

import os
import shutil
import sys
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sddb import PathMode
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.sdwatcher import find_moved_paths
from pynicotine.sdwatcher import look_at_folders
from pynicotine.shares import PermissionLevel
from pynicotine.shares import Scanner


class ListWriter:
    """Runs the scanner here, to break the disk halfway."""

    def __init__(self):
        self.items = []

    def send(self, item):
        self.items.append(item)

    def close(self):
        pass


class UnavailableFoldersTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        data_folder_path = os.path.join(self.temp_path, "data")
        self.laptop_path = os.path.join(self.temp_path, "Laptop")
        self.disk_path = os.path.join(self.temp_path, "Disk")
        self.unplugged_path = os.path.join(self.temp_path, "unplugged")
        self.album_path = os.path.join(self.disk_path, "Artist", "Album")
        self.song_path = os.path.join(self.album_path, "01 Song.mp3")
        self.demo_path = os.path.join(self.disk_path, "Demos", "Demo.mp3")

        for folder_path in (data_folder_path, self.laptop_path, self.album_path, os.path.dirname(self.demo_path)):
            os.makedirs(folder_path)

        for file_path in (self.song_path, self.demo_path, os.path.join(self.laptop_path, "Hit.mp3")):
            self.write(file_path)

        config.set_data_folder(data_folder_path)
        config.set_config_file(os.path.join(data_folder_path, "temp_config"))
        core.init_components(enabled_components={"users", "shares", "buddies", "network_filter", "souldigger"})
        core.souldigger.db = SouldiggerDatabase(":memory:")
        core.souldigger.db.open()

        config.sections["transfers"]["shared"] = [("Laptop", self.laptop_path), ("Disk", self.disk_path)]
        config.sections["transfers"]["buddyshared"] = []
        config.sections["transfers"]["trustedshared"] = []
        self.lock(self.demo_path)

    def tearDown(self):
        core.souldigger.db.close()
        core.quit()
        shutil.rmtree(self.temp_path)

    @staticmethod
    def write(file_path, size=100):
        with open(file_path, "wb") as file_handle:
            file_handle.write(b"\0" * size)

    def unplug(self):
        os.rename(self.disk_path, self.unplugged_path)

    def plug(self):
        os.rename(self.unplugged_path, self.disk_path)

    def rescan(self, **options):

        core.shares.close_shares(core.shares.share_dbs)
        self.assertTrue(core.shares.rescan_shares(use_thread=False, **options))
        core.shares.load_shares(core.shares.share_dbs, core.shares.share_db_paths)

    def lock(self, path, level=PermissionLevel.BUDDY):
        core.shares.set_locked_paths([path], level, rescan=False)
        self.rescan()

    @staticmethod
    def get_files(level="public"):
        return {path: core.shares.share_dbs[f"{level}_files"][path] for path in core.shares.share_dbs[f"{level}_files"]}

    def get_everything(self):
        return {name: {key: database[key] for key in database} for name, database in core.shares.share_dbs.items()
                if name not in {"words", "lowercase_paths"}}

    def test_unplugged_disk_stays_shared(self):

        before = self.get_everything()
        self.unplug()
        self.rescan()

        self.assertEqual(self.get_everything(), before)
        self.assertEqual(core.shares.unavailable_shares, [("Disk", self.disk_path)])

        # Again and again, also reading everything from the start
        self.rescan()
        self.rescan(rebuild=True)
        self.assertEqual(self.get_everything(), before)

        self.plug()
        self.rescan()
        self.assertEqual(self.get_everything(), before)
        self.assertEqual(core.shares.unavailable_shares, [])

    def test_the_rest_is_scanned(self):

        self.unplug()
        new_path = os.path.join(self.laptop_path, "New.mp3")
        self.write(new_path)
        self.rescan()

        self.assertIn(new_path, self.get_files())
        self.assertIn(self.song_path, self.get_files())
        self.assertEqual(core.shares.virtual2real("Disk\\Artist\\Album\\01 Song.mp3"), self.song_path)

    def test_locks_work_without_the_disk(self):

        self.unplug()
        hit_path = os.path.join(self.laptop_path, "Hit.mp3")

        # In another folder, and in the disk itself
        self.lock(hit_path)
        self.lock(self.album_path, PermissionLevel.TRUSTED)

        self.assertEqual(set(self.get_files()), set())
        self.assertEqual(set(self.get_files("buddy")), {hit_path, self.demo_path})
        self.assertEqual(set(self.get_files("trusted")), {self.song_path})

        self.plug()
        self.rescan()
        self.assertEqual(set(self.get_files("buddy")), {hit_path, self.demo_path})
        self.assertEqual(set(self.get_files("trusted")), {self.song_path})

    def test_stop_sharing_without_the_disk(self):

        self.unplug()
        config.sections["transfers"]["shared"] = [("Disk", self.disk_path)]
        self.rescan()
        self.assertEqual(set(self.get_files()), {self.song_path})

        config.sections["transfers"]["shared"] = [("Laptop", self.laptop_path)]
        self.rescan()
        self.assertNotIn(self.song_path, self.get_files())
        self.assertEqual(self.get_files("buddy"), {})
        self.assertEqual(core.shares.unavailable_shares, [])

    def test_force_leaves_it_out(self):

        self.unplug()
        self.rescan(force=True)
        self.assertEqual(set(self.get_files()), {os.path.join(self.laptop_path, "Hit.mp3")})

    def test_deleted_album_leaves(self):

        shutil.rmtree(self.album_path)
        self.rescan()
        self.assertNotIn(self.song_path, self.get_files())

    def test_changes_made_elsewhere_are_read(self):

        self.unplug()
        self.rescan()
        self.plug()
        self.write(self.song_path, size=101)
        os.utime(self.song_path, (1, 1))
        self.rescan()
        self.assertEqual(self.get_files()[self.song_path][1], 101)

    def _scan_here(self, break_at):
        """Scan without a process. The disk goes away just before reading the folder break_at."""

        core.shares.close_shares(core.shares.share_dbs)
        writer = ListWriter()
        scanner = Scanner(writer, core.shares.get_shared_folders(), core.shares.share_db_paths,
                          path_levels=core.shares.get_scan_levels(), casefold_paths=(sys.platform == "win32"))
        scandir = os.scandir

        def failing_scandir(path):
            if os.fsdecode(path) == break_at:
                self.unplug()
            return scandir(path)

        with patch("pynicotine.shares.os.scandir", failing_scandir):
            scanner.run()

        core.shares.load_shares(core.shares.share_dbs, core.shares.share_db_paths)
        return scanner

    def test_unplugged_halfway(self):

        before = self.get_everything()

        for break_at in (os.path.dirname(self.album_path), self.album_path, os.path.dirname(self.demo_path)):
            with self.subTest(break_at=break_at):
                scanner = self._scan_here(break_at)
                self.assertEqual(scanner.unavailable_folders, [self.disk_path])
                self.assertEqual(self.get_everything(), before)
                self.plug()

    def test_network_drive_that_fails_for_a_moment(self):

        before = self.get_everything()
        scandir = os.scandir
        core.shares.close_shares(core.shares.share_dbs)
        scanner = Scanner(ListWriter(), core.shares.get_shared_folders(), core.shares.share_db_paths,
                          path_levels=core.shares.get_scan_levels(), casefold_paths=(sys.platform == "win32"))

        def failing_scandir(path):
            if os.fsdecode(path) == self.album_path:
                raise OSError(5, "Input/output error")
            return scandir(path)

        with patch("pynicotine.shares.os.scandir", failing_scandir):
            scanner.run()

        core.shares.load_shares(core.shares.share_dbs, core.shares.share_db_paths)
        self.assertEqual(self.get_everything(), before)

    def test_scan_stopped_halfway_keeps_the_previous_one(self):

        before = self.get_everything()
        core.shares.close_shares(core.shares.share_dbs)
        scanner = Scanner(ListWriter(), core.shares.get_shared_folders(), core.shares.share_db_paths)

        with patch.object(Scanner, "replace_databases", side_effect=SystemExit), self.assertRaises(SystemExit):
            scanner.run()

        core.shares.load_shares(core.shares.share_dbs, core.shares.share_db_paths)
        self.assertEqual(self.get_everything(), before)

    def test_downloads_go_on_when_the_disk_is_back(self):

        core.init_components(enabled_components={"users", "shares", "buddies", "downloads"})
        downloads = core.downloads

        with (patch.object(type(downloads), "_retry_failed_io_downloads") as retry,
              patch.object(downloads, "_retry_io_downloads_timer_id", 1)):
            events.emit("shares-unavailable", [("Disk", self.disk_path)])
            retry.assert_not_called()
            events.emit("shares-unavailable", [])
            retry.assert_called_once()

    # Folder watcher #

    def test_unplugged_disk_is_not_a_change(self):

        roots = [self.laptop_path, self.disk_path]
        before, unavailable_paths = look_at_folders(roots, None)
        self.assertEqual(unavailable_paths, [])

        self.unplug()
        after, unavailable_paths = look_at_folders(roots, before)
        self.assertEqual(after, before)
        self.assertEqual(unavailable_paths, [self.disk_path])

    def test_lock_stays_in_the_unplugged_disk(self):
        """A copy of a locked song in the computer doesn't take the lock of the one in the disk."""

        database = core.souldigger.db
        roots = [self.laptop_path, self.disk_path]
        before, _unavailable_paths = look_at_folders(roots, None)

        self.unplug()
        self.write(os.path.join(self.laptop_path, "Demo.mp3"))
        os.utime(self.laptop_path, (1, 1))
        after, _unavailable_paths = look_at_folders(roots, before)

        self.assertNotEqual(after, before)
        self.assertEqual(find_moved_paths(database, before, after, self.get_files("buddy")), [])
        self.assertEqual(database.get_path_mode(self.demo_path), PathMode.LOCKED)
