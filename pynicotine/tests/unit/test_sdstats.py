# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Statistics counts everything it says it counts, and invents nothing."""

import os
import tempfile
import time

from datetime import date
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdstats
from pynicotine.networkfilter import NetworkFilter
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.sdstats import FileTags
from pynicotine.sdstats import Period
from pynicotine.sdstats import Statistics
from pynicotine.sdstats import count_by
from pynicotine.sdstats import count_refused
from pynicotine.sdstats import count_spellings
from pynicotine.sdstats import format_percent
from pynicotine.sdstats import get_album_artist
from pynicotine.sdstats import get_song_title
from pynicotine.sdstats import get_total
from pynicotine.sdstats import is_audio_file

TODAY = date(2026, 12, 24)


def row(local_path, username="anna", size=10, day=TODAY, hour=12, result="done", quality=None):
    return {
        "local_path": local_path, "virtual_path": local_path.replace("/", "\\"), "username": username, "size": size,
        "finished_at": int(time.mktime((day.year, day.month, day.day, hour, 0, 0, 0, 0, -1))), "result": result,
        "quality": quality
    }


def count_albums(rows, tags):

    statistics = Statistics(rows, tags, lambda _username: None)
    counts = statistics.sort_albums(count_by(statistics.transfers, "album"))
    return [(statistics.albums[count.key], count) for count in counts]


class StatsTest(TestCase):

    def test_every_artist_is_counted(self):

        artists = count_spellings([f"Artist {number}" for number in range(40)] + ["artist 1", None])

        self.assertEqual(len(artists), 40)
        self.assertEqual(sum(artists.values()), 41)

    def test_most_usual_spelling_wins(self):
        self.assertEqual(dict(count_spellings(["scooter", "Scooter", "Scooter"])), {"Scooter": 3})

    def test_compilation_is_one_album(self):

        tags = {f"/m/hits/{number}.mp3": FileTags(None, f"Artist {number}", "Hits") for number in range(4)}
        albums = count_albums([row(path) for path in tags], tags)

        self.assertEqual([(album.title, album.artist, count.num_files) for album, count in albums], [("Hits", "", 4)])

    def test_artist_of_an_album(self):

        for files, expected in (
            ([FileTags(None, "A", "X"), FileTags(None, "A feat. B", "X")], ("A", False)),
            ([FileTags(None, "B", "X", "A")], ("A", False)),
            # One song of a compilation: its artist isn't the album's
            ([FileTags(None, "A", "X", "Various Artists")], ("", True)),
            ([FileTags(None, "A", "X"), FileTags(None, "B", "X")], ("", True)),
            # A stray album artist in one or two songs, that a program took from another record
            ([FileTags(None, "A", "X")] * 20 + [FileTags(None, "A", "X", "B"), FileTags(None, "A", "X", "C")],
             ("A", False)),
            ([FileTags(None, "A", "X")] * 3 + [FileTags(None, "A", "X", "Various Artists")], ("A", False)),
            # No majority: the album artist still says more than the songs
            ([FileTags(None, "A", "X", "D"), FileTags(None, "B", "X"), FileTags(None, "C", "X")], ("D", False)),
            ([FileTags(None, "A", "X", "V.A."), FileTags(None, "B", "X"), FileTags(None, "C", "X")], ("", True)),
            # Not known: not made up, and not called a compilation
            ([FileTags(None, None, "X")], ("", False)),
            ([FileTags(None, "A", "X"), FileTags(None, None, "X"), FileTags(None, None, "X")], ("", False))
        ):
            self.assertEqual(get_album_artist(files), expected)

    def test_a_stray_album_artist_is_not_another_album(self):

        tags = {f"/m/a/{number}.mp3": FileTags(None, "A", "Hits") for number in range(4)}
        tags["/m/a/4.mp3"] = FileTags(None, "A", "Hits", "Z")
        albums = count_albums([row(path) for path in tags], tags)

        self.assertEqual([(album.artist, count.num_files) for album, count in albums], [("A", 5)])

    def test_same_title_by_two_artists_in_a_folder(self):

        tags = {f"/m/a/{number}.mp3": FileTags(None, "A", "Hits", "A") for number in range(4)}
        tags.update({f"/m/a/b{number}.mp3": FileTags(None, "B", "Hits", "B") for number in range(2)})
        albums = count_albums([row(path) for path in tags], tags)

        self.assertEqual([(album.artist, count.num_files) for album, count in albums], [("A", 4), ("B", 2)])

    def test_a_song_taken_many_times_is_one_song(self):

        tags = {"/m/1.mp3": FileTags(None, "A", "Hits"), "/m/2.mp3": FileTags(None, "B", "Hits")}
        (album, _count), = count_albums([row("/m/1.mp3")] * 5 + [row("/m/2.mp3")], tags)

        self.assertEqual((album.artist, album.is_compilation), ("", True))

    def test_same_title_of_two_artists_is_two_albums(self):

        tags = {"/m/a/1.mp3": FileTags(None, "A", "Greatest Hits", "A"),
                "/m/b/1.mp3": FileTags(None, "B", "Greatest Hits", "B")}

        self.assertEqual(len(count_albums([row(path) for path in tags], tags)), 2)

    def test_discs_of_an_album_are_together(self):

        tags = {"/m/a/cd1/1.mp3": FileTags(None, "A", "Live", "A"),
                "/m/a/cd2/1.mp3": FileTags(None, "A", "Live", "A")}

        self.assertEqual(len(count_albums([row(path) for path in tags], tags)), 1)

    def test_folder_name_is_not_an_album(self):

        tags = {"/m/Playlists/1.mp3": FileTags(None, "A", None)}
        self.assertEqual(count_albums([row("/m/Playlists/1.mp3")], tags), [])

    def test_albums_by_people(self):

        tags = {"/x/1.mp3": FileTags(None, "X", "X"), "/y/1.mp3": FileTags(None, "Y", "Y")}
        rows = [row("/x/1.mp3")] * 5 + [row("/y/1.mp3", "pol"), row("/y/1.mp3", "marta")]

        self.assertEqual(count_albums(rows, tags)[0][0].title, "Y")

    def test_covers_are_not_songs(self):

        self.assertTrue(is_audio_file("C:\\Music\\01.FLAC"))
        self.assertFalse(is_audio_file("C:\\Music\\cover.jpg"))
        self.assertFalse(is_audio_file("C:\\Music\\list.m3u"))

    def test_year(self):

        for text, year in (("1994", 1994), ("1994-05-02", 1994), ("02/05/1994", 1994), ("0000", None), ("19", None),
                           ("", None), (None, None)):
            self.assertEqual(sdstats.get_year(text), year)

    def test_something_is_never_zero_percent(self):

        self.assertEqual(format_percent(1, 697), "<1%")
        self.assertEqual(format_percent(0, 697), "0%")
        self.assertEqual(format_percent(1, 4), "25%")
        self.assertEqual(format_percent(0, 0), "0%")


class PeriodTest(TestCase):

    def test_days_are_whole_and_end_today(self):

        period = Period("7", TODAY, first_day=date(2026, 1, 1))

        self.assertEqual(period.start, date(2026, 12, 18))
        self.assertEqual(period.previous, (date(2026, 12, 11), date(2026, 12, 17)))
        self.assertFalse(period.by_month)

    def test_a_year_is_twelve_whole_months(self):

        period = Period("365", TODAY, first_day=date(2024, 1, 1))

        self.assertEqual(period.start, date(2026, 1, 1))
        self.assertEqual(period.previous, (date(2025, 1, 1), date(2025, 12, 24)))
        self.assertTrue(period.by_month)
        self.assertEqual(Period("365", date(2027, 3, 1)).start, date(2026, 4, 1))

    def test_leap_day(self):
        self.assertEqual(Period("365", date(2028, 2, 29), first_day=date(2020, 1, 1)).previous[1], date(2027, 2, 28))

    def test_not_compared_with_days_without_history(self):

        self.assertIsNone(Period("30", TODAY, first_day=date(2026, 11, 1)).previous)
        self.assertIsNotNone(Period("30", TODAY, first_day=date(2026, 10, 1)).previous)
        self.assertIsNone(Period("30", TODAY).previous)

    def test_everything_goes_by_days_while_it_is_short(self):

        short = Period("all", TODAY, first_day=date(2026, 12, 1))
        long = Period("all", TODAY, first_day=date(2025, 12, 1))

        self.assertEqual((short.by_month, long.by_month), (False, True))
        self.assertTrue(long.covers_everything)
        self.assertEqual(Period("all", TODAY).start, TODAY)

    def test_a_year_with_little_history_goes_by_days(self):
        self.assertFalse(Period("365", TODAY, first_day=TODAY - timedelta(days=13)).by_month)


class SongsTest(TestCase):

    TAGS = {f"/m/a/{number:02d} - Song {number}.flac": FileTags("House", "Daft Punk", "Discovery")
            for number in range(1, 9)}

    def test_whole_albums_dont_count_as_songs(self):

        paths = list(self.TAGS)
        statistics = Statistics(
            [row(path, "anna") for path in paths] + [row(paths[2], "pol"), row(paths[2], "marta"), row("/m/b/x.mp3")],
            self.TAGS, lambda _username: None)
        transfers = statistics.transfers
        loose = statistics.select_loose_songs(transfers, transfers)
        self.assertEqual(sorted(transfer.song for transfer in loose), [paths[2], paths[2], "/m/b/x.mp3"])

        # Filtered down to one song, it still comes from someone who took them all
        only_anna = [transfer for transfer in transfers if transfer.username == "anna"][:1]
        self.assertEqual(statistics.select_loose_songs(only_anna, transfers), [])

    def test_latest_downloads(self):
        """The last one first: an album is one, and of an album you only took a song of, it's the song."""

        old, new, loose = ([f"/m/{name}/{number}.mp3" for number in range(1, 7)] for name in ("old", "new", "loose"))
        tags = {path: FileTags(None, "X", path.split("/")[2]) for path in old + new + loose}
        statistics = Statistics(
            [row(loose[0]), row("/m/x/cover.jpg")] + [row(path) for path in new] + [row(loose[0])]
            + [row(path, day=date(2026, 12, 1)) for path in old], tags, lambda _username: None, is_down=True)
        latest = statistics.get_latest(statistics.transfers, statistics.transfers)
        self.assertEqual([(kind, key if kind == "song" else statistics.albums[key].title, num_files)
                          for kind, key, _transfer, num_files in latest],
                         [("song", loose[0], 1), ("album", "new", 6), ("album", "old", 6)])

        # With a filter that leaves one song of the album, it's still the album
        only_one = [transfer for transfer in statistics.transfers if transfer.song == new[0]]
        self.assertEqual([(kind, num_files) for kind, _key, _transfer, num_files in statistics.get_latest(
            only_one, statistics.transfers)], [("album", 1)])

    def test_several_artists_are_said_as_in_your_collection(self):

        tags = {"/m/1.flac": FileTags(None, "Coppa;Icicle", "Nil"), "/m/2.flac": FileTags(None, "Coppa;Icicle", "Nil"),
                "/m/3.flac": FileTags(None, "Coppa; Icicle", "Nil")}
        statistics = Statistics([row(path) for path in tags], tags, lambda _username: None)
        self.assertEqual({transfer.artist for transfer in statistics.transfers}, {"Coppa, Icicle"})
        self.assertEqual({album.artist for album in statistics.albums.values()}, {"Coppa, Icicle"})

    def test_a_folder_with_a_dot_is_not_a_format(self):

        statistics = Statistics([row("/m/Vol. 1/README"), row("/m/Vol. 1/a.CBZ")], {}, lambda _username: None)
        self.assertEqual({transfer.format[0] for transfer in statistics.transfers}, {"", "CBZ"})

    def test_downloads_with_mostly_unknown_bits(self):
        """One FLAC and not two: Soulseek often doesn't say the bits."""

        for num_unknown, expected in ((3, {("FLAC", None)}), (1, {("FLAC", None), ("FLAC", 16)})):
            rows = [row("/m/a.flac", quality="16")] + [row(f"/m/{number}.flac") for number in range(num_unknown)]

            with patch.object(sdstats, "unpack_quality",
                              lambda quality: type("Quality", (), {"bit_depth": 16})() if quality else None):
                statistics = Statistics(rows, {}, lambda _username: None, is_down=True)

            with self.subTest(num_unknown=num_unknown):
                self.assertEqual({transfer.format for transfer in statistics.transfers}, expected)

    def test_downloaded_album_whose_files_are_gone(self):
        """Its folder says how it's called, if it was taken whole and nothing is known of any of its songs."""

        def folder(path, num_songs):
            return [row(f"{path}/{number:02d}.mp3", "rebif") for number in range(num_songs)]

        rows = folder("music/Maldonados/2013 - Entremaliadures", 6) + folder("music/New folder", 6) + folder(
            "music/Some songs", 3) + folder("music/Hits", 6)
        tags = {"music/Hits/00.mp3": FileTags(None, "X")}
        statistics = Statistics(rows, tags, lambda _username: None, is_down=True)
        latest = [(statistics.albums[key].artist, statistics.albums[key].title, num_files)
                  for kind, key, _transfer, num_files in statistics.get_latest(
                      statistics.transfers, statistics.transfers) if kind == "album"]
        self.assertEqual(latest, [("Maldonados", "Entremaliadures", 6)])

        # What others take from you is called as its tags say, or not at all
        self.assertEqual(Statistics(rows, tags, lambda _username: None).albums, {})

    def test_song_title_comes_from_the_name_of_the_file(self):

        for path, artist, title in (
            ("/m/03 - One More Time.flac", "Daft Punk", "One More Time"),
            ("C:\\m\\1-03. One_More Time.mp3", None, "One More Time"),
            ("/m/Daft Punk - 03 - One More Time.flac", "Daft Punk", "One More Time"),
            ("/m/99 Luftballons.mp3", None, "99 Luftballons"),
            ("/m/04 7 Seconds.mp3", None, "7 Seconds"),
            ("/m/1979.flac", None, "1979"),
            ("/m/07.flac", None, "07")
        ):
            with self.subTest(path=path):
                self.assertEqual(get_song_title(path, artist), title)

    def test_song_title_is_the_one_of_its_tag(self):

        for title_tag, title in (
            ("Hallelujah", "Hallelujah"), ("99 Luftballons", "99 Luftballons"), ("1979", "1979"),
            ("Jeff Buckley - Grace", "Grace"), ("Track Star", "Track Star"),
            # Nobody filled it in
            ("Track 07", "Lover"), ("AudioTrack 07", "Lover"), ("Pista 7", "Lover"), ("07", "Lover"), ("", "Lover"),
            (None, "Lover"), ("07 - lover.mp3", "Lover"), ("www.example.com", "Lover")
        ):
            with self.subTest(title_tag=title_tag):
                self.assertEqual(get_song_title("/m/07 - Lover.mp3", "Jeff Buckley", title_tag), title)


class StatisticsTest(TestCase):

    TAGS = {
        "/m/1.flac": FileTags("House", "Daft Punk", "Discovery", "Daft Punk"),
        "/m/2.flac": FileTags("house", "Daft Punk", "Discovery", "Daft Punk"),
        "/n/1.mp3": FileTags("Dub", "The Upsetters", "Super Ape")
    }

    def setUp(self):

        rows = [
            row("/m/1.flac", "anna", 30, hour=23, quality="16"),
            row("/m/2.flac", "anna", 30, day=date(2026, 12, 23)),
            row("/m/cover.jpg", "anna", 1, day=date(2026, 12, 23)),
            row("/n/1.mp3", "pol", 10, day=date(2026, 12, 22)),
            row("/n/gone.mp3", "marta", 10, day=date(2026, 12, 22)),
            row("/n/1.mp3", "pol", 10, result="denied"),
            row("/n/1.mp3", "anna", 10, day=date(2026, 6, 1))
        ]
        self.statistics = Statistics(rows, self.TAGS, {"anna": "ES", "pol": "GB"}.get)
        self.period = Period("7", TODAY, first_day=date(2026, 6, 1))
        self.transfers = self.statistics.get_period_transfers(self.period)

    def test_counts_what_finished_in_the_period(self):

        total = get_total(self.transfers)

        self.assertEqual((total.num_files, total.num_bytes), (5, 81))
        self.assertEqual(total.usernames, {"anna", "pol", "marta"})
        self.assertEqual(total.artists, {"Daft Punk", "The Upsetters"})

    def test_what_is_not_known_is_counted_apart(self):

        self.assertEqual([(count.key, count.num_files) for count in count_by(self.transfers, "country")],
                         [("ES", 3), ("GB", 1), (None, 1)])
        songs = [transfer for transfer in self.transfers if transfer.is_song]
        # The cover isn't a song without genre; the file that is gone is
        self.assertEqual({count.key: count.num_files for count in count_by(songs, "genre")},
                         {"House": 2, "Dub": 1, None: 1})

    def test_filters_add_up(self):

        select = self.statistics.select

        self.assertEqual(len(select(self.transfers, {"username": "anna"})), 3)
        self.assertEqual(len(select(self.transfers, {"username": "anna", "genre": "House"})), 2)
        # The list of genres shows all the genres of anna, not only the chosen one
        self.assertEqual(
            len(select(self.transfers, {"username": "anna", "genre": "Dub"}, skip="genre")), 3)
        self.assertEqual(select(self.transfers, {"username": "anna", "genre": "Dub"}), [])

    def test_formats(self):

        with patch.object(sdstats, "unpack_quality",
                          lambda quality: type("Quality", (), {"bit_depth": 16})() if quality else None):
            statistics = Statistics([row("/m/1.flac", quality="16"), row("/m/2.flac"), row("/n/1.mp3")], {},
                                    lambda _username: None)

        self.assertEqual({count.key for count in count_by(statistics.transfers, "format")},
                         {("FLAC", 16), ("FLAC", None), ("MP3", None)})
        self.assertEqual(statistics.with_bits, {"FLAC"})

    def test_biggest_visit(self):

        rows = [row(f"/m/{number}.flac", "anna", day=TODAY - timedelta(days=number)) for number in range(3)]
        # Before and after midnight: only one visit
        rows += [row("/n/1.mp3", "pol", day=TODAY - timedelta(days=5), hour=1),
                 row("/n/2.mp3", "pol", day=TODAY - timedelta(days=6), hour=23)]
        statistics = Statistics(rows, {}, lambda _username: None)
        username, transfers = statistics.get_biggest_visit(statistics.transfers)

        # Anna took more, but not in 24 hours
        self.assertEqual(username, "pol")
        self.assertEqual([transfer.song for transfer in transfers], ["/n/2.mp3", "/n/1.mp3"])
        self.assertIsNone(statistics.get_biggest_visit([]))

    def test_farthest_song(self):

        rows = [
            row("/m/1.flac", "anna", day=TODAY), row("/m/1.flac", "pol", day=TODAY - timedelta(days=2)),
            row("/m/1.flac", "nobody"), row("/m/2.flac", "anna"), row("/m/2.flac", "anna"), row("/m/cover.jpg", "eva")
        ]
        statistics = Statistics(rows, {}, {"anna": "ES", "pol": "JP", "eva": "FR"}.get)
        transfer, countries = statistics.get_farthest_song(statistics.transfers)

        self.assertEqual((transfer.song, countries), ("/m/1.flac", ["JP", "ES"]))
        self.assertIsNone(statistics.get_farthest_song([]))

    def test_world_countries(self):
        """Each country once, on the day it came first. Territories and unknown countries aren't counted."""

        rows = [
            row("/m/3.flac", "anna"), row("/m/4.flac", "nobody"), row("/m/5.flac", "rico"),
            row("/m/2.flac", "pol", day=TODAY - timedelta(days=4)),
            row("/m/1.flac", "anna", day=TODAY - timedelta(days=90))
        ]
        statistics = Statistics(rows, {}, {"anna": "ES", "pol": "JP", "rico": "PR"}.get)

        self.assertEqual(list(statistics.get_world_countries().items()), [
            ("ES", (TODAY - timedelta(days=90)).toordinal()), ("JP", (TODAY - timedelta(days=4)).toordinal())])
        self.assertEqual(Statistics([], {}, {}.get).get_world_countries(), {})

        self.assertEqual(len(sdstats.WORLD_COUNTRIES), 195)
        self.assertFalse(sdstats.WORLD_COUNTRIES - set(NetworkFilter.COUNTRIES))

    def test_country_debut(self):
        """A country that had come before isn't new, even if it's the last one that came."""

        rows = [
            row("/m/3.flac", "anna"), row("/m/4.flac", "nobody"),
            row("/m/2.flac", "pol", day=TODAY - timedelta(days=4)),
            row("/m/1.flac", "anna", day=TODAY - timedelta(days=90))
        ]
        statistics = Statistics(rows, {}, {"anna": "ES", "pol": "JP"}.get)

        debut = statistics.get_country_debut(statistics.transfers)
        self.assertEqual((debut.country, debut.username, debut.song), ("JP", "pol", "/m/2.flac"))

        # None is new in the last days
        self.assertIsNone(statistics.get_country_debut(statistics.transfers[:2]))
        self.assertIsNone(statistics.get_country_debut([]))

    def test_same_day_song(self):

        rows = [
            row("/m/1.flac", "anna", hour=9), row("/m/1.flac", "marc", hour=10), row("/m/1.flac", "pol", hour=11),
            row("/m/2.flac", "anna", day=TODAY - timedelta(days=3)),
            row("/m/2.flac", "pol", day=TODAY - timedelta(days=3)),
            row("/m/3.flac", "anna"), row("/m/3.flac", "pol", day=TODAY - timedelta(days=1))
        ]
        statistics = Statistics(rows, {}, {"anna": "ES", "marc": "ES", "pol": "JP"}.get)

        def get_pair(**kwargs):
            pair = statistics.get_same_day_song(statistics.transfers, **kwargs)
            return pair[0].song, {transfer.username for transfer in pair}

        self.assertEqual(get_pair(), ("/m/1.flac", {"anna", "pol"}))
        self.assertEqual(get_pair(skip_song="/m/1.flac"), ("/m/2.flac", {"anna", "pol"}))
        self.assertIsNone(statistics.get_same_day_song(statistics.transfers[-2:]))

    def test_night_and_most_faithful(self):

        rows = [row("/m/1.flac", "anna", hour=5), row("/m/2.flac", "pol", hour=6), row("/m/3.flac", "pol", hour=7),
                row("/m/1.flac", "anna", day=TODAY - timedelta(days=1), hour=12)]
        statistics = Statistics(rows, {}, lambda _username: None)

        self.assertEqual([transfer.song for transfer in statistics.get_night_transfers(statistics.transfers)],
                         ["/m/1.flac"])
        self.assertEqual(statistics.get_most_faithful(statistics.transfers), ("anna", 2))
        self.assertIsNone(statistics.get_most_faithful([]))

    def test_refused_requests(self):

        rows = [
            {**row("/m/1.flac", "anna", result="denied", hour=13), "reason": "no_share"},
            {**row("/m/1.flac", "pol", result="banned"), "reason": "banned"}, {**row("/m/1.flac"), "reason": None}
        ]

        self.assertEqual(count_refused(rows), {"no_share": 1, "banned": 1})
        self.assertEqual(count_refused(rows, {"country": "ES"}, {"anna": "ES"}.get), {"no_share": 1})
        self.assertEqual(count_refused(rows, {"username": "pol"}), {"banned": 1})

        # Nobody knows the genre of what wasn't sent
        self.assertIsNone(count_refused(rows, {"genre": "Jungle"}))


class YearsAndNewArtistsTest(TestCase):

    TAGS = {
        "/m/old/1.flac": FileTags("Dub", "King Tubby", "Dub", None, 1976),
        "/m/new/1.flac": FileTags("House", "Daft Punk", "Homework", None, 1997),
        "/m/new/2.flac": FileTags("Disco", "Daft Punk", "Homework", None, 1997),
        "/m/new/3.flac": FileTags("House", "Daft Punk", "Homework", None, 1998),
        "/m/none/1.flac": FileTags("Pop", "INNA", "Hot", None, None)
    }

    def setUp(self):

        self.statistics = Statistics([
            row("/m/new/1.flac"), row("/m/new/2.flac"), row("/m/new/3.flac"),
            row("/m/none/1.flac", day=date(2026, 12, 20)),
            row("/m/old/1.flac", day=date(2026, 12, 19)),
            row("/m/old/1.flac", day=date(2026, 3, 1))
        ], self.TAGS, lambda _username: None)

    def test_decades(self):

        counts = {count.key: count.num_files for count in count_by(self.statistics.transfers, "decade")}
        self.assertEqual(counts, {1990: 3, 1970: 2, None: 1})
        self.assertEqual(
            len(self.statistics.select(self.statistics.transfers, {"decade": 1990})), 3)

    def test_oldest_album(self):

        oldest = self.statistics.get_oldest_album(count_by(self.statistics.transfers, "album"))
        self.assertEqual(self.statistics.albums[oldest.key].title, "Dub")
        self.assertEqual({album.title: album.year for album in self.statistics.albums.values()},
                         {"Dub": 1976, "Homework": 1997, "Hot": None})
        self.assertIsNone(self.statistics.get_oldest_album([]))

    def test_new_artists_are_new_the_first_time_ever(self):

        def get_new(period_id):
            period = Period(period_id, TODAY, date(2026, 3, 1))
            counts = count_by(self.statistics.get_period_transfers(period), "artist")
            return [count.key for count in self.statistics.get_new_artists(counts, period)]

        # King Tubby had been downloaded months ago; the last one goes first
        self.assertEqual(get_new("7"), ["Daft Punk", "INNA"])
        self.assertEqual(get_new("all"), ["Daft Punk", "INNA", "King Tubby"])

    def test_main_genre_of_an_artist(self):
        self.assertEqual(self.statistics.main_genres["Daft Punk"], "House")


class SavedTagsTest(TestCase):

    class Database:

        def __init__(self):
            self.saved = {}

        def set_file_tags(self, found):
            self.saved.update(found)

    def test_only_changed_files_are_read(self):

        database = self.Database()

        with tempfile.TemporaryDirectory() as folder_path, \
                patch.object(sdstats, "read_file_tags", return_value=FileTags("Dub")) as read:
            song_path = os.path.join(folder_path, "1.mp3")
            cover_path = os.path.join(folder_path, "cover.jpg")

            for file_path in (song_path, cover_path):
                with open(file_path, "wb"):
                    pass

            gone_path = os.path.join(folder_path, "gone.mp3")
            known = {song_path: None, cover_path: None, gone_path: 5}

            self.assertEqual(sdstats.update_file_tags(database, known), {song_path: FileTags("Dub")})
            # The file that isn't there any more keeps what was saved
            self.assertEqual(list(database.saved), [song_path])

            known[song_path] = database.saved[song_path][1]
            self.assertEqual(sdstats.update_file_tags(database, known), {})
            self.assertEqual(read.call_count, 1)

    def test_tags_are_known_with_the_disk_full(self):

        database = SouldiggerDatabase(":memory:")
        database.open()
        self.addCleanup(database.close)
        connection = database._connection  # pylint: disable=protected-access
        connection.execute(f"PRAGMA max_page_count = {connection.execute('PRAGMA page_count').fetchone()[0]}")

        with patch.object(sdstats, "read_file_tags", return_value=FileTags("a" * 300000)), \
                patch.object(sdstats.os, "stat", return_value=os.stat(__file__)):
            found = sdstats.update_file_tags(database, {"1.mp3": None, "2.mp3": None}, batch_size=1)

        self.assertEqual(list(found), ["1.mp3", "2.mp3"])
        self.assertEqual(database.get_file_tags(), {})


class TidyTagsTest(TestCase):

    def test_in_one_line(self):

        self.assertEqual(sdstats.tidy_tag("One\r\ntwo\tthree\x00"), "One two three")
        self.assertEqual(sdstats.tidy_tag("\u202eabc\u202c def\u2028ghi"), "abc def ghi")
        self.assertIsNone(sdstats.tidy_tag("\n"))
        self.assertIsNone(sdstats.tidy_tag(None))
        self.assertEqual(sdstats.tidy_tag("Sigur Rós – ( )"), "Sigur Rós – ( )")

        tags = FileTags("Dub", "A  B", "C", None, 1999)
        self.assertIs(sdstats.tidy_tags(tags), tags)
        self.assertEqual(sdstats.tidy_tags(FileTags("Dub\nJazz", "A", "\x00", None, 1999)),
                         FileTags("Dub Jazz", "A", None, None, 1999))
