# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Switch source: who else has the same album folder, with every file you still need, in the same quality or better.
Only finds and sorts: changing the source is always the user's choice. Without GTK, so it can be tested on its
own."""

import re

from pynicotine.sdfind import fold_text
from pynicotine.sdgc import let_others_go

LOSSLESS_EXTENSIONS = {"flac", "wav", "aif", "aiff", "ape", "wv", "alac"}
_NOT_WORD = re.compile(r"[\W_]+")
_BRACKETS = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")


def split_path(virtual_path):
    """"@@abc\\Music\\Album\\01 - Song.flac" → ("@@abc\\Music\\Album", "01 - Song", "flac")."""

    folder_path, _separator, basename = virtual_path.replace("/", "\\").rpartition("\\")
    name, dot, extension = basename.rpartition(".")

    if not dot:
        name, extension = basename, ""

    return folder_path, name, extension.lower()


def title_words(name):
    """The words of a track name without its number: "01. Angel" and "Massive Attack - 01 - Angel" both have
    "angel" (and the second also the artist), so the shorter one is found in the longer one."""

    return frozenset(word for word in _NOT_WORD.split(name.lower()) if word and not word.isdigit())


def search_term_for(folder_path):
    """The words to search for an album: its artist, when the folders say it, and its name. Without the year, the disc
    and what's in brackets ("[FLAC]"), nor a folder that only says how someone keeps their music ("Lossless"): other
    people don't have them, and would never answer."""

    from pynicotine.sdtastes import LEADING_YEAR_PATTERN  # pylint: disable=import-outside-toplevel
    from pynicotine.sdtitles import split_album_folder  # pylint: disable=import-outside-toplevel

    artist, album, _disc = split_album_folder(folder_path.replace("/", "\\"))
    words = []

    for part in (artist or "", album):
        part = LEADING_YEAR_PATTERN.sub("", part).strip() or part

        for word in _NOT_WORD.split(_BRACKETS.sub(" ", part)):
            if len(word) > 1 and word.lower() not in (existing.lower() for existing in words):
                words.append(word)

    return " ".join(words)


def is_same_or_better(wanted_extension, wanted_attributes, extension, attributes):
    """FLAC only from FLAC (or other lossless) with at least the same bit depth; an MP3 from a lossless file or
    from a lossy one with at least the same bitrate; anything else only in the same format."""

    if wanted_extension in LOSSLESS_EXTENSIONS:
        if extension not in LOSSLESS_EXTENSIONS:
            return False

        wanted_depth = getattr(wanted_attributes, "bit_depth", None) or 0
        depth = getattr(attributes, "bit_depth", None) or 0
        return not wanted_depth or not depth or depth >= wanted_depth

    if extension in LOSSLESS_EXTENSIONS:
        return wanted_extension in {"mp3", "ogg", "m4a", "aac", "opus", "wma", "mpc"}

    if extension != wanted_extension:
        return False

    wanted_bitrate = getattr(wanted_attributes, "bitrate", None) or 0
    bitrate = getattr(attributes, "bitrate", None) or 0
    return not wanted_bitrate or not bitrate or bitrate >= wanted_bitrate


def match_folder(wanted, files):
    """wanted: [(name, extension, attributes)]; files: [(virtual_path, size, attributes)] of one folder.
    Returns {index of wanted: (virtual_path, size, attributes)} with a different file for each one, or None if
    any file is missing."""

    used = set()
    found = {}
    candidates = [(virtual_path, size, attributes, *split_path(virtual_path)[1:]) for virtual_path, size, attributes
                  in files]

    for index, (name, extension, attributes) in enumerate(wanted):
        words = title_words(name)

        if not words:
            return None

        for virtual_path, size, file_attributes, file_name, file_extension in candidates:
            if virtual_path in used or not words <= title_words(file_name):
                continue

            if not is_same_or_better(extension, attributes, file_extension, file_attributes):
                continue

            used.add(virtual_path)
            found[index] = (virtual_path, size, file_attributes)
            break
        else:
            return None

    return found


def find_sources(wanted, responses, exclude_users=()):
    """responses: [(username, has_free_slot, queue_length, speed, [(virtual_path, size, attributes)])].
    Returns one entry per user and folder that has every wanted file, sorted by who gives it to you first:
    a free slot, then the shortest queue, then the fastest."""

    sources = {}

    for username, has_free_slot, queue_length, speed, files in responses:
        if username in exclude_users:
            continue

        folders = {}

        for virtual_path, size, attributes in files:
            folders.setdefault(split_path(virtual_path)[0], []).append((virtual_path, size, attributes))

        for folder_path, folder_files in folders.items():
            found = match_folder(wanted, folder_files)

            if found is None:
                continue

            sources[(username, folder_path)] = {
                "username": username, "folder_path": folder_path, "files": found, "has_free_slot": has_free_slot,
                "queue_length": queue_length or 0, "speed": speed or 0
            }

    return sorted(sources.values(), key=lambda source: (
        not source["has_free_slot"], source["queue_length"], -source["speed"], source["username"].lower()))


# The same album from several users, in one row of the search #

AUDIO_EXTENSIONS = LOSSLESS_EXTENSIONS | {"mp3", "ogg", "oga", "m4a", "aac", "opus", "wma", "mpc"}


def is_audio_path(virtual_path):
    return split_path(virtual_path)[2] in AUDIO_EXTENSIONS


def _folder_words(name):
    """Without accents: many people leave them out ("Racine carree")."""
    return " ".join(word for word in _NOT_WORD.split(fold_text(name)) if word)


_YEAR = r"(?:19|20)\d\d"
# Where people write the year of a record: "[2004] Album" and "Album (2004)"; "2004 - Album"; "Album - 2004";
# "Artist - 2004 - Album". A number anywhere else is part of the name
_YEAR_PATTERNS = tuple(re.compile(pattern) for pattern in (
    rf"[(\[{{]\s*({_YEAR})\s*[)\]}}]",
    rf"^[\W_]*({_YEAR})(?=[\W_])",
    rf"(?<=[\W_])({_YEAR})[\W_]*$",
    rf"(?<=[-–—])[\s_]*({_YEAR})[\s_]*(?=[-–—])"
))
_VARIOUS = r"(?:various(?:[\s_]+artists?)?|varios(?:[\s_]+artistas)?|diversos(?:[\s_]+artistes)?)"
# "VA - Album", "V.A. Album", "[VA] Album", "Various Artists - Album", "Album (VA)". "Various" alone needs a dash or
# brackets, since names start with it too ("Various Positions"), and VA is in capitals or has them too
_VARIOUS_PATTERNS = tuple(re.compile(pattern) for pattern in (
    rf"^[\W_]*(?:(?i:v\.?\s?a\.?|{_VARIOUS})[\s_]*[-–—)\]}}]|(?:VA|V\.\s?A\.?)(?=[\s_])"
    r"|(?i:various[\s_]+artists)(?=[\s_]))",
    rf"(?i:[-–—(\[{{][\s_]*(?:v\.?\s?a\.?|{_VARIOUS}))[\W_]*$"
))


def _split_album_name(name):
    """(words of the name, year or ""), without the year and without "VA", which each person writes their own way.
    They stay when there's nothing else in the name ("1984")."""

    year = ""

    for pattern in _YEAR_PATTERNS:
        match = pattern.search(name)

        if match is None:
            continue

        # The dash keeps apart what was on each side ("VA (2004) Album")
        without_year = f"{name[:match.start()]} - {name[match.end():]}"

        if _folder_words(without_year):
            name, year = without_year, match.group(1)

        break

    for pattern in _VARIOUS_PATTERNS:
        without_various = pattern.sub(" ", name, count=1)

        if _folder_words(without_various):
            name = without_various

    return _folder_words(name), year


# In brackets, what isn't the name of the record. The first ones say nothing to anyone ("(db17ce16-…, 2019)",
# "[Album]"); the others tell one copy from another: country, format and catalogue number
_NAMELESS_TAG = re.compile(
    rf"[(\[{{]\s*(?:[0-9a-f]{{8}}(?:-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}}(?:\s*,\s*(?P<year>{_YEAR}))?|album)\s*[)\]}}]",
    re.IGNORECASE)
_COPY_TAG = re.compile(
    r"[(\[{]\s*(?:[A-Z]{2}|[A-Z]{2,}[\s-]?\d{2,}[A-Z]*|"
    r"(?i:\d*\s?cds?|web|vinyl|\d*\s?lps?|sacd|dvd|flac|mp3|lossless|v0|\d{3}(?:\s?kbps)?|"
    r"(?:16|24)(?:\s?bits?)?(?:[\s-]*\d{2,3}(?:[.,]\d)?(?:\s?khz)?)?))\s*[)\]}]")


def split_record_name(name, artist=None):
    """("Asymmetry", "2013") from "Karnivool - Asymmetry (2013)", "2013 - Asymmetry" or "[2013] Asymmetry": the name of
    the record as it's written, without its artist, and its year or ""."""

    title = _NAMELESS_TAG.sub(lambda match: f"({match['year']})" if match["year"] else " ", name)
    year = ""

    for pattern in _YEAR_PATTERNS:
        match = pattern.search(title)

        if match is None:
            continue

        before, after = title[:match.start()].rstrip(), title[match.end():].lstrip()

        if _folder_words(before + after):
            has_dash = before.endswith(("-", "–", "—")) and after.startswith(("-", "–", "—"))
            before, after = before.rstrip(" -–—_"), after.lstrip(" -–—_.")
            title, year = (" - " if has_dash else " ").join(part for part in (before, after) if part), match.group(1)

        break

    title = " ".join(title.split())

    if artist:
        start, dash, rest = title.partition(" - ")

        if dash and _folder_words(start) == _folder_words(artist) and _folder_words(rest):
            title = rest.strip()

    return (title, year) if _folder_words(title) else (name, "")


def get_plain_title(title):
    """"Asymmetry" from "Asymmetry (AU) [FLAC]": without what only tells one copy from another."""

    plain = " ".join(_COPY_TAG.sub(" ", title).split())
    return plain if _folder_words(plain) else title


def group_copies(records):
    """Which folders of the same person are copies of one record. records: [(name of the folder, its disc or "", artist
    or None)]. Returns, for each one, (artist, title, year, key): the same key for the copies of a record, None for a
    folder that stays on its own.

    People keep a record as "Artist - Album (2013)", "2013 - Album" and "Album (2013) (AU) (CD)". A folder without
    artist gets the one of another folder with the same name and year, and one without year, the only year there is for
    that artist and name. Without an artist and a year, the same name isn't enough ("Greatest Hits")."""

    from pynicotine.sdcollection import is_confusing_folder_name  # pylint: disable=import-outside-toplevel

    found = []
    artists = {}  # (words, year): {artist in words: artist}
    years = {}    # (artist in words, words): years

    for name, disc, artist in records:
        let_others_go()
        title, year = split_record_name(name, artist)
        words = _folder_words(_COPY_TAG.sub(" ", title)) or _folder_words(title)

        if is_confusing_folder_name(name):
            words = ""

        found.append((artist, title, year, words, _folder_words(disc)))

        if words and artist and year:
            artists.setdefault((words, year), {}).setdefault(_folder_words(artist), artist)

    for index, (artist, title, year, words, disc) in enumerate(found):
        known = artists.get((words, year)) if words and year and not artist else None

        if known and len(known) == 1:
            artist = next(iter(known.values()))
            found[index] = (artist, title, year, words, disc)

        if year:
            years.setdefault((_folder_words(artist or ""), words), set()).add(year)

    results = []

    for artist, title, year, words, disc in found:
        let_others_go()
        artist_words = _folder_words(artist or "")
        known_years = years.get((artist_words, words), ())
        key_year = year or (next(iter(known_years)) if len(known_years) == 1 else "")
        key = (artist_words, words, key_year, disc) if words and (artist_words or key_year) else None
        results.append((artist, title, year, key))

    return results


def get_record_key(copies_key):
    """The record of a key of group_copies, whatever its year, or None when its name doesn't say which one it is: a
    folder named only after its artist holds loose songs, and so does theirs with the same name."""

    artist, title, _year, disc = copies_key or ("", "", "", "")
    return (artist, title, disc) if artist and title and artist != title else None


def count_own_records(folders):
    """{key of the record (get_record_key): how many songs you have of it}. folders: [(album, artist or None, songs)],
    with "The Wall · CD1" for a disc."""

    from pynicotine.sdcollection import DISC_FOLDER_PATTERN  # pylint: disable=import-outside-toplevel

    records = {}
    names = []

    for album, artist, _num_songs in folders:
        name, _separator, disc = album.rpartition(" · ")
        names.append((name, disc, artist) if name and DISC_FOLDER_PATTERN.match(disc) else (album, "", artist))

    for (_album, _artist, num_songs), (_name, _title, _year, copies_key) in zip(folders, group_copies(names)):
        if (record := get_record_key(copies_key)) is not None:
            records[record] = max(records.get(record, 0), num_songs)

    return records


def album_group_key(folder_path, num_tracks):
    """What says that two folders of different users are the same album: (the album folder's name, cleaned: case,
    punctuation, spaces, the year and "VA" don't count; its number of tracks; the year, or "" if it doesn't say).
    A different edition ("Legacy Edition") has a different name or number of tracks, so it stays apart, and so does
    another year (AlbumKeys). Disc folders ("CD1") go with their album's name; names that say nothing ("New
    folder", "01") are never put together. None when it can't be grouped."""

    from pynicotine.sdcollection import DISC_FOLDER_PATTERN  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollection import is_confusing_folder_name  # pylint: disable=import-outside-toplevel

    parts = [part for part in folder_path.replace("/", "\\").split("\\") if part and not part.startswith("@@")]

    if not parts or num_tracks < 1:
        return None

    name = parts[-1]
    disc = ""

    if DISC_FOLDER_PATTERN.match(name):
        if len(parts) < 2 or is_confusing_folder_name(parts[-2]):
            return None

        name, disc = parts[-2], name

    elif is_confusing_folder_name(name):
        return None

    words, year = _split_album_name(name)

    if not words:
        return None

    return f"{words}\\{_folder_words(disc)}" if disc else words, num_tracks, year


class AlbumKeys:
    """The album each folder of a search goes to. Folders that don't say the year go with the first year seen for
    that name; a second year is another record."""

    def __init__(self):
        self._first_years = {}

    def get(self, folder_path, num_tracks):
        """(name, number of tracks, year when it's another record of the same name), or None."""

        key = album_group_key(folder_path, num_tracks)

        if key is None:
            return None

        words, num_tracks, year = key

        if not year or self._first_years.setdefault((words, num_tracks), year) == year:
            return words, num_tracks, ""

        return key

    def clear(self):
        self._first_years.clear()


def album_group_title(folder_path):
    """"Miles Davis — Kind of Blue (1959)" from "…\\Miles Davis - Kind of Blue (1959)", and "Album · CD1"."""

    from pynicotine.sdcollection import DISC_FOLDER_PATTERN  # pylint: disable=import-outside-toplevel

    parts = [part for part in folder_path.replace("/", "\\").split("\\") if part and not part.startswith("@@")]

    if not parts:
        return folder_path

    name = parts[-1]
    disc = None

    if DISC_FOLDER_PATTERN.match(name) and len(parts) >= 2:
        disc, name = name, parts[-2]

    title = name.replace(" - ", " — ", 1)
    return f"{title} · {disc}" if disc else title


def quality_rank(extension, attributes):
    """Higher is better: lossless before lossy, then more bits, then a higher bitrate."""

    is_lossless = extension in LOSSLESS_EXTENSIONS
    return (is_lossless, (getattr(attributes, "bit_depth", None) or 0) if is_lossless else 0,
            (getattr(attributes, "sample_rate", None) or 0) if is_lossless else 0,
            0 if is_lossless else (getattr(attributes, "bitrate", None) or 0))
