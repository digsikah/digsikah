# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the large map says of a country is shared by more than one user, and your artists are where they are from."""

from unittest import TestCase

from pynicotine.sdartistplaces import ArtistPlace
from pynicotine.sdcollectionitems import count_artist_songs
from pynicotine.sdcollectionitems import create_artist_items
from pynicotine.sdcollectionitems import create_items
from pynicotine.sdmapfacts import get_country_facts
from pynicotine.sdmapfacts import group_artists
from pynicotine.sdstats import FileTags
from pynicotine.sdstats import Transfer


def take(username, country, artist="Snap!", genre="House", num_songs=1, day=100):
    return [Transfer(
        username=username, country=country, day=day, weekday=0, hours=5, is_song=True, artist=artist, genre=genre,
        album=None, format=("FLAC", None), size=1, song=f"/{artist}/{number}.flac", moment=day * 86400 + number,
        decade=1990) for number in range(num_songs)]


class CountryFactsTest(TestCase):

    def test_a_taste_is_shared(self):
        """One who takes a lot isn't a whole country."""

        transfers = (take("anna", "ES", num_songs=20, artist="Daft Punk", genre="Techno") + take("anna", "ES")
                     + take("pol", "ES", day=90) + take("eva", "FR"))
        facts = get_country_facts(transfers, transfers, "ES", True)

        self.assertEqual((facts.num_users, facts.num_files), (2, 22))
        self.assertEqual(facts.artists, [("Snap!", 2)])
        self.assertEqual(facts.genres, [("House", 2)])
        self.assertEqual(facts.decades, [(1990, 2)])
        self.assertEqual((facts.taken_artists, facts.taken_genre), ([], None))
        self.assertEqual((facts.first_day, facts.last_day), (90, 100))

    def test_nothing_in_common(self):
        """With only one user, what they took, and not what is liked there."""

        transfers = take("eva", "FR") + take("eva", "FR", artist="Air", genre="Downtempo", num_songs=3)
        facts = get_country_facts(transfers, transfers, "FR", True)

        self.assertEqual((facts.artists, facts.genres, facts.decades), ([], [], []))
        self.assertEqual((facts.taken_artists, facts.taken_genre), (["Air", "Snap!"], "Downtempo"))

    def test_downloads_are_counted_by_songs(self):

        transfers = take("eva", "FR") + take("eva", "FR", artist="Air", num_songs=3)
        facts = get_country_facts(transfers, transfers, "FR", False)

        self.assertEqual(facts.artists, [("Air", 3), ("Snap!", 1)])

    def test_the_first_time_is_of_the_whole_history(self):

        transfers = take("eva", "FR")
        self.assertEqual(get_country_facts(transfers, transfers + take("pol", "FR", day=3), "FR", True).first_day, 3)
        self.assertIsNone(get_country_facts(transfers, transfers, "ES", True))

    def test_not_only_music(self):

        transfers = [transfer._replace(is_song=False, artist=None, genre=None, song=None, decade=None)
                     for transfer in take("eva", "FR", num_songs=2)]
        facts = get_country_facts(transfers, transfers, "FR", True)

        self.assertEqual((facts.num_files, facts.taken_artists, facts.taken_genre), (2, [], None))


class GroupArtistsTest(TestCase):

    def test_artists_by_country(self):

        artists = {"/m/1/1.flac": "Skalariak", "/m/1/2.flac": "Skalariak", "/m/a.flac": "Émile", "/m/b.flac": "Air",
                   "/m/c.flac": "Émile", "/m/d.flac": "Nobody knows"}
        tags = {path: FileTags("Ska", artist, "Live" if path.startswith("/m/1/") else None, None, 2000)
                for path, artist in artists.items()}
        albums, songs = create_items([("/m/1", ["/m/1/1.flac", "/m/1/2.flac"])],
                                     [path for path in artists if path.count("/") == 2], tags, {})
        items = create_artist_items(albums, songs, artists, {})
        num_songs = count_artist_songs(albums, songs, artists)
        places = {"skalariak": ArtistPlace("ES", "Iruñea"), "emile": ArtistPlace("FR"), "air": ArtistPlace("FR")}
        countries = group_artists(items, num_songs, places)

        self.assertEqual({country: [(artist.name, artist.num_songs) for artist in found]
                          for country, found in countries.items()},
                         {"ES": [("Skalariak", 2)], "FR": [("Émile", 2), ("Air", 1)]})
        self.assertEqual(countries["ES"][0].place.city, "Iruñea")
