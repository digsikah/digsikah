# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Who shares your artists: what counts as sharing one, and what's added up from one round of Discover to the next."""

import os
import shutil
import tempfile
import time

from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.sdsimilar import ARTIST_FOLDER
from pynicotine.sdsimilar import get_match_strength
from pynicotine.sdsimilar import KEEP_DAYS
from pynicotine.sdsimilar import ONE_SONG
from pynicotine.sdsimilar import SimilarPeople
from pynicotine.sdsimilar import split_joint_artists


class MatchStrengthTest(TestCase):

    def check(self, like, strength, *file_paths):
        for file_path in file_paths:
            self.assertEqual(get_match_strength(like, [file_path]), strength, file_path)

    def test_a_folder_of_the_artist(self):

        self.check("aqua", ARTIST_FOLDER, "Music\\Aqua\\[1997] Aquarium\\01 Happy Boys.mp3",
                   "Music\\Aqua - Aquarium (1997)\\01.mp3", "Music\\[1997] Aqua - Aquarium\\01.mp3",
                   "Music\\Aqua Discography\\01.mp3", "@@abc\\Aqua-Aquarium-CD-FLAC-1997\\01.flac")
        self.check("parov stelar", ARTIST_FOLDER, "m\\Parov_Stelar-The_Princess-2CD-2012\\01.mp3")
        self.check("bru-c", ARTIST_FOLDER, "Music\\Bru-C\\01.mp3")
        self.check("chase & status", ARTIST_FOLDER, "Music\\Chase and Status\\No More Idols\\01.mp3")
        self.check("camo & krooked", ARTIST_FOLDER, "Music\\Camo & Krooked - Zeitgeist\\01.mp3")

    def test_a_song_in_a_compilation(self):

        self.check("radium", ONE_SONG, "Music\\VA - Hardcore\\CD1\\04 - Angerfist Vs. Radium - Assault.flac")
        self.check("tantrum desire", ONE_SONG,
                   "The Wanted - Chasing The Sun (EP) (2012)\\02. Chasing The Sun (Tantrum Desire Remix).flac")
        self.check("east side beat", ONE_SONG, "90s\\CD3\\07. East Side Beat - Ride Like The Wind.flac")
        self.check("waldeck", ONE_SONG, "x\\cd 1\\10. The Avener & Waldeck Ft. Patrizia Ferrara.mp3")

    def test_the_word_in_something_else(self):

        self.check("taos", 0, "OST - NBA 2K20\\32. Aaron Taos - Control.flac")
        self.check("cher", 0, "Music\\Cher Lloyd\\01 Swagger Jagger.mp3")
        self.check("dover", 0, "Bellini\\07. Il pirata, Act 1 Sorgete, e in me dover quella.flac")

    def test_a_record_with_that_name_is_not_a_folder_of_the_artist(self):
        self.assertLess(get_match_strength("september", ["Music\\Someone\\September (2010)\\01.mp3"]), ARTIST_FOLDER)

    def test_the_best_of_all_their_files(self):
        self.assertEqual(get_match_strength("aqua", ["VA\\01 Aqua - Barbie Girl.mp3", "Aqua\\01.mp3"]), ARTIST_FOLDER)

    def test_a_genre_added_by_hand_counts_anywhere(self):
        self.check("trip-hop", ONE_SONG, "Music\\Best trip hop ever\\01.mp3")

    def test_names_that_are_not_latin(self):
        self.check("кино", ARTIST_FOLDER, "Music\\Кино\\01.mp3")


class SimilarPeopleTest(TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.addCleanup(setattr, config, "data_folder_path", config.data_folder_path)
        config.data_folder_path = self.folder

    def test_several_artists_beat_one(self):

        people = SimilarPeople()

        for number in range(600):
            people.add(f"fan{number}", "famous", ARTIST_FOLDER)

        for like in ("famous", "rare", "other"):
            people.add("twin", like, ARTIST_FOLDER)

        people.add("collector", "rare", ARTIST_FOLDER)
        people.add("one song", "rare", ONE_SONG)
        points = people.get_points()

        self.assertGreater(points["twin"], points["collector"])
        self.assertGreater(points["collector"], points["fan1"] * 1.5)
        self.assertGreater(points["collector"], points["one song"])
        self.assertEqual(people.get_rarest_first()["twin"][-1], "famous")

    def test_added_up_between_rounds_and_sessions(self):

        people = SimilarPeople()
        people.add("laia", "aqua", ONE_SONG)
        people.artist_people["aqua"] = 412
        people.save()

        people = SimilarPeople()
        people.load()
        people.add("laia", "netsky", ARTIST_FOLDER)
        people.add("laia", "aqua", ARTIST_FOLDER)
        people.add("laia", "aqua", ONE_SONG)

        self.assertEqual(people.matches, {"laia": {"aqua": ARTIST_FOLDER, "netsky": ARTIST_FOLDER}})
        self.assertEqual(people.artist_people, {"aqua": 412})

    def test_forgotten_after_a_month(self):

        people = SimilarPeople()
        people.add("laia", "aqua", ONE_SONG)
        people.save()
        now = time.time()

        with patch("pynicotine.sdsimilar.time.time", return_value=now + (KEEP_DAYS + 2) * 86400):
            people = SimilarPeople()
            people.load()
            self.assertEqual(people.matches, {})

    def test_an_artist_you_removed(self):

        people = SimilarPeople()
        people.add("laia", "aqua", ONE_SONG)
        people.add("pau", "aqua", ONE_SONG)
        people.add("pau", "netsky", ONE_SONG)
        people.remove_like("aqua")
        self.assertEqual(people.matches, {"pau": {"netsky": ONE_SONG}})
        people.save()

    def test_a_broken_file_starts_again(self):

        with open(os.path.join(self.folder, "discover-people.json"), "w", encoding="utf-8") as file_handle:
            file_handle.write('{"artists": []}')

        people = SimilarPeople()
        people.load()
        self.assertEqual(people.matches, {})


class JointArtistsTest(TestCase):

    def test_split(self):
        self.assertEqual(
            split_joint_artists(["Gabry Ponte feat. Miani", "DJ Antoine vs Timati", "Netsky, Dub FX", "Netsky",
                                 "Chase & Status", "Tyler, The Creator"]),
            ["Gabry Ponte", "DJ Antoine", "Timati", "Netsky", "Chase & Status", "Tyler, The Creator"])
