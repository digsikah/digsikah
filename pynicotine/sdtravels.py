# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where your music goes: how far, what is unusual and what a country likes more than the others. It only tells what the
transfers say: a country is where someone connects from, never where the music is from."""

import math
import os
import re

from collections import Counter
from functools import lru_cache
from operator import attrgetter
from typing import NamedTuple

import pynicotine

EARTH_RADIUS = 6371          # kilometres
EARTH_LAP = 40000
MIN_WHOLE_ALBUM = 4          # songs: with fewer, someone only took some of it
MIN_USERS = 20               # whose country is known: with fewer, everything looks unusual
MAX_COUNTRY_SHARE = 0.05     # of the users: from a country that comes often, nothing is a surprise
MAX_EXPECTED = 0.5           # users you would expect with that genre in that country, if they had nothing to do
MIN_KILOMETRES = 1000        # a neighbour isn't a surprise either
MIN_TREND_USERS = 8          # of the country, and as many from the others
MIN_TREND_FANS = 5
MIN_TREND_TIMES = 1.5        # as many as in the other countries
MIN_HOME_SONGS = 4           # of an artist, taken by someone of their country
MAX_TREND_LUCK = 0.001       # how likely it is by chance: there are many countries and genres to look at

# They say nothing of how the music sounds
VAGUE_GENRES = frozenset((
    "default", "electronic", "electronica", "general", "genre", "international", "misc", "miscellaneous", "music",
    "none", "other", "others", "undefined", "unknown", "unknown genre", "various", "various genres", "world",
    "world music"
))
MAX_GENRE_LETTERS = 24
GENRE_SEPARATOR_PATTERN = re.compile(r"\s*[;,/|\\]\s*")

_places = {}


class Find(NamedTuple):
    """What someone from a country took of a genre."""

    transfer: object         # the last one
    genre: str
    artist: "str | None"     # None when it's from several, or isn't known
    num_albums: int          # 0 when there was some song apart from whole albums
    num_songs: int
    expected: float          # the lower, the more unusual


class Trend(NamedTuple):

    country: str
    name: str                # of the genre or of the artist
    num_fans: int
    num_users: int
    num_other_fans: int
    num_other_users: int


def get_places():
    """{country: (latitude, longitude)}, read once."""

    if not _places:
        file_path = os.path.join(os.path.dirname(os.path.realpath(pynicotine.__file__)), "external", "data",
                                 "country_places.csv")

        with open(file_path, encoding="utf-8") as file_handle:
            for line in file_handle:
                if not line.startswith("#"):
                    code, latitude, longitude = line.strip().split(";")
                    _places[code] = (float(latitude), float(longitude))

    return _places


def get_distance(country, other_country):
    """In kilometres, in a straight line, or None if it isn't known where one of them is."""

    place, other_place = (get_places().get(code) for code in (country, other_country))

    if place is None or other_place is None:
        return None

    latitude, longitude, other_latitude, other_longitude = (math.radians(angle) for angle in place + other_place)
    chord = (math.sin((other_latitude - latitude) / 2) ** 2
             + math.cos(latitude) * math.cos(other_latitude) * math.sin((other_longitude - longitude) / 2) ** 2)
    return 2 * EARTH_RADIUS * math.asin(min(1, math.sqrt(chord)))


def get_farthest_country(transfers, own_country):
    """(country, kilometres), or None."""

    distances = {country: get_distance(own_country, country)
                 for country in {transfer.country for transfer in transfers}}
    return max(((country, distance) for country, distance in distances.items() if distance is not None),
               key=lambda found: (found[1], found[0]), default=None)


def get_total_distance(transfers, own_country):
    """In kilometres: one trip for each day that each user came, however many files they took."""

    visits = {(transfer.username, transfer.day): transfer.country for transfer in transfers}
    return sum(get_distance(own_country, country) or 0 for country in visits.values())


@lru_cache(maxsize=4096)  # asked for each transfer, each time that your profile opens
def get_clear_genre(genre):
    """The first genre of a tag, or None if it doesn't say how the music sounds ("Other", "(17)")."""

    name = GENRE_SEPARATOR_PATTERN.split((genre or "").strip())[0]

    if name.casefold() in VAGUE_GENRES or len(name) > MAX_GENRE_LETTERS or sum(letter.isalpha() for letter in name) < 2:
        return None

    return name


def _get_artist(transfer):
    return transfer.artist


def _get_genre(transfer):
    return get_clear_genre(transfer.genre)


def _get_genre_users(transfers, get_name=_get_genre):
    """({username: country}, {genre in lower case: usernames}) of the ones whose country is known. get_name(transfer):
    for something else than the genre."""

    countries = {}
    genre_users = {}

    for transfer in transfers:
        if transfer.country is None or transfer.song is None:
            continue

        countries[transfer.username] = transfer.country
        genre = get_name(transfer)

        if genre is not None:
            genre_users.setdefault(genre.casefold(), set()).add(transfer.username)

    return countries, genre_users


def get_widest_genre(transfers, min_countries):
    """The genre that went to most countries: (genre, countries, the first one first), or None if two are even."""

    genres = {}

    for transfer in sorted(transfers, key=attrgetter("moment")):
        genre = get_clear_genre(transfer.genre)

        if genre is not None and transfer.country is not None and transfer.song is not None:
            _name, countries = genres.setdefault(genre.casefold(), (genre, {}))
            countries[transfer.country] = True

    found = sorted(genres.values(), key=lambda genre: -len(genre[1]))

    if not found or len(found[0][1]) < min_countries:
        return None

    if len(found) > 1 and len(found[0][1]) == len(found[1][1]):
        return None

    return found[0][0], list(found[0][1])


def _count_albums(songs):
    """0 when there is some song apart from whole albums."""

    albums = {}

    for transfer in songs:
        albums.setdefault(transfer.album, set()).add(transfer.song)

    is_whole = None not in albums and all(len(found) >= MIN_WHOLE_ALBUM for found in albums.values())
    return len(albums) if is_whole else 0


def get_unusual_finds(transfers, all_transfers, own_country=None):
    """At least a few songs of a genre, taken by the only user of a country that rarely comes who wanted it: the most
    unusual first, one for each country. What is unusual is measured with everyone who ever came (all_transfers), not
    with what a country is known for."""

    countries, genre_users = _get_genre_users(all_transfers)

    if len(countries) < MIN_USERS:
        return []

    country_users = {}

    for username, country in countries.items():
        country_users.setdefault(country, set()).add(username)

    taken = {}

    for transfer in transfers:
        genre = get_clear_genre(transfer.genre)

        if genre is not None and transfer.song is not None and transfer.username in countries:
            taken.setdefault((transfer.username, genre.casefold()), []).append(transfer)

    finds = {}

    for (username, genre), songs in taken.items():
        country = countries[username]
        users = country_users[country]
        distance = get_distance(own_country, country)
        num_songs = len({transfer.song for transfer in songs})

        if (country == own_country or num_songs < MIN_WHOLE_ALBUM
                or distance is not None and distance < MIN_KILOMETRES
                or len(users) > MAX_COUNTRY_SHARE * len(countries) or genre_users[genre] & users != {username}):
            continue

        expected = len(users) * len(genre_users[genre]) / len(countries)

        # The only user who ever came from a country is one, whatever they took
        if expected > MAX_EXPECTED and len(users) > 1:
            continue

        artists = {transfer.artist for transfer in songs}
        last = max(songs, key=attrgetter("moment"))
        find = Find(last, get_clear_genre(last.genre), artists.pop() if len(artists) == 1 else None,
                    _count_albums(songs), num_songs, expected)
        best = finds.get(country)

        if best is None or (find.expected, -last.moment) < (best.expected, -best.transfer.moment):
            finds[country] = find

    return sorted(finds.values(), key=lambda find: (find.expected, -find.transfer.moment, find.transfer.username))


def get_homecomings(transfers, all_transfers, artist_countries, own_country=None):
    """Music that went back to the country of its artist, one that rarely comes: [(last transfer, how many whole
    albums, how many songs)], the last one first and once for each country. artist_countries: {artist: country}, the
    ones that are known."""

    countries = {transfer.username: transfer.country for transfer in all_transfers if transfer.country is not None}
    num_users = Counter(countries.values())
    taken = {}

    for transfer in transfers:
        country = transfer.country

        if (transfer.song is not None and country is not None and country != own_country
                and artist_countries.get(transfer.artist) == country and len(countries) >= MIN_USERS
                and num_users[country] <= MAX_COUNTRY_SHARE * len(countries)):
            taken.setdefault((transfer.username, transfer.artist), []).append(transfer)

    found = {}

    for songs in sorted(taken.values(), key=lambda songs: max(transfer.moment for transfer in songs)):
        num_songs = len({transfer.song for transfer in songs})

        if num_songs >= MIN_HOME_SONGS:
            last = max(songs, key=attrgetter("moment"))
            found[last.country] = last, _count_albums(songs), num_songs

    return sorted(found.values(), key=lambda home: -home[0].moment)


def _get_luck(num_fans, num_users, num_all_fans, num_all_users):
    """How likely it is that at least num_fans of num_users are among num_all_fans of num_all_users by chance (the
    exact test of Fisher)."""

    ways = sum(math.comb(num_all_fans, count) * math.comb(num_all_users - num_all_fans, num_users - count)
               for count in range(num_fans, min(num_users, num_all_fans) + 1))
    return ways / math.comb(num_all_users, num_users)


def count_users(transfers, country):
    """(users from the country, users from the others) that a trend can be told from."""

    countries, _genre_users = _get_genre_users(transfers)
    num_users = sum(1 for user_country in countries.values() if user_country == country)
    return num_users, len(countries) - num_users


def get_trend(transfers, of_country=None, by_artist=False):
    """The genre, or the artist, that most of the users of a country take, and far fewer of the others, or None. By
    users and not by files, so that one who takes a lot isn't a whole country, and only when it's hardly by chance.
    of_country: only for this one."""

    get_name = _get_artist if by_artist else _get_genre
    countries, genre_users = _get_genre_users(transfers, get_name)
    country_users = {}
    names = {}
    best = None

    for username, country in countries.items():
        country_users.setdefault(country, set()).add(username)

    for transfer in transfers:
        genre = get_name(transfer)

        if genre is not None:
            names.setdefault(genre.casefold(), genre)

    for country, users in sorted(country_users.items()):
        num_others = len(countries) - len(users)

        if of_country is not None and country != of_country:
            continue

        if len(users) < MIN_TREND_USERS or num_others < MIN_TREND_USERS:
            continue

        for genre, fans in sorted(genre_users.items()):
            num_fans = len(fans & users)
            num_other_fans = len(fans) - num_fans

            if (num_fans < MIN_TREND_FANS or num_fans * 2 < len(users)
                    or num_fans / len(users) < MIN_TREND_TIMES * num_other_fans / num_others):
                continue

            luck = _get_luck(num_fans, len(users), len(fans), len(countries))

            if luck <= MAX_TREND_LUCK and (best is None or luck < best[0]):
                best = luck, Trend(country, names[genre], num_fans, len(users), num_other_fans, num_others)

    return best[1] if best is not None else None
