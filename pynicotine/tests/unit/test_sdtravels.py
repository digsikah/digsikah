# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What is told about countries is true and isn't by chance; with little known, nothing is told."""

from unittest import TestCase

from pynicotine.sdstats import Transfer
from pynicotine.sdtravels import count_users
from pynicotine.sdtravels import get_clear_genre
from pynicotine.sdtravels import get_distance
from pynicotine.sdtravels import get_farthest_country
from pynicotine.sdtravels import get_homecomings
from pynicotine.sdtravels import get_places
from pynicotine.sdtravels import get_total_distance
from pynicotine.sdtravels import get_trend
from pynicotine.sdtravels import get_unusual_finds
from pynicotine.sdtravels import get_widest_genre


def take(username, country, genre="House", num_songs=1, artist="Daft Punk", album="Discovery", day=100):
    return [Transfer(
        username=username, country=country, day=day, weekday=0, hours=5, is_song=True, artist=artist, genre=genre,
        album=(album.casefold(), artist) if album else None, format=("FLAC", None), size=1,
        song=f"/{artist}/{album}/{number}.flac", moment=day * 86400 + number) for number in range(num_songs)]


def take_many(country, num_users, genre="House", artist="Daft Punk"):
    return [transfer for number in range(num_users)
            for transfer in take(f"{country}{number}", country, genre, artist=artist)]


class DistanceTest(TestCase):

    def test_distances(self):

        for country, other_country, kilometres in (("ES", "NO", 2390), ("ES", "NZ", 19850), ("FJ", "WS", 1150)):
            with self.subTest(country=country, other_country=other_country):
                self.assertAlmostEqual(get_distance(country, other_country), kilometres, delta=40)

        self.assertEqual(get_distance("ES", "ES"), 0)
        self.assertIsNone(get_distance("ES", None))
        self.assertIsNone(get_distance(None, "ES"))
        self.assertIsNone(get_distance("ES", "EU"))

    def test_places_are_on_earth(self):

        self.assertGreater(len(get_places()), 200)

        for country, (latitude, longitude) in get_places().items():
            with self.subTest(country=country):
                self.assertLessEqual(abs(latitude), 90)
                self.assertLessEqual(abs(longitude), 180)

    def test_farthest_and_total(self):

        transfers = (take("anna", "NO", num_songs=9) + take("anna", "NO", day=101) + take("pol", "JP")
                     + take("eva", None))

        self.assertEqual(get_farthest_country(transfers, "ES")[0], "JP")
        self.assertIsNone(get_farthest_country(take("eva", None), "ES"))
        # Two days of anna and one of pol
        self.assertAlmostEqual(
            get_total_distance(transfers, "ES"), 2 * get_distance("ES", "NO") + get_distance("ES", "JP"))


class GenreTest(TestCase):

    def test_clear_genre(self):

        for genre, expected in (("Cumbia", "Cumbia"), ("Drum & Bass / Jungle", "Drum & Bass"), ("Other", None),
                                ("(17)", None), ("", None), (None, None), ("x" * 30, None)):
            with self.subTest(genre=genre):
                self.assertEqual(get_clear_genre(genre), expected)

    def test_widest_genre(self):

        transfers = [transfer for country in ("ES", "JP", "FR") for transfer in take_many(country, 1)]

        self.assertEqual(get_widest_genre(transfers, 3), ("House", ["ES", "JP", "FR"]))
        self.assertIsNone(get_widest_genre(transfers, 4))
        # Two that are even: none is the first
        self.assertIsNone(get_widest_genre(transfers + [
            transfer for country in ("ES", "JP", "FR") for transfer in take_many(country, 1, "Dub")], 3))


class UnusualTest(TestCase):

    def setUp(self):
        self.usual = take_many("ES", 20) + take_many("DE", 19)

    def get_finds(self, transfers, **kwargs):
        return get_unusual_finds(transfers, self.usual + transfers, **kwargs)

    def test_two_albums_to_norway(self):

        transfers = (take("ola", "NO", "Cumbia", 9, "Tremenda Jauría", "One")
                     + take("ola", "NO", "Cumbia", 8, "Tremenda Jauría", "Two"))
        find, = self.get_finds(transfers, own_country="ES")

        self.assertEqual((find.transfer.country, find.genre, find.artist, find.num_albums, find.num_songs),
                         ("NO", "Cumbia", "Tremenda Jauría", 2, 17))

    def test_loose_songs_are_not_albums(self):

        find, = self.get_finds(take("ola", "NO", "Cumbia", 9, "A") + take("ola", "NO", "Cumbia", 1, "B"))
        self.assertEqual((find.artist, find.num_albums, find.num_songs), (None, 0, 10))

    def test_what_is_not_unusual(self):

        for reason, transfers in (
            ("few songs", take("ola", "NO", "Cumbia", 3)),
            ("country not known", take("ola", None, "Cumbia", 9)),
            ("genre says nothing", take("ola", "NO", "Other", 9)),
            ("country comes often", take("ES0", "ES", "Cumbia", 9)),
            ("someone else there took it too", take("ola", "NO", "Cumbia", 9) + take("kari", "NO", "Cumbia", 9)),
            ("everyone takes it", take("ola", "NO", "House", 9) + take("kari", "NO", "Dub"))
        ):
            with self.subTest(reason=reason):
                self.assertEqual(self.get_finds(transfers), [])

        # A neighbour, and your own country
        self.assertEqual(self.get_finds(take("rui", "PT", "Cumbia", 9), own_country="ES"), [])
        self.assertEqual(self.get_finds(take("ola", "NO", "Cumbia", 9), own_country="NO"), [])

        # With few users everything would look unusual
        few = take_many("ES", 10) + take("ola", "NO", "Cumbia", 9)
        self.assertEqual(get_unusual_finds(few, few), [])

    def test_the_only_user_of_a_country(self):

        find, = self.get_finds(take("ada", "NG", "House", 9))
        self.assertEqual((find.transfer.country, find.num_albums), ("NG", 1))

    def test_one_for_each_country(self):

        transfers = take("ola", "NO", "Cumbia", 9) + take("ola", "NO", "Dub", 9) + take("yuki", "JP", "Dub", 9)
        self.assertEqual([find.transfer.country for find in self.get_finds(transfers)], ["NO", "JP"])


class HomecomingTest(TestCase):

    def test_back_home(self):

        usual = take_many("ES", 39)
        home = take("ana", "RO", num_songs=5, artist="INNA")
        artists = {"INNA": "RO", "Daft Punk": "ES"}

        (transfer, _num_albums, num_songs), = get_homecomings(home, usual + home, artists, "ES")
        self.assertEqual((transfer.artist, transfer.country, num_songs), ("INNA", "RO", 5))

        # Not known where they are from, few songs, few users and your own country
        self.assertEqual(get_homecomings(home, usual + home, {}, "ES"), [])
        self.assertEqual(get_homecomings(home[:3], usual + home, artists, "ES"), [])
        self.assertEqual(get_homecomings(home, usual[:9] + home, artists, "ES"), [])
        self.assertEqual(get_homecomings(home, usual + home, artists, "RO"), [])


class TrendTest(TestCase):

    def test_trend(self):

        others = take_many("ES", 30)
        trend = get_trend(others + take_many("DE", 8, "Techno") + take("DE9", "DE"))

        self.assertEqual((trend.country, trend.name, trend.num_fans, trend.num_users), ("DE", "Techno", 8, 9))
        self.assertEqual((trend.num_other_fans, trend.num_other_users), (0, 30))

        # Three users aren't a country, nor one who takes a lot
        self.assertIsNone(get_trend(others + take_many("DE", 3, "Techno")))
        self.assertIsNone(get_trend(others + take_many("DE", 9) + take("DE0", "DE", "Techno", 500)))

    def test_trend_of_a_country(self):

        transfers = (take_many("ES", 30) + take_many("DE", 9, "Techno", "Jeff Mills")
                     + take_many("FR", 12, "Techno", "Laurent Garnier"))

        self.assertEqual(get_trend(transfers, "DE").name, "Techno")
        self.assertEqual(get_trend(transfers, "DE", by_artist=True).name, "Jeff Mills")
        self.assertEqual(get_trend(transfers, "FR", by_artist=True).name, "Laurent Garnier")
        self.assertIsNone(get_trend(transfers, "NO"))
        self.assertEqual(count_users(transfers, "DE"), (9, 42))

    def test_no_trend_when_all_like_the_same(self):
        self.assertIsNone(get_trend(take_many("ES", 30) + take_many("DE", 30)))
