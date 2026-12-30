# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the large map of Statistics says of each country: what is taken there, and which of your artists are from it. A
taste is something that at least two users share: what only one took says nothing of a country."""

from typing import NamedTuple

from pynicotine.sdfind import fold_text
from pynicotine.sdtravels import get_clear_genre

MIN_SHARED = 2   # users


class CountryFacts(NamedTuple):

    num_users: int
    num_files: int
    genres: list           # [(name, how many)], the first one first. Of your uploads, how many users share it
    artists: list
    decades: list
    taken_artists: list    # when there's nothing in common: [name], the one with most songs first
    taken_genre: "str | None"
    first_day: "int | None"
    last_day: "int | None"


class CountryArtist(NamedTuple):

    name: str
    genre: str
    place: object          # ArtistPlace
    num_songs: int


def _rank(transfers, get_name, is_by_users):
    """[(name, how many)]. By users, so that one who takes a lot isn't a whole country, or else by songs."""

    names = {}
    songs = {}
    users = {}

    for transfer in transfers:
        name = get_name(transfer)

        if name is None or transfer.song is None:
            continue

        key = name.casefold() if isinstance(name, str) else name
        names.setdefault(key, name)
        songs.setdefault(key, set()).add(transfer.song)
        users.setdefault(key, set()).add(transfer.username)

    counted = users if is_by_users else songs
    minimum = MIN_SHARED if is_by_users else 1
    found = [key for key in names if len(counted[key]) >= minimum]
    found.sort(key=lambda key: (-len(counted[key]), -len(songs[key]), str(names[key])))
    return [(names[key], len(counted[key])) for key in found]


def get_country_facts(transfers, all_transfers, country, is_up):
    """transfers: those of the period. all_transfers: since the first day. Of your downloads, what you take is your
    own taste: it's counted by songs. None if there's nothing from there."""

    found = [transfer for transfer in transfers if transfer.country == country]

    if not found:
        return None

    genres = _rank(found, lambda transfer: get_clear_genre(transfer.genre), is_up)
    artists = _rank(found, lambda transfer: transfer.artist, is_up)
    taken_artists = []
    taken_genre = None

    if not genres and not artists:
        taken_artists = [name for name, _count in _rank(found, lambda transfer: transfer.artist, False)]
        taken_genres = _rank(found, lambda transfer: get_clear_genre(transfer.genre), False)
        taken_genre = taken_genres[0][0] if taken_genres else None

    days = [transfer.day for transfer in all_transfers if transfer.country == country]
    return CountryFacts(
        len({transfer.username for transfer in found}), len(found), genres, artists,
        _rank(found, lambda transfer: transfer.decade, is_up), taken_artists, taken_genre,
        min(days, default=None), max(days, default=None))


def group_artists(artists, num_songs, places):
    """{country: [CountryArtist]}, those with more songs first. artists: [ArtistItem]. num_songs: {sort name: how
    many}. places: from sdartistplaces.get_places()."""

    countries = {}

    for artist in artists:
        place = places.get(fold_text(artist.name))

        if place is not None:
            countries.setdefault(place.country, []).append(
                CountryArtist(artist.name, artist.genre, place, num_songs.get(artist.sort_name, 0)))

    for found in countries.values():
        found.sort(key=lambda artist: (-artist.num_songs, artist.name.casefold()))

    return countries
