# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The same artist written in several ways in your tags ("Damian “Jr. Gong” Marley" and "Damian Marley"), shown as one.
Only between names you have, and only when nothing but signs or a nickname in quotes sets them apart. The files aren't
touched. Without GTK."""

import re

from collections import Counter
from typing import NamedTuple

from pynicotine.sdfind import fold

# 'Damian "Jr. Gong" Marley': with a name on both sides, as "Weird Al" Yankovic isn't Yankovic. The apostrophes of
# "Rag'n'Bone Man" aren't quotes
_NICKNAME = re.compile(r"(?<=\w)\s+(?:[\"“”„«][^\"“”„«»]+[\"“”»]|['‘’][^'‘’]+['‘’])\s+(?=\w)")
# "T.H.K" (eurodance) and "THK" (dub) are two, as "M.I.A." and "Mia": their dots count
_ACRONYM = re.compile(r"(?:[^\W\d_]\.){2,}|(?:[^\W\d_]\.)+[^\W\d_]")
_SEPARATOR = re.compile(r"(\s*[,;&/]\s*|\s+[\[(]?(?:feat|ft|featuring|with|vs)\b\.?\s*)", re.IGNORECASE)
# Between equals: in "A feat. B", who is first matters
_AND = re.compile(r"\s*[,;&+]\s*|\s+(?:x|and|y|i|e|et|und|con|amb|avec|mit)\s+", re.IGNORECASE)
_GUEST = re.compile(r"\b(?:feat|ft|featuring|with|vs|versus)\b", re.IGNORECASE)


class ArtistNames(NamedTuple):

    by_key: dict   # what the ways to write a name have in common: the one that is shown
    others: dict   # fold(the one that is shown): the other ways, also with fold()


def _get_key(name):
    """What is the same in "Toots & The Maytals" and "Toots and the Maytals", or in "AC/DC" and "AC-DC"."""

    text = re.sub(r"['’‘`.]", "", fold(name.replace("&", " and "))[0])
    words = re.findall(r"[^\W_]+", text)
    return " ".join(words[1:] if len(words) > 1 and words[0] == "the" else words)


def is_same_artist(name, other_name):
    """Written in any of these ways. A folder can't be called "AC/DC"."""
    return bool(key := _get_key(name)) and key == _get_key(other_name)


def _get_keys(name):
    """(those of the name as it is, the one without its nickname or None)"""

    name = name.strip()
    keys = [key] if (key := _get_key(name)) else []

    if _ACRONYM.fullmatch(name):
        keys = [f"{fold(name)[0].strip('.')}."]

    names = [part_key for part in _AND.split(name) if (part_key := _get_key(part))]

    if len(names) > 1 and not _GUEST.search(name):
        # "Deekline & Ed Solo" and "Ed Solo, Deekline"
        keys.append(" + ".join(sorted(names)))

    short_name = _NICKNAME.sub(" ", name)
    return keys, _get_key(short_name) or None if short_name != name else None


def find_artist_names(tags, preferred=None):
    """The ArtistNames of some tags: {path: FileTags}. The way most songs write it wins, or the one that was already
    shown (preferred: other ArtistNames)."""

    counts = Counter()

    for file_tags in tags.values():
        # Once for each song
        counts.update({name.strip() for name in (file_tags.artist, file_tags.album_artist) if name and name.strip()})

    names_by_key = {}
    nicknames = {}

    for name in counts:
        keys, short_key = _get_keys(name)

        for key in keys:
            names_by_key.setdefault(key, []).append(name)

        if keys and short_key:
            nicknames.setdefault(short_key, {}).setdefault(keys[0], []).append(name)

    for short_key, found in nicknames.items():
        if len(found) == 1:
            # John "A" Smith and John "B" Smith may be two, so neither is John Smith
            names_by_key.setdefault(short_key, []).extend(*found.values())

    groups = {name: {name} for name in counts}

    for names in names_by_key.values():
        for name in names[1:]:
            if groups[name] is not groups[names[0]]:
                groups[names[0]] |= groups[name]

                for other in groups[name]:
                    groups[other] = groups[names[0]]

    by_key = {}
    others = {}

    for group in {id(group): group for group in groups.values()}.values():
        folded = {fold(name)[0] for name in group}

        if len(folded) < 2:
            continue

        # Those that only differ in case or accents count together
        totals = Counter()

        for name in group:
            totals[fold(name)[0]] += counts[name]

        shown = next((known for name in sorted(group) if preferred and (known := _find(name, preferred))), None) \
            or min(group, key=lambda name, totals=totals: (-totals[fold(name)[0]], -counts[name], len(name), name))
        others[fold(shown)[0]] = sorted(folded - {fold(shown)[0]})

        for key, names in names_by_key.items():
            if names[0] in group:
                by_key[key] = shown

    return ArtistNames(by_key, others)


def _find(name, names):
    return next((names.by_key[key] for key in _get_keys(name)[0] if key in names.by_key), None)


def _get_shown(text, names):
    """The text of a tag with each of its artists as they are shown."""

    if not text:
        return text

    if (shown := _find(text, names)) is not None:
        return shown if fold(shown)[0] != fold(text)[0] else text

    parts = _SEPARATOR.split(text)

    if len(parts) > 1:
        # The odd ones are what joins them
        for index in range(0, len(parts), 2):
            shown = _find(parts[index], names)

            if shown is not None and fold(shown)[0] != fold(parts[index])[0]:
                parts[index] = shown

    return "".join(parts)


def apply_artist_names(tags, names=None):
    """{path: FileTags} with one name for each artist. names: the ones of your collection, if they aren't given."""

    names = names or _COLLECTION["names"]

    if not names.by_key:
        return tags

    known = {}

    def get_shown(text):
        if text not in known:
            known[text] = _get_shown(text, names)

        return known[text]

    return {path: file_tags._replace(
        artist=get_shown(file_tags.artist), album_artist=get_shown(file_tags.album_artist)) if file_tags else file_tags
        for path, file_tags in tags.items()}


# The names of your collection, that the rest of the program follows

_COLLECTION = {"names": ArtistNames({}, {})}


def set_collection_names(names):
    if names != _COLLECTION["names"]:
        _COLLECTION["names"] = names


def get_collection_names():
    """Another object when they change."""
    return _COLLECTION["names"]


def get_other_names(artist):
    """The other ways to write an artist, with fold(): what was saved by its name may be under one of them."""
    return _COLLECTION["names"].others.get(fold(artist)[0], [])
