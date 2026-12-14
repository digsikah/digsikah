# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""«Switch source» (D-592): who else has the same album folder, with every file you still need, in the same
quality or better. Only finds and sorts: changing the source is always the user's choice (D-082). Without GTK,
so it can be tested on its own."""

import re

LOSSLESS_EXTENSIONS = {"flac", "wav", "aif", "aiff", "ape", "wv", "alac"}
_NOT_WORD = re.compile(r"[\W_]+")
_BRACKETS = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")


def split_path(virtual_path):
    """«@@abc\\Music\\Album\\01 - Song.flac» → («@@abc\\Music\\Album», «01 - Song», «flac»)."""

    folder_path, _separator, basename = virtual_path.replace("/", "\\").rpartition("\\")
    name, dot, extension = basename.rpartition(".")

    if not dot:
        name, extension = basename, ""

    return folder_path, name, extension.lower()


def title_words(name):
    """The words of a track name without its number: «01. Angel» and «Massive Attack - 01 - Angel» both have
    «angel» (and the second also the artist), so the shorter one is found in the longer one."""

    return frozenset(word for word in _NOT_WORD.split(name.lower()) if word and not word.isdigit())


def search_term_for(folder_path):
    """The words to search for an album: the last two folders («Artist» and «Album»), without what's in
    brackets («(1998)», «[FLAC]»), which other people often leave out."""

    parts = [part for part in folder_path.replace("/", "\\").split("\\") if part and not part.startswith("@@")]
    words = []

    for part in parts[-2:]:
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


# The same album from several users, in one row of the search (D-593) #

AUDIO_EXTENSIONS = LOSSLESS_EXTENSIONS | {"mp3", "ogg", "oga", "m4a", "aac", "opus", "wma", "mpc"}


def is_audio_path(virtual_path):
    return split_path(virtual_path)[2] in AUDIO_EXTENSIONS


def _folder_words(name):
    return " ".join(word for word in _NOT_WORD.split(name.lower()) if word)


def album_group_key(folder_path, num_tracks):
    """The key that puts the same album from different users together: the album folder's name, cleaned (case,
    punctuation and spaces don't count), and its number of tracks. A different edition («Legacy Edition») has a
    different name or number of tracks, so it stays apart. Disc folders («CD1») go with their album's name;
    names that say nothing («New folder», «01») are never put together. None when it can't be grouped."""

    from pynicotine.sdcollection import DISC_FOLDER_PATTERN  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollection import is_confusing_folder_name  # pylint: disable=import-outside-toplevel

    parts = [part for part in folder_path.replace("/", "\\").split("\\") if part and not part.startswith("@@")]

    if not parts or num_tracks < 1:
        return None

    name = parts[-1]

    if DISC_FOLDER_PATTERN.match(name):
        if len(parts) < 2 or is_confusing_folder_name(parts[-2]):
            return None

        name = f"{parts[-2]}\\{name}"

    elif is_confusing_folder_name(name):
        return None

    words = _folder_words(name)
    return (words, num_tracks) if words else None


def album_group_title(folder_path):
    """«Miles Davis — Kind of Blue (1959)» from «…\\Miles Davis - Kind of Blue (1959)», and «Album · CD1»."""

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
