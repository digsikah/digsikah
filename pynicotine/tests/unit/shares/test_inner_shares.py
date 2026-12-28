# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sharing a folder that contains one you already share leaves only the big one, with everything as it was."""

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.sddb import PathMode
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.shares import LOCKED_FOLDER_SUFFIX


class InnerSharesTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        data_folder_path = os.path.join(self.temp_path, "data")
        self.bass_path = os.path.join(self.temp_path, "BASS")
        self.chase_path = os.path.join(self.bass_path, "Drum", "Chase & Status")
        self.album_path = os.path.join(self.chase_path, "Tribe")
        self.song_path = os.path.join(self.album_path, "01 Song.mp3")
        self.open_path = os.path.join(self.chase_path, "02 Open.mp3")

        for folder_path in (data_folder_path, self.album_path):
            os.makedirs(folder_path)

        for file_path in (self.song_path, self.open_path, os.path.join(self.bass_path, "other.mp3")):
            with open(file_path, "wb") as file_handle:
                file_handle.write(b"\0" * 10)

        config.set_data_folder(data_folder_path)
        config.set_config_file(os.path.join(self.temp_path, "config"))
        core.init_components(enabled_components={"shares", "souldigger"})
        core.souldigger.db = SouldiggerDatabase(os.path.join(self.temp_path, "test.db"))
        core.souldigger.db.open()
        transfers = config.sections["transfers"]
        transfers["shared"] = [("Chase & Status", self.chase_path)]
        transfers["buddyshared"] = []
        transfers["trustedshared"] = []
        transfers["sd_joined_shares"] = []
        transfers["sd_share_downloads"] = False
        self.old_name = "Chase & Status\\Tribe\\01 Song.mp3"

    def tearDown(self):
        core.souldigger.db.close()
        core.quit()
        shutil.rmtree(self.temp_path)

    @staticmethod
    def scan():
        core.shares.rescan_shares(rebuild=True, use_thread=False)
        core.shares.load_shares(core.shares.share_dbs, core.shares.share_db_paths)

    def is_shared(self, username, virtual_path):
        return core.shares.file_is_shared(username, virtual_path, core.shares.virtual2real(virtual_path))[0]

    def join(self):
        self.assertEqual(core.shares.add_containing_share(self.bass_path), "BASS")
        self.scan()

    def test_only_the_big_one_stays(self):

        self.join()
        self.assertEqual(config.sections["transfers"]["shared"], [("BASS", self.bass_path)])
        self.assertEqual(len(core.shares.share_dbs["public_files"]), 3)

    def test_locks_access_and_notes_stay(self):

        database = core.souldigger.db

        # The lock can be of the shared folder itself or of something in it
        for locked_path, open_name in (
            (self.album_path, "BASS\\Drum\\Chase & Status\\02 Open.mp3"), (self.chase_path, "BASS\\other.mp3")
        ):
            with self.subTest(locked_path=os.path.basename(locked_path)):
                config.sections["transfers"]["shared"] = [("Chase & Status", self.chase_path)]
                database.set_path_mode(locked_path, PathMode.LOCKED)
                database.grant(locked_path, username="friend")
                self.join()

                for name in (self.old_name, "BASS\\Drum\\Chase & Status\\Tribe\\01 Song.mp3"):
                    self.assertTrue(self.is_shared("friend", name))
                    self.assertFalse(self.is_shared("stranger", name))

                self.assertTrue(self.is_shared("stranger", open_name))
                self.assertEqual(database.get_path_mode(locked_path), PathMode.LOCKED)

    def test_old_name_still_works(self):

        self.join()
        shares = core.shares
        self.assertEqual(shares.virtual2real(self.old_name), self.song_path)
        self.assertTrue(self.is_shared("anyone", self.old_name))
        self.assertTrue(shares.virtual2real("Something else\\a.mp3").startswith("__INVALID_SHARE__"))
        self.assertTrue(shares.virtual2real("Chase & Status 2\\a.mp3").startswith("__INVALID_SHARE__"))

        # Some clients ask for it in lowercase
        self.assertIsNotNone(shares.get_lowercase_path_index("BASS\\Drum\\Chase & Status\\02 Open.mp3".lower()))
        self.assertEqual(shares.get_lowercase_path_index(self.old_name.lower()),
                         shares.get_lowercase_path_index("BASS\\Drum\\Chase & Status\\Tribe\\01 Song.mp3".lower()))

        # And a whole folder, from a list they opened before
        self.assertIn(shares.get_current_folder_path("Chase & Status\\Tribe"), shares.share_dbs["public_streams"])

    def test_old_name_opens_nothing_once_not_shared(self):

        self.join()
        core.shares.remove_share("BASS")
        self.scan()
        self.assertFalse(self.is_shared("anyone", self.old_name))

    def test_old_name_of_a_folder_shared_again_by_itself(self):

        self.join()
        core.shares.remove_share("BASS")
        core.shares.add_share(self.chase_path)
        self.assertEqual(core.shares.virtual2real(self.old_name), self.song_path)

    def test_joined_twice(self):

        self.join()
        core.shares.add_containing_share(self.temp_path)
        self.assertEqual(len(config.sections["transfers"]["shared"]), 1)
        self.assertEqual(core.shares.virtual2real(self.old_name), self.song_path)
        self.assertEqual(core.shares.virtual2real("BASS\\other.mp3"), os.path.join(self.bass_path, "other.mp3"))

    def test_same_name_as_the_big_one(self):
        """D:\\Music\\Music, and later D:\\Music too: what they had in their queues is still found."""

        music_path = os.path.join(self.temp_path, "Music")
        inner_path = os.path.join(music_path, "Music")
        deepest_path = os.path.join(inner_path, "Music")
        shares = core.shares
        config.sections["transfers"]["shared"] = [("Music", deepest_path)]
        os.makedirs(os.path.join(deepest_path, "Album"))

        for folder_path, names in ((music_path, "a both"), (inner_path, "b both"), (deepest_path, "c Album/D")):
            for name in names.split():
                with open(os.path.join(folder_path, f"{name}.mp3"), "wb") as file_handle:
                    file_handle.write(b"\0" * 10)

        for folder_path in (inner_path, music_path):
            self.assertEqual(shares.add_containing_share(folder_path), "Music")

        self.scan()
        self.assertEqual(config.sections["transfers"]["shared"], [("Music", music_path)])

        for name, folder_path in (
            ("a.mp3", music_path), ("Music\\b.mp3", inner_path), ("Music\\Music\\c.mp3", deepest_path),
            # As they were called
            ("b.mp3", inner_path), ("c.mp3", deepest_path), ("Music\\c.mp3", deepest_path),
            ("Album\\D.mp3", deepest_path), ("Music\\Album\\D.mp3", deepest_path),
            # Of two, the one that is called that now
            ("both.mp3", music_path), ("Music\\both.mp3", inner_path)
        ):
            with self.subTest(name=name):
                real_path = os.path.join(folder_path, *name.replace("Music\\", "").split("\\"))
                name = f"Music\\{name}"
                self.assertEqual(shares.virtual2real(name), real_path)
                self.assertTrue(self.is_shared("anyone", name))
                self.assertEqual(shares.file_path_index[shares.get_lowercase_path_index(name.lower())], real_path)
                self.assertEqual(shares.virtual2real(name.lower(), is_lowercase_path=True), real_path)

        # One that isn't anywhere
        self.assertFalse(self.is_shared("anyone", "Music\\z.mp3"))
        self.assertIsNone(shares.get_lowercase_path_index("music\\z.mp3"))

        for name, current_name in (("Music\\Album", "Music\\Music\\Music\\Album"), ("Music\\Music",) * 2):
            self.assertEqual(shares.get_current_folder_path(name), current_name)
            self.assertEqual(shares.get_current_folder_path(name + LOCKED_FOLDER_SUFFIX),
                             current_name + LOCKED_FOLDER_SUFFIX)

    def test_download_folder_stays_apart(self):
        """It has its own switch."""

        transfers = config.sections["transfers"]
        transfers["downloaddir"] = self.chase_path
        transfers["sd_share_downloads"] = True
        self.assertEqual(core.shares.get_inner_shares(self.bass_path), [])
        transfers["sd_share_downloads"] = False
        self.assertEqual(core.shares.get_inner_shares(self.bass_path), [("Chase & Status", self.chase_path)])

    def test_nothing_changes_if_it_cannot_be_read(self):

        self.assertIsNone(core.shares.add_containing_share(os.path.join(self.temp_path, "missing")))
        self.assertEqual(config.sections["transfers"]["shared"], [("Chase & Status", self.chase_path)])
