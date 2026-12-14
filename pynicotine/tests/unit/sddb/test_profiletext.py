# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The text others read in your profile, with each block for whoever may see it (D-341)."""

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sdprofiletext import build_profile_text
from pynicotine.sdprofiletext import split_rules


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
        """D-507, D-100 and D-490: each block with who sees it, and read back by another Souldigger."""

        from pynicotine.sdprofiletext import split_profile_text

        options = config.sections["souldigger"]
        shared_path = os.path.join(self.temp_path, "Música")
        album_path = os.path.join(shared_path, "Cluster", "Zuckerzeit")
        os.makedirs(album_path)
        config.sections["transfers"]["shared"] = [("Música", shared_path)]
        options["profile_city"] = "Barcelona"
        options["profile_recommended"] = [album_path, os.path.join(self.temp_path, "Not shared")]
        core.souldigger.db.add_wish("Broadcast BBC sessions")

        # «Looking for» is only for you by default (W-Perfils)
        text = build_profile_text("stranger")
        self.assertNotIn("Broadcast", text)

        options["profile_wishes_visible"] = "everyone"
        rest, blocks = split_profile_text(build_profile_text("stranger"))
        self.assertEqual(blocks["city"], ["Barcelona"])
        self.assertEqual(blocks["recommended"], ["Zuckerzeit"])
        self.assertEqual(blocks["wishes"], ["Broadcast BBC sessions"])
        self.assertEqual(blocks["rules"], ["Ask before a whole discography."])
        self.assertEqual(rest, "Vinyl rips from Barcelona.\n\nLooking for: Japanese jazz")

        options["profile_city_visible"] = "nobody"
        self.assertNotIn("city", split_profile_text(build_profile_text("stranger"))[1])

    def test_wishes_found_in_someone_elses_list(self):
        """D-487: all the words of the wish in the folder or its files, «-word» left out."""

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

    def test_last_seen_of_people_you_follow(self):
        """D-491: kept when they leave, or when we do; nothing for people you don't follow."""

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
        """D-508: only when nothing at all would be sent, and it can be turned off."""

        config.sections["userinfo"]["descr"] = ""
        config.sections["souldigger"]["profile_rules"] = []
        config.sections["souldigger"]["profile_sections"] = []
        config.sections["souldigger"]["profile_default_line"] = True
        self.assertEqual(build_profile_text("stranger"), _("I use Souldigger, a client for the Soulseek network."))

        config.sections["souldigger"]["profile_city"] = "Barcelona"
        self.assertNotIn("Souldigger", build_profile_text("stranger"))
