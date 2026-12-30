# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your tastes from what you share: the artist from the names of the folders, and the Likes that follow your shares
by themselves."""

import random
from unittest import TestCase

from pynicotine.sdtastes import artist_from_folder_name
from pynicotine.sdtastes import guess_folder_artists
from pynicotine.sdtastes import guess_library_artists
from pynicotine.sdtastes import is_album_name
from pynicotine.sdtastes import is_artist_name
from pynicotine.sdtastes import is_compilations_name
from pynicotine.sdtastes import mix_by_artist
from pynicotine.sdtastes import pick_searched_artists
from pynicotine.sdtastes import plan_auto_likes
from pynicotine.sdtastes import remember_searched

ROOTS = ("C:\\Music\\BASS", "C:\\Music\\DANCE", "C:\\Music\\ELECTROSWING", "/home/me/Music")


class FolderArtistTest(TestCase):

    def guess(self, *folders):
        return guess_folder_artists(folders, ROOTS)

    def test_artist_then_year_album(self):
        """The structure of a real library: Genre\\Artist\\[year] Album."""

        found = self.guess("C:\\Music\\BASS\\1. DRUM'N'BASS\\Chase & Status\\[2011] No More Idols",
                           "C:\\Music\\ELECTROSWING\\Caravan Palace\\[2012] Panic",
                           "C:\\Music\\DANCE\\1. EURODANCE\\Aqua\\[1997] Aquarium")
        self.assertEqual(list(found.values()), ["Chase & Status", "Caravan Palace", "Aqua"])

    def test_artist_then_album_without_year(self):

        found = self.guess("/home/me/Music/Radiohead/OK Computer", "/home/me/Music/Radiohead/Kid A")
        self.assertEqual(set(found.values()), {"Radiohead"})

    def test_artist_dash_album(self):

        found = self.guess("/home/me/Music/Miles Davis - Kind of Blue", "/home/me/Music/2016 - Various")
        self.assertEqual(found["/home/me/Music/Miles Davis - Kind of Blue"], "Miles Davis")
        self.assertIsNone(found["/home/me/Music/2016 - Various"])

    def test_disc_folders(self):

        found = self.guess("/home/me/Music/Pink Floyd/[1979] The Wall/CD1",
                           "/home/me/Music/Pink Floyd/[1979] The Wall/CD2")
        self.assertEqual(set(found.values()), {"Pink Floyd"})

    def test_artist_with_loose_songs(self):
        """"Kormac" with songs in it and an album folder inside: the folder is the artist."""

        found = self.guess("C:\\Music\\ELECTROSWING\\Kormac", "C:\\Music\\ELECTROSWING\\Kormac\\[2016] Doorways")
        self.assertEqual(set(found.values()), {"Kormac"})

    def test_artist_with_loose_songs_beside_other_artists(self):
        """"1. DRUM'N'BASS\\Bru-C" with two songs, beside "1. DRUM'N'BASS\\Netsky\\[2012] 2"."""

        found = self.guess("C:\\Music\\BASS\\1. DRUM'N'BASS\\Bru-C",
                           "C:\\Music\\BASS\\1. DRUM'N'BASS\\Netsky\\[2012] 2",
                           "C:\\Music\\BASS\\4. RAGGAJUNGLE\\V.A\\[2016] VA - Welcome To The Jungle")
        self.assertEqual(list(found.values()), ["Bru-C", "Netsky", None])

    def test_never_a_shared_folder_genre_or_compilation(self):

        found = self.guess("C:\\Music\\ELECTROSWING\\[2010] Electro Swing Fever",  # above it: the shared folder
                           "C:\\Music\\BASS\\1. DRUM'N'BASS\\Bru-C",                  # alone in a numbered genre
                           "/home/me/Music/Jazz/Some Album",                          # above it: a genre
                           "/home/me/Music/Various Artists/[2001] Hits",
                           "/home/me/Music/Unsorted")                                 # a kind of folder
        self.assertEqual(set(found.values()), {None})

        # Songs without an album and nothing else around: nothing says it's an artist
        self.assertEqual(self.guess("/home/me/Music/Bonobo"), {"/home/me/Music/Bonobo": None})

    def test_someone_elses_list(self):
        """A folder with everything they have isn't an artist, whether it's the one they share or one inside it."""

        found = guess_library_artists([
            "@@abc\\MP3 Muziek\\Adele",
            "@@abc\\Music\\MP3 Muziek\\Abba",
            "@@abc\\Music\\Radiohead\\[1997] OK Computer",
            "@@abc\\Music\\Miles Davis - Kind of Blue",
            "Music\\Portishead\\Dummy"])
        self.assertEqual(list(found.values()), [None, None, "Radiohead", "Miles Davis", "Portishead"])

        # A folder with more records than an artist would have
        found = guess_library_artists([f"@@abc\\Music\\Spaanse Gitaristen\\Record {number}" for number in range(30)])
        self.assertEqual(set(found.values()), {None})

    def test_labels_and_genres_are_not_artists(self):

        for name in ("-- SALSA --", "-- CLASSICAL-ROMANTIC --", "== NEW ==", "Acid Techno", "Unsorted_Tracks", "TV",
                     "complete", "Soulseek Downloads", "Torrents"):
            with self.subTest(name=name):
                self.assertFalse(is_artist_name(name))

        for name in ("_Yon Dj_", "Archive", "!!!", "september", "-M-", "TV on the Radio"):
            with self.subTest(name=name):
                self.assertTrue(is_artist_name(name))

    def test_names_of_release_groups(self):
        """Someone with 36,000 of these had two artists in common with you, and none of them was right."""

        for name, artist in (
            ("009_Sound_System-Remixes_Vol_1-WEB_FLAC-2010-SCMT_INT", "009 Sound System"),
            ("0Gravity-Rock_This_Place_(Incl_Extended_Mix)-(RGEN194)-WEB-FLAC-2020-SCMT", "0Gravity"),
            ("Groove_Armada-Black_Light-2010-GRP", "Groove Armada"),
            ("Moby-Play-2CD-FLAC-1999-GRP", "Moby"),
            ("VA-Club_Hits-CD-FLAC-2004-GRP", None),
            ("ghostemane-anti-icon-web-2020", None),
            ("ghostemane-anti-icon-web-2020-grp", None)
        ):
            self.assertEqual(artist_from_folder_name(name), artist, name)
            self.assertFalse(is_artist_name(name), name)
            self.assertTrue(is_album_name(name), name)

        for name in ("Jay-Z", "Blink-182", "AC-DC", "Sum-41-2001", "A-ha", "deadmau5", "Kid_Loco", "Alt-J"):
            self.assertTrue(is_artist_name(name), name)
            self.assertFalse(is_album_name(name), name)

        folder = "@@abc\\KTi Archives\\Groove_Armada-Black_Light-WEB-2010-GRP"
        self.assertEqual(guess_library_artists([folder, folder + "\\CD1"]),
                         {folder: "Groove Armada", folder + "\\CD1": "Groove Armada"})
        folder = "music\\Rap\\ghostemane-anti-icon-web-2020\\CD1"
        self.assertEqual(guess_library_artists([folder]), {folder: None})

    def test_genre_folder_holding_artists_is_not_an_artist(self):
        """Synthwave\\Kavinsky (loose songs) beside Synthwave\\Perturbator\\[2016] The Uncanny Valley: both are
        artists, "Synthwave" isn't."""

        found = self.guess("/home/me/Music/Synthwave/Kavinsky",
                           "/home/me/Music/Synthwave/Perturbator/[2016] The Uncanny Valley")
        self.assertEqual(list(found.values()), ["Kavinsky", "Perturbator"])


class AutoLikesTest(TestCase):

    def test_first_time_all_come(self):

        to_add, to_remove, auto, removed = plan_auto_likes(["Parov Stelar", "Caravan Palace"], [], [], [])
        self.assertEqual(to_add, ["Parov Stelar", "Caravan Palace"])
        self.assertEqual(to_remove, [])
        self.assertEqual(auto, ["parov stelar", "caravan palace"])
        self.assertEqual(removed, [])

    def test_hand_likes_stay_and_are_not_auto(self):

        to_add, to_remove, auto, _removed = plan_auto_likes(["Netsky"], ["netsky", "jazz"], [], [])
        self.assertEqual((to_add, to_remove, auto), ([], [], []))

    def test_removed_ones_dont_come_back(self):

        to_add, _to_remove, auto, removed = plan_auto_likes(["Netsky", "Dimaa"], ["dimaa"], [], ["netsky"])
        self.assertEqual(to_add, [])
        self.assertEqual(auto, [])
        self.assertEqual(removed, ["netsky"])

    def test_removed_elsewhere_is_remembered(self):
        """Removed in the profile or the old "Interests": it stops being auto and doesn't come back."""

        to_add, _to_remove, auto, removed = plan_auto_likes(["Netsky"], [], ["netsky"], [])
        self.assertEqual((to_add, auto, removed), ([], [], ["netsky"]))

    def test_follow_the_shares(self):
        """An artist that came by itself and is no longer among the ones you share most goes away; one added by
        hand doesn't."""

        to_add, to_remove, auto, _removed = plan_auto_likes(
            ["Caravan Palace"], ["netsky", "jazz", "caravan palace"], ["netsky", "caravan palace"], [])
        self.assertEqual(to_add, [])
        self.assertEqual(to_remove, ["netsky"])
        self.assertEqual(auto, ["caravan palace"])


class SearchedArtistsTest(TestCase):
    """Discover searches different artists each time, rarer ones first, from your whole collection."""

    OWN = ["Artist %s" % number for number in range(40)]

    def test_ten_different_each_time(self):

        rng = random.Random(1)
        first = pick_searched_artists(self.OWN, [], {}, [], rng)
        recent = remember_searched([], first)
        second = pick_searched_artists(self.OWN, [], {}, recent, rng)

        self.assertEqual(len(first), 10)
        self.assertEqual(len(set(first)), 10)
        self.assertFalse(set(first) & set(second))

    def test_rare_artists_come_first(self):
        """Over many rounds, an artist few people share is picked far more than one everybody shares."""

        hits = {"artist %s" % number: 30 for number in range(20)}
        hits["artist 0"] = 1
        hits["artist 1"] = 500
        rng = random.Random(2)
        counts = {"Artist 0": 0, "Artist 1": 0}

        for _round in range(300):
            for name in pick_searched_artists(self.OWN[:20], [], hits, [], rng, count=3):
                if name in counts:
                    counts[name] += 1

        self.assertGreater(counts["Artist 0"], counts["Artist 1"] * 2)

    def test_hand_likes_and_small_collections(self):
        """Likes added by hand are searched too; with few artists the recent ones come back."""

        picked = pick_searched_artists(["Netsky"], ["Dub", "netsky"], {}, ["dub", "netsky"], random.Random(3))
        self.assertEqual(sorted(picked), ["Dub", "netsky"])

    def test_the_whole_collection_takes_its_turn(self):
        """With 150 artists, an artist doesn't come back within the next five rounds."""

        rng = random.Random(4)
        recent = []
        seen = set()

        for _round in range(6):
            picked = pick_searched_artists([f"Artist {number}" for number in range(150)], [], {}, recent, rng)
            recent = remember_searched(recent, picked)
            self.assertFalse(seen & set(picked))
            seen.update(picked)

    def test_removed_artists_are_not_searched(self):

        picked = pick_searched_artists(["Netsky", "Dub FX"], ["netsky"], {}, [], random.Random(5), removed=["netsky"])
        self.assertEqual(picked, ["Dub FX"])


class CompilationsNameTest(TestCase):

    def test_folders_of_compilations(self):

        for name in ("V.A", "V.A.", "VA", "va", "V/A", "[VA]", "9. V.A.", "[2020] VA", "Various", "Various Artists",
                     "Various_Artists", "Varios Artistas", "Diversos artistes", "Artistes divers", "Artisti vari",
                     "Verschiedene Künstler", "Hainbat artista", "Compilations", "Recopilatoris", "Recopilatorios"):
            self.assertTrue(is_compilations_name(name), name)

        # An album, an artist, a genre, and what can be anything
        for name in ("VA - Disco 2001", "V.A. Summer", "Various Positions", "Vaya Con Dios", "Van Halen", "Eva",
                     "HOUSE", "Varios", "Diversos", "2020", ""):
            self.assertFalse(is_compilations_name(name), name)


class MixByArtistTest(TestCase):

    ranked = [("both", 20)] + [(f"boris{number}", 10) for number in range(5)] + [
        ("aqua0", 10), ("aqua1", 10), ("asked", 1)]
    artists = {**{f"boris{number}": "boris" for number in range(5)}, "both": "boris", "aqua0": "aqua", "aqua1": "aqua"}

    def test_artists_take_turns_and_the_best_stay_first(self):

        self.assertEqual([username for username, _score in mix_by_artist(self.ranked, self.artists)],
                         ["both", "boris0", "aqua0", "boris1", "aqua1", "boris2", "boris3", "boris4", "asked"])

    def test_a_few_of_each_artist_while_searching(self):

        self.assertEqual([username for username, _score in mix_by_artist(self.ranked, self.artists, 2, {"boris4"})],
                         ["both", "boris0", "aqua0", "aqua1", "boris4", "asked"])
