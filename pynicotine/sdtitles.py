# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""How a record and a song are called on screen, "Artist — Album" and "Artist — Title", and where the artist comes from:
the tags of the files or, without them, the names of the folders. An artist that isn't known is never made up."""

import re

from collections import Counter

from pynicotine.sdcollection import DISC_FORMATS
from pynicotine.sdsongs import get_song_title
from pynicotine.sdtastes import LEADING_YEAR_PATTERN
from pynicotine.sdtastes import guess_library_artists
from pynicotine.sdtastes import is_artist_name

# A folder that only says which disc of a record it is: "CD2", "Disc 1", "Disk 3", "CD 01", "Vol. 2", "Part 1",
# "Side A", "12 Vinyl 01"
DISC_FOLDER_PATTERN = re.compile(
    rf"^\s*+[\[(]?\s*+({DISC_FORMATS}|disc|disk|disco|disque|vol(ume)?|part|side|lp|ep)\s*+\.?\s*+[-_]?\s*+"
    r"([0-9]{1,3}|[a-d]|[ivx]{1,4})\s*+[\])]?\s*+$",
    re.IGNORECASE)


def split_disc_folder(folder_path):
    """"music\\The Wall\\CD2" → (["music", "The Wall"], "CD2"): "CD2" alone doesn't say which record it is."""

    parts = [part for part in folder_path.split("\\") if part]
    disc = parts.pop() if len(parts) >= 2 and DISC_FOLDER_PATTERN.match(parts[-1]) else None
    return parts, disc


def join_album_title(artist, album, disc=None):
    """"Artist — Album · CD2", without the year in front of the album or of the artist."""

    album = LEADING_YEAR_PATTERN.sub("", album).strip() or album
    title = f"{LEADING_YEAR_PATTERN.sub('', artist).strip()} — {album}" if artist else album
    return f"{title} · {disc}" if disc else title


def split_album_folder(folder_path):
    """(artist or None, album, disc or None), from the names of the folders."""

    parts, disc = split_disc_folder(folder_path)
    album = parts[-1] if parts else folder_path

    if " - " in album and is_artist_name(album.partition(" - ")[0]):
        # "Artist - Album" in the folder's own name
        artist, _separator, album = album.partition(" - ")
        return artist, album, disc

    if len(parts) >= 2 and not parts[-2].startswith("@@") and is_artist_name(parts[-2]):
        # The folder above, if it can be an artist: never "1. EURODANCE" or "V.A"
        return parts[-2], album, disc

    return None, album, disc


def _is_same_artist(name, artist):
    """"Beatles" and "The Beatles", "AC_DC" and "AC/DC"."""

    def clean(text):
        return re.sub(r"^the\s+|[\W_]", "", text.casefold())

    return bool(clean(name)) and clean(name) == clean(artist)


def _without_artist(name, artist):
    """"Maldonados - Lo Ves" → "Lo Ves", next to its artist."""

    first, separator, rest = name.partition(" - ")
    first = LEADING_YEAR_PATTERN.sub("", first).strip()
    return rest.strip() if separator and rest.strip() and _is_same_artist(first, artist) else name


def read_folder_artist(file_path):
    """The album artist (or the artist) in the tags of a file; "" for compilations (then the folder name isn't
    used either: "[2020] VA" isn't an artist); None when the file has no artist tags or can't be read."""

    for value in _read_artists(file_path):
        if is_artist_name(value):
            return value

        if value:
            # "Various Artists" as album artist: the track artist would only give one of many
            return ""

    return None


def _read_artists(file_path):
    """(album artist, artist) in the tags of a file."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel
    from pynicotine.utils import encode_path  # pylint: disable=import-outside-toplevel

    try:
        tag = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=False)

    except Exception:  # pylint: disable=broad-except
        return "", ""

    return (tag.albumartist or "").strip(), (tag.artist or "").strip()


def get_folder_artist(folder_path, file_paths=()):
    """The artist of a folder of another user, or None. file_paths: its songs on the disk. Their tags come first: the
    artist of more than half of them. The names of the folders only count when no song has tags."""

    artists = [artist for artist in map(read_folder_artist, file_paths) if artist is not None]

    if artists:
        artist, num_songs = Counter(artists).most_common(1)[0]
        return artist if artist and num_songs * 2 > len(artists) else None

    parts, _disc = split_disc_folder(folder_path)
    folder_path = "\\".join(parts)
    return guess_library_artists([folder_path])[folder_path]


def split_folder_title(folder_path, file_paths=(), folder_name=None):
    """("Maldonados", "Primeres entremaliadures") from "music\\Maldonados\\2013 - Primeres entremaliadures". When the
    artist isn't known, "" and folder_name (the name of the folder itself, if not given)."""

    parts, disc = split_disc_folder(folder_path)

    if not parts:
        return "", folder_name or folder_path

    if disc and len(parts) <= (2 if parts[0].startswith("@@") else 1):
        # "music\\Vol. 1": the folder they share isn't the name of a record
        parts.append(disc)
        disc = None

    artist = get_folder_artist(folder_path, file_paths)

    if artist:
        return artist, join_album_title("", _without_artist(parts[-1], artist), disc)

    if disc:
        return "", f"{parts[-1]} · {disc}"

    return "", folder_name or parts[-1]


def get_folder_title(folder_path, file_paths=(), folder_name=None):
    """"Maldonados — Primeres entremaliadures", or only the name of the folder when the artist isn't known."""

    artist, title = split_folder_title(folder_path, file_paths, folder_name)
    return join_album_title(artist, title) if artist else title


def get_full_song_title(virtual_path, file_path=None):
    """"Karnivool — Themata" from the tags of the song or the names of its folders, or only "Themata"."""

    title = get_song_title(virtual_path)
    artist = _read_artists(file_path)[1] if file_path else ""

    if not is_artist_name(artist):
        artist = get_folder_artist(virtual_path.rpartition("\\")[0], [file_path] if file_path else ())

    return f"{artist} — {_without_artist(title, artist)}" if artist else title


def format_artist(artist):
    """Several artists in one tag: "A; B" and "A/ B" as "A, B". "AC/DC" stays."""
    return ", ".join(part.strip() for part in re.split(r";|/(?=\s)|(?<=\s)/", artist or "") if part.strip())
