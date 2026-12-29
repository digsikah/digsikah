# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The text others read in your profile, with each block for whoever may see it."""

import os
import shutil
import tempfile

from types import SimpleNamespace
from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sdprofiletext import build_profile_text
from pynicotine.sdprofiletext import merge_sections
from pynicotine.sdprofiletext import split_collection_lines
from pynicotine.sdprofiletext import split_profile_text
from pynicotine.sdprofiletext import split_rules
from pynicotine.utils import unescape


class ProfileTextTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))

        core.init_components(enabled_components={"souldigger", "users"})
        config.load_config(isolated_mode=True)
        config.sections["souldigger"]["backup_folder"] = os.path.join(self.temp_path, "Còpies")
        events.emit("start")

        options = config.sections["souldigger"]
        config.sections["userinfo"]["descr"] = repr("Vinyl rips from Barcelona.")
        options["profile_rules"] = ["Ask before a whole discography.", "  "]
        options["profile_sections"] = [["Looking for", "Japanese jazz"], ["", ""]]
        options["profile_rules_visible"] = options["profile_sections_visible"] = "everyone"
        options["profile_city"] = ""
        options["profile_recommended"] = []
        options["profile_wishes_visible"] = "nobody"
        options["profile_recommended_visible"] = options["profile_city_visible"] = "everyone"
        config.sections["transfers"]["shared"] = []
        options["profile_default_line"] = True

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def test_everyone_sees_everything_by_default(self):

        text = build_profile_text("stranger")
        self.assertEqual(text, ("Vinyl rips from Barcelona.\n\n" + _("My rules")
                                + ":\n· Ask before a whole discography.\n\nLooking for: Japanese jazz"))

    def test_your_collection_is_never_sent(self):
        """Not even by who chose it when it could be chosen: the option is forgotten."""

        with open(config.config_file_path, "a", encoding="utf-8") as file_handle:
            file_handle.write("\n[souldigger]\nprofile_collection_visible = everyone\nprofile_collection_size = True\n")

        config.load_config(isolated_mode=True)
        config.sections["souldigger"]["profile_default_line"] = False
        core.shares = SimpleNamespace(share_dbs={"public_files": {
            os.path.join(os.sep, "music", "INNA - Hot", "1.flac"): ("", 1000000, None, None)}}, quit=lambda: None)
        self.addCleanup(setattr, core, "shares", None)

        for username, followed in (("stranger", False), ("friend", True), (None, None)):
            text = build_profile_text(username, followed)
            self.assertNotIn(_("My collection"), text)
            self.assertNotIn("FLAC", text)

        config.write_configuration()

        with open(config.config_file_path, encoding="utf-8") as file_handle:
            self.assertNotIn("profile_collection", file_handle.read())

    def test_the_collection_of_an_older_version_is_read(self):

        rest, blocks = split_profile_text(
            "Hi\n\nMy collection:\n· 9 files, 2 albums, 8.5 MB\n· 100% FLAC\n"
            "· Genres: Techno (50%), Ragga Jungle (38%), eurodance (12%)\n· Artists: Congo Natty, INNA")
        self.assertEqual(rest, "Hi")
        before, genres, after = split_collection_lines(blocks["collection"])
        self.assertEqual(before[1], "100% FLAC")
        self.assertEqual(genres, [("Techno", 50), ("Ragga Jungle", 38), ("eurodance", 12)])
        self.assertEqual(after, ["Artists: Congo Natty, INNA"])

        # Written by hand, it's only text
        self.assertEqual(split_collection_lines(["I like: Dub (a lot)", "x"]), (["I like: Dub (a lot)", "x"], [], []))

    def test_rules_only_for_people_you_follow(self):

        config.sections["souldigger"]["profile_rules_visible"] = "following"
        self.assertNotIn(_("My rules"), build_profile_text("stranger"))

        core.souldigger.db.follow("vinil_bcn")
        self.assertIn(_("My rules"), build_profile_text("vinil_bcn"))

    def test_hidden_sections_still_show_to_yourself(self):

        config.sections["souldigger"]["profile_sections_visible"] = "nobody"
        self.assertNotIn("Looking for", build_profile_text("vinil_bcn"))
        self.assertIn("Looking for", build_profile_text())

    def test_nothing_written_sends_an_empty_text(self):

        config.sections["userinfo"]["descr"] = ""
        config.sections["souldigger"]["profile_rules"] = []
        config.sections["souldigger"]["profile_sections"] = []
        config.sections["souldigger"]["profile_default_line"] = False
        self.assertEqual(build_profile_text("stranger"), "")

    def test_rules_read_back_from_someone_elses_text(self):

        text, rules = split_rules(build_profile_text("stranger"))
        self.assertEqual(rules, ["Ask before a whole discography."])
        self.assertEqual(text, "Vinyl rips from Barcelona.\n\nLooking for: Japanese jazz")

        # Any other text stays as it is
        self.assertEqual(split_rules("Hi!\n\nNo rules here:\nreally"), ("Hi!\n\nNo rules here:\nreally", []))

    def test_city_wishes_and_recommended_go_in_the_text(self):
        """Each block with who sees it, and read back by another Digsikah."""

        from pynicotine.sdprofiletext import split_profile_text

        options = config.sections["souldigger"]
        shared_path = os.path.join(self.temp_path, "Música")
        album_path = os.path.join(shared_path, "Cluster", "Zuckerzeit")
        os.makedirs(album_path)
        config.sections["transfers"]["shared"] = [("Música", shared_path)]
        options["profile_city"] = "Barcelona"
        options["profile_recommended"] = [album_path, os.path.join(self.temp_path, "Not shared")]
        core.souldigger.db.add_wish("Broadcast BBC sessions")

        # Looking for is only for you by default
        text = build_profile_text("stranger")
        self.assertNotIn("Broadcast", text)

        options["profile_wishes_visible"] = "everyone"
        rest, blocks = split_profile_text(build_profile_text("stranger"))
        self.assertEqual(blocks["city"], ["Barcelona"])
        self.assertEqual(blocks["recommended"], ["Cluster - Zuckerzeit"])
        self.assertEqual(blocks["wishes"], ["Broadcast BBC sessions"])
        self.assertEqual(blocks["rules"], ["Ask before a whole discography."])
        # More about me, the last "Title: text" lines, comes back as two columns
        self.assertEqual(rest, "Vinyl rips from Barcelona.")
        self.assertEqual(blocks["sections"], [("Looking for", "Japanese jazz")])

        options["profile_city_visible"] = "nobody"
        self.assertNotIn("city", split_profile_text(build_profile_text("stranger"))[1])

    def test_more_about_me_is_only_the_last_block(self):
        """A profile of one paragraph, or a link alone, is never taken for More about me."""

        from pynicotine.sdprofiletext import split_profile_text

        self.assertEqual(split_profile_text("Hi: I'm Pau"), ("Hi: I'm Pau", {}))
        self.assertEqual(split_profile_text("Hi!\n\nhttps://example.com"), ("Hi!\n\nhttps://example.com", {}))
        self.assertEqual(split_profile_text("Hi!\n\nLabels: Warp\nnot a pair"), ("Hi!\n\nLabels: Warp\nnot a pair", {}))
        self.assertEqual(split_profile_text("Hi!\n\nLabels: Warp, Stax\nGear: Technics"),
                         ("Hi!", {"sections": [("Labels", "Warp, Stax"), ("Gear", "Technics")]}))

    def test_wishes_found_in_someone_elses_list(self):
        """All the words of the wish in the folder or its files, "-word" left out."""

        from pynicotine.sdprofiletext import find_wish_matches

        folders = {
            "Music\\Broadcast\\BBC Sessions": ["01 - Lights Out.flac"],
            "Music\\Broadcast\\Tender Buttons": ["01 - I Found the F.mp3"],
            "Music\\Can\\Lost Tapes": ["CD1 - Millionenspiel.flac"]
        }
        matches = find_wish_matches(["broadcast bbc", "can lost tapes -mp3", "stereolab", "broadcast -flac"], folders)
        self.assertEqual(matches, [
            ("broadcast bbc", ["Music\\Broadcast\\BBC Sessions"]),
            ("can lost tapes -mp3", ["Music\\Can\\Lost Tapes"]),
            ("broadcast -flac", ["Music\\Broadcast\\Tender Buttons"])
        ])

    def test_a_wish_is_found_by_whole_words(self):

        from pynicotine.sdprofiletext import find_wish_matches

        folders = {"Music\\Netsky\\[2012] 2 Deluxe": ["01 - Come Alive.mp3"],
                   "Music\\Luxe\\Singles": ["Luxe_-_One.flac"]}

        self.assertEqual(find_wish_matches(["luxe"], folders), [("luxe", ["Music\\Luxe\\Singles"])])
        self.assertEqual(find_wish_matches(["net*"], folders), [("net*", ["Music\\Netsky\\[2012] 2 Deluxe"])])
        self.assertEqual(find_wish_matches(["*luxe -mp"], folders), [("*luxe -mp", sorted(folders, key=str.lower))])
        self.assertEqual(find_wish_matches(["*", "net"], folders), [])

    def test_last_seen_of_people_you_follow(self):
        """Kept when they leave, or when we do; nothing for people you don't follow."""

        from types import SimpleNamespace
        from pynicotine.slskmessages import UserStatus

        souldigger = core.souldigger
        souldigger.db.follow("vinil_bcn")

        souldigger._user_status(SimpleNamespace(username="vinil_bcn", status=UserStatus.ONLINE))
        souldigger._user_status(SimpleNamespace(username="stranger", status=UserStatus.ONLINE))
        self.assertIsNone(souldigger.get_last_seen("vinil_bcn"))  # connected now
        self.assertIsNone(souldigger.get_last_seen("stranger"))

        souldigger._user_status(SimpleNamespace(username="vinil_bcn", status=UserStatus.OFFLINE))
        souldigger._user_status(SimpleNamespace(username="stranger", status=UserStatus.OFFLINE))
        self.assertIsNotNone(souldigger.get_last_seen("vinil_bcn"))
        self.assertIsNone(souldigger.get_last_seen("stranger"))

    def test_empty_profile_says_souldigger(self):
        """Only when nothing at all would be sent, and it can be turned off."""

        config.sections["userinfo"]["descr"] = ""
        config.sections["souldigger"]["profile_rules"] = []
        config.sections["souldigger"]["profile_sections"] = []
        config.sections["souldigger"]["profile_default_line"] = True
        self.assertEqual(build_profile_text("stranger"), _("I use Digsikah, a client for the Soulseek network."))

        config.sections["souldigger"]["profile_city"] = "Barcelona"
        self.assertNotIn("Digsikah", build_profile_text("stranger"))

    def test_add_recommended_from_the_folder_chooser(self):
        """The folder chooser gives a list of paths; a single path made the program close."""

        from pynicotine.sdprofiletext import MAX_RECOMMENDED
        from pynicotine.sdprofiletext import add_recommended
        from pynicotine.sdprofiletext import get_recommended

        shared_path = os.path.join(self.temp_path, "Música")
        names = ["Ñandú & «L'Àlbum» 🎵 [FLAC]", "日本語", "x" * 200, "Björk — Homogenic", "CD1", "Album 6"]
        album_paths = [os.path.join(shared_path, "Artista", name) for name in names]

        for album_path in album_paths:
            os.makedirs(album_path)

        config.sections["transfers"]["shared"] = [("Música", shared_path)]
        folders = config.sections["souldigger"]["profile_recommended"]

        self.assertEqual(add_recommended([album_paths[0]]), "added")
        self.assertEqual(add_recommended([album_paths[0]]), "already")
        self.assertEqual(add_recommended(album_paths[1]), "added")  # a single path still works
        self.assertEqual(add_recommended([]), "nothing")
        self.assertEqual(add_recommended(None), "nothing")
        self.assertEqual(add_recommended([self.temp_path]), "not_shared")
        self.assertEqual(add_recommended([os.path.join(self.temp_path, "Música (no)")]), "not_shared")

        for album_path in album_paths[2:]:
            add_recommended([album_path])

        self.assertEqual(len(folders), MAX_RECOMMENDED)
        self.assertNotIn(album_paths[-1], folders)
        titles = [f"Artista - {name}" for name in names[:2]]
        self.assertEqual([title for _path, title in get_recommended()][:2], titles)
        self.assertIn("Artista - CD1", [title for _path, title in get_recommended()])

        # What others read, with the strange names, is read back the same
        from pynicotine.sdprofiletext import split_profile_text

        _rest, blocks = split_profile_text(build_profile_text("stranger"))
        self.assertEqual(blocks["recommended"][:2], titles)

    def test_recommended_album_says_its_artist(self):
        """Only if the name of the folder doesn't, and never a genre or the shared folder as the artist."""

        from pynicotine.sdprofiletext import get_folder_title

        config.sections["transfers"]["shared"] = [("Música", os.path.join(self.temp_path, "Música"))]

        for folders, title in (
            (("Electronica", "Burial", "Untrue (2007)"), "Burial - Untrue (2007)"),
            (("Burial", "Burial (2006)"), "Burial (2006)"),
            (("Dub", "King Tubby - Dub from the Roots"), "King Tubby - Dub from the Roots"),
            (("Dub", "Best things"), "Best things"),
            (("Untrue",), "Untrue"),
            (("Pink Floyd", "The Wall (1979)", "CD2"), "Pink Floyd - The Wall (1979) - CD2"),
        ):
            with self.subTest(folders=folders):
                self.assertEqual(get_folder_title(os.path.join(self.temp_path, "Música", *folders)), title)

    def test_strange_profile_texts_round_trip(self):
        """What you write is what others read, with quotes, backslashes, emoji and long texts."""

        from pynicotine.sdprofiletext import split_profile_text

        about = "«cometes» \"dobles\" 'simples' \\ barra \\n literal\ttab 🎵 مرحبا " + "Paraula " * 2000
        config.sections["userinfo"]["descr"] = repr(about.strip())
        config.sections["souldigger"]["profile_rules"] = ["Regla amb \\ i 'cometes'", "🎵"]
        config.sections["souldigger"]["profile_sections"] = []
        rest, blocks = split_profile_text(build_profile_text("stranger"))

        self.assertEqual(rest, about.strip())
        self.assertEqual(blocks["rules"], ["Regla amb \\ i 'cometes'", "🎵"])

    def test_more_about_me_joins_about_me(self):
        """Only what everyone could already read, once and without losing a line."""

        options, userinfo = config.sections["souldigger"], config.sections["userinfo"]
        sections = [["Labels", "Warp"], ["", "House lover"]]

        for visibility in ("following", "nobody"):
            with self.subTest(visibility=visibility):
                userinfo["descr"] = repr("Hi")
                options["profile_sections"] = [list(section) for section in sections]
                options["profile_sections_visible"] = visibility
                self.assertFalse(merge_sections())
                self.assertEqual(unescape(userinfo["descr"]), "Hi")
                self.assertEqual(options["profile_sections"], sections)
                self.assertNotIn("Warp", build_profile_text("stranger"))

        options["profile_sections_visible"] = "everyone"
        self.assertTrue(merge_sections())
        self.assertFalse(merge_sections())
        self.assertEqual(unescape(userinfo["descr"]), "Hi\nLabels: Warp\nHouse lover")
        self.assertEqual(options["profile_sections"], [])
