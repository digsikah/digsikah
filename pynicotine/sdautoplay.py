# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the small player goes on with when what you chose is over: other songs of your collection of the same genre.
Without GTK, so it can be tested on its own."""

import random

from pynicotine.sdcollectionitems import is_vague_genre
from pynicotine.sdfind import fold
from pynicotine.sdgenres import get_family

NUM_SONGS = 20  # each time: when they are over too, others come


def _spread_artists(songs):
    """The same ones, without two in a row by the same artist while there's another."""

    waiting, spread, last_artist = list(songs), [], None

    while waiting:
        index = next((i for i, song in enumerate(waiting) if not song.sort_name or song.sort_name != last_artist), 0)
        song = waiting.pop(index)
        last_artist = song.sort_name
        spread.append(song)

    return spread


def pick_similar(songs, file_path, heard=(), num_songs=NUM_SONGS):
    """The paths of songs like this one, that aren't among the ones heard: first those of its genre and, if they are
    few, those of its family (the drum and bass after the jungle). None for a song that isn't in the collection, or
    whose genre says nothing of how it sounds."""

    song = next((song for song in songs if song.file_path == file_path), None)

    if song is None or not song.genre or is_vague_genre(song.genre):
        return ()

    genre, family = fold(song.genre)[0], get_family(song.genre)
    heard = {file_path, *heard}
    same_genre, same_family = [], []

    for other in songs:
        if other.file_path in heard or not other.genre:
            continue

        if fold(other.genre)[0] == genre:
            same_genre.append(other)

        elif family is not None and get_family(other.genre) == family:
            same_family.append(other)

    random.shuffle(same_genre)
    random.shuffle(same_family)
    picked = [*same_genre, *same_family][:num_songs]
    num_same = min(len(same_genre), num_songs)
    return tuple(song.file_path for song in _spread_artists(picked[:num_same]) + _spread_artists(picked[num_same:]))
