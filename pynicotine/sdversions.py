# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Versions of a song: "One Day (Original Mix)" isn't "One Day (Someone Remix)".

A version is written in brackets or after the title ("One Day - Someone Remix"). A name without any is taken as the
original, which is how most people name it."""

import re
import unicodedata

_NOT_WORD = re.compile(r"[\W_]+")
_BRACKETS = re.compile(r"[\(\[\{]([^\)\]\}]*)[\)\]\}]")
_DASH = re.compile(r"\s*[-–—]+\s*")
_FEATURING = re.compile(r"^(?:feat|ft|featuring|with|prod)\b", re.IGNORECASE)
_PLAIN_ORIGINAL = re.compile(r"[\s_]+(?:[-–—][\s_]*)?(original[\s_]+(?:mix|version))[\s_]*$", re.IGNORECASE)

ORIGINAL = "original"

# Another recording, or someone else's work on it: never what you asked for, unless you ask for it
OTHER_VERSIONS = frozenset((
    "acapella", "acappella", "acoustic", "bootleg", "cover", "covered", "demo", "directo", "dub", "flip",
    "instrumental", "karaoke", "live", "mashup", "medley", "megamix", "mixed", "nightcore", "refix", "rehearsal",
    "remake", "remix", "remixes", "reprise", "rework", "slowed", "tribute", "unplugged", "vip", "vivo"))

# Only in brackets: "Song (BBC Session)". Elsewhere they're words of a title like any other
_OTHER_IN_BRACKETS = frozenset(("orchestral", "piano", "preview", "sample", "session", "sessions", "snippet", "stems"))

_PARTS = frozenset(("part", "parts", "pt", "pts"))

# The same song, cut shorter or longer. Fine if you didn't ask for a version, but not if you asked for the original
CUTS = frozenset((
    "club", "edit", "extended", "inch", "long", "main", "radio", "short", "single", "video", "vocal"))

# They say nothing about which version it is
_NEUTRAL = frozenset((
    "a", "album", "and", "audio", "bonus", "by", "clean", "deluxe", "digital", "edition", "explicit", "full", "hd",
    "hq", "in", "lyric", "lyrics", "mix", "mono", "music", "of", "oficial", "official", "original", "remaster",
    "remastered", "s", "stereo", "the", "track", "version", "vs"))

_MARKERS = OTHER_VERSIONS | CUTS | {"mix", "original", "version"}
_SYNONYMS = {"acappella": "acapella", "instr": "instrumental", "remixed": "remix", "rmx": "remix"}


def _words(text):

    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return frozenset(_SYNONYMS.get(word, word) for word in _NOT_WORD.split(text) if word)


def _bracket_versions(name):
    """The words of each version in brackets. Not "(feat. Someone)", "(1970)" or "[FLAC]"."""

    versions = []

    for text in _BRACKETS.findall(name):
        words = _words(text)

        if words & (_MARKERS | _OTHER_IN_BRACKETS) and not _FEATURING.match(text.strip()):
            versions.append(words)

    return versions


def split_version(title):
    """"One Day (Original Mix)" and "One Day Original Mix" as ("One Day", "Original Mix")."""

    versions = [text.strip() for text in _BRACKETS.findall(title)
                if _words(text) & _MARKERS and not _FEATURING.match(text.strip())]

    if versions:
        return " ".join(_BRACKETS.sub(" ", title).split()), " ".join(versions)

    match = _PLAIN_ORIGINAL.search(title)

    if match and match.start():
        return title[:match.start()].strip(), match.group(1)

    return title, ""


def is_original(version):
    """"Original", "Original Mix": the version most people don't write in the name."""
    return ORIGINAL in _words(version) and not _words(version) - _NEUTRAL


def distinctive_words(version):
    """What tells a version apart in a search: "Someone Remix" is "Someone Remix", "Original Mix" is nothing."""

    if not _words(version) - _NEUTRAL:
        return ""

    return version


def _name_versions(name, title, artist, folder_words):
    """Every version a file name says, in brackets or after a dash. Not the words of its album ("Live Through This")."""

    versions = _bracket_versions(name)
    known_words = _words(title) | _words(artist)

    for part in _DASH.split(_BRACKETS.sub(" ", name)):
        words = _words(part)
        words_left = words - known_words

        if words <= folder_words and not _words(title) <= words:
            continue

        # "One Day Someone Remix": only the part with the title, or one that is nothing else than a version
        if words_left & _MARKERS:
            versions.append(words_left)

    return versions


def version_matches(name, artist, title, folder_words=frozenset()):
    """If a file name (without extension) is the version a title asks for. folder_words: those of its folders."""

    base_title, version = split_version(title)
    wanted = _words(version)
    want_original = is_original(version)
    distinctive = wanted - _NEUTRAL

    if distinctive and not distinctive <= _words(name):
        return False

    if not version:
        # "One Day Someone Remix", written without brackets: the title already asks for all its words
        # ("Live Forever" isn't a version)
        last_word = _words(base_title.rpartition(" ")[2]) if " " in base_title else frozenset()
        wanted = _words(base_title) if last_word & (_MARKERS - {"live"}) else frozenset()

    for words in _name_versions(name, base_title, artist, folder_words):
        others = {word for word in words if not word.isdigit()} - _NEUTRAL

        if want_original:
            if ORIGINAL in words:
                # "Someone - One Day Original Mix": a name there isn't a remixer
                others &= OTHER_VERSIONS | CUTS | _OTHER_IN_BRACKETS

        else:
            others -= wanted | CUTS | _words(artist)

            if distinctive:
                others -= {"remix"}

        if others:
            return False

    return True


def says_version(name, title):
    """If a name says the version itself, instead of us guessing it."""

    version = _words(split_version(title)[1])
    return bool(version) and version <= _words(name)


def keep_version(name, clean_name):
    """clean_name (without brackets) with what tells it apart in that name: "One Day (Someone Remix)", "One Day (Part
    2)"."""

    versions = [text.strip() for text in _BRACKETS.findall(name)
                if _words(text) & (_MARKERS | _OTHER_IN_BRACKETS | _PARTS) and not _FEATURING.match(text.strip())]
    return " ".join([clean_name] + [f"({version})" for version in versions if not is_original(version)])
