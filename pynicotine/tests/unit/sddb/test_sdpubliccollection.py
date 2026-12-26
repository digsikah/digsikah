# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

""""My collection" says only what is public, and only to who you choose."""

import os
import shutil
import tempfile

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdpubliccollection
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sddb import PathMode
from pynicotine.sdprofiletext import build_profile_text
from pynicotine.sdprofiletext import split_collection_lines
from pynicotine.sdprofiletext import split_profile_text
from pynicotine.sdpubliccollection import get_public_collection
from pynicotine.sdstats import FileTags

ROOT = os.path.join(os.sep, "music")
TAGS = {"Congo Natty - Jungle": ("Congo Natty", "Ragga Jungle"), "INNA - Hot": ("INNA", "eurodance"),
        "Secret - Demo": ("Secret", "Techno")}


class PublicCollectionTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))
        core.init_components(enabled_components={"souldigger", "users"})
        config.load_config(isolated_mode=True)
        config.sections["souldigger"]["backup_folder"] = os.path.join(self.temp_path, "Còpies")
        events.emit("start")

        self.files = {}

        for folder_name, num_files in (("Congo Natty - Jungle", 3), ("INNA - Hot", 1), ("Secret - Demo", 4)):
            for number in range(num_files):
                self.files[os.path.join(ROOT, folder_name, f"{number}.flac")] = ("", 1000000, None, None)

        self.files[os.path.join(ROOT, "INNA - Hot", "cover.jpg")] = ("", 500000, None, None)
        shares = SimpleNamespace(share_dbs={"public_files": self.files}, get_shared_folders=lambda: [[("Music", ROOT)]])
        self.patches = [
            patch.object(core, "shares", shares),
            patch.dict(sdpubliccollection.FOLDER_ARTISTS,
                       {os.path.join(ROOT, name): tags[0] for name, tags in TAGS.items()}, clear=True),
            patch.dict(sdpubliccollection.FOLDER_GENRES,
                       {os.path.join(ROOT, name): tags[1] for name, tags in TAGS.items()}, clear=True),
            patch.dict(sdpubliccollection.SONG_ALBUMS, clear=True)
        ]

        for patcher in self.patches:
            patcher.start()

        self.options = config.sections["souldigger"]
        config.sections["userinfo"]["descr"] = repr("Hi")

        # The settings of the other tests stay when they all run together
        self.options["profile_city"] = ""

        for key in ("profile_rules", "profile_sections", "profile_recommended"):
            self.options[key] = []

        self.options["profile_wishes_visible"] = "nobody"

        for part in ("size", "genres", "artists"):
            self.options[f"profile_collection_{part}"] = True

    def tearDown(self):

        for patcher in self.patches:
            patcher.stop()

        core.quit()
        shutil.rmtree(self.temp_path)

    def lock(self, *names, mode=PathMode.LOCKED):
        core.souldigger.db.set_path_mode(os.path.join(ROOT, *names), mode)

    def read_tags(self):

        sdpubliccollection.set_song_albums({
            file_path: os.path.basename(os.path.dirname(file_path)) for file_path in self.files
            if file_path.endswith(".flac")})

    def test_albums_are_not_said_until_every_tag_is_read(self):

        self.options["profile_collection_visible"] = "everyone"
        self.assertEqual(get_public_collection().num_albums, 0)
        self.assertNotIn("album", build_profile_text("anna"))

        self.read_tags()
        self.assertIn("9 files, 2 albums", build_profile_text("anna"))

    def test_albums_are_known_from_the_other_times(self):

        core.souldigger.db.set_file_tags({
            file_path: (FileTags(album=os.path.basename(os.path.dirname(file_path))), 1) for file_path in self.files
            if file_path.endswith(".flac")})
        self.assertEqual(get_public_collection().num_albums, 2)

    def test_nobody_sees_it_by_default(self):

        self.assertEqual(config.defaults["souldigger"]["profile_collection_visible"], "nobody")
        self.options["profile_collection_visible"] = "nobody"
        self.assertEqual(build_profile_text("anna", followed=True), "Hi")

    def test_only_who_you_choose_sees_it(self):

        self.options["profile_collection_visible"] = "following"
        self.assertIn("Congo Natty", build_profile_text("anna", followed=True))
        self.assertEqual(build_profile_text("anna", followed=False), "Hi")

    def test_locked_folders_do_not_count(self):
        """Not even right after the lock, before the shares are scanned again."""

        self.options["profile_collection_visible"] = "everyone"
        self.assertEqual(get_public_collection().num_files, 9)

        self.read_tags()
        self.assertEqual(get_public_collection().num_albums, 2)  # one song isn't an album

        for mode in (PathMode.LOCKED, PathMode.INVISIBLE):
            self.lock("Secret - Demo", mode=mode)
            collection = get_public_collection()
            self.assertEqual((collection.num_files, collection.num_albums, collection.num_bytes), (5, 1, 4500000))
            self.assertNotIn("Secret", collection.artists)
            self.assertNotIn("Techno", dict(collection.genres))
            self.assertNotIn("Secret", build_profile_text("anna"))

    def test_the_closest_lock_decides(self):

        self.lock()
        self.assertIsNone(get_public_collection())
        self.lock("INNA - Hot", mode=PathMode.PUBLIC)
        self.lock("INNA - Hot", "0.flac")
        collection = get_public_collection()
        self.assertEqual((collection.num_files, collection.num_songs, collection.artists), (1, 0, ()))

    def test_nothing_while_the_shares_are_being_scanned(self):

        self.options["profile_collection_visible"] = "everyone"
        core.shares.share_dbs.clear()
        self.assertEqual(build_profile_text("anna"), "Hi")

    def test_each_part_can_be_left_out(self):

        self.options["profile_collection_visible"] = "everyone"

        for part, text in (("size", "FLAC"), ("genres", "Ragga Jungle"), ("artists", "INNA")):
            self.assertIn(text, build_profile_text("anna"))
            self.options[f"profile_collection_{part}"] = False
            self.assertNotIn(text, build_profile_text("anna"))

        self.assertEqual(build_profile_text("anna"), "Hi")

    def test_it_is_read_back(self):

        self.options["profile_collection_visible"] = "everyone"
        rest, blocks = split_profile_text(build_profile_text("anna"))
        self.assertEqual(rest, "Hi")
        before, genres, after = split_collection_lines(blocks["collection"])
        self.assertEqual(before[1], "100% FLAC")
        self.assertEqual(genres, [("Techno", 50), ("Ragga Jungle", 38), ("eurodance", 12)])
        self.assertEqual(len(after), 1)

        # Written by hand, it's only text
        self.assertEqual(split_collection_lines(["I like: Dub (a lot)", "x"]), (["I like: Dub (a lot)", "x"], [], []))
