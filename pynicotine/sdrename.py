# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Clean up the names of what you download. Off by default.

When it's on, a finished download gets a tidy name from its tags: the album folder follows the folder pattern
({artist}\\{year} - {album}) and each file the file pattern ({track} - {title}). Files without the tags a pattern
needs keep their name, or, with If it has no tags, clean up the original name, lose the junk sharers leave in it
([FLAC], [320], (www...), underscores...). Tags are never written.

Patterns are kept with English tokens; Settings shows them in the language of the program."""

import json
import os
import re

from pynicotine.config import config
from pynicotine.logfacility import log
from pynicotine.utils import clean_file
from pynicotine.utils import encode_path
from pynicotine.utils import truncate_string_byte

DEFAULT_FOLDER_PATTERN = "{artist}\\{year} - {album}"
DEFAULT_FILE_PATTERN = "{track} - {title}"

# The ones offered in Settings; the first is the default. Any other can be typed there
FOLDER_FORMATS = (DEFAULT_FOLDER_PATTERN, "{artist}\\{album}", "{artist} - {album}", "{artist} - {album} ({year})")
FILE_FORMATS = (DEFAULT_FILE_PATTERN, "{track} - {artist} - {title}", "{artist} - {title}")

TOKENS = ("artist", "album", "year", "track", "title", "format", "genre", "user")

# Tokens without which a pattern makes no sense: without them, the original name is kept
FOLDER_NEEDS = ("artist", "album")
FILE_NEEDS = ("title",)

_TOKEN_RE = re.compile(r"\{([^{}]+)\}")

# What a tag that a file doesn't have leaves behind: its brackets, and the separator beside it
_MISSING = "\0"
_MISSING_RES = (
    (re.compile(r"[\[(][\s\0,·_-]*\0[\s\0,·_-]*[\])]"), _MISSING),           # Album (\0)
    (re.compile(r"(?<!\s)\s*+(?:[-·,_]\s*+)?\0(?=\s*+(?:[\])\\/]|$))"), ""),              # Album - \0
    (re.compile(r"\0\s*[-·,_]?\s*"), ""),                                  # \0 - Album
)
_JUNK_RES = (
    re.compile(r"[\[(](?:www\.|https?://)[^\])]*[\])]", re.IGNORECASE),   # (www.musicz.ru)
    re.compile(r"\b(?:www\.|https?://)\S+", re.IGNORECASE),                 # www.musicz.ru
    re.compile(r"\[(?:flac|mp3|aac|m4a|ogg|opus|wav|alac|ape|wv|web|cd|vinyl|lossless|lossy|"
               r"\d{2,4}\s*(?:k|kbps)?|v\d|cbr|vbr|24[\s-]?bit|16[\s-]?bit|hi[\s-]?res|[\d.]+\s*khz)"
               r"(?:[\s/,_-]+[^\]]*)?\]", re.IGNORECASE),                    # [FLAC], [320], [24bit 96kHz]
)


def token_names():
    """English token: the one shown in Settings, in the program's language."""

    return {
        "artist": _("artist"), "album": _("album"), "year": _("year"), "track": _("track"),
        "title": _("title"), "format": _("format"), "genre": _("genre"), "user": _("user")
    }


def to_display(pattern):
    names = token_names()
    return _TOKEN_RE.sub(lambda match: "{" + names.get(match.group(1), match.group(1)) + "}", pattern)


def from_display(pattern):
    """Accepts the tokens in the program's language or in English."""

    internal = {name.casefold(): token for token, name in token_names().items()}
    internal.update({token: token for token in TOKENS})
    return _TOKEN_RE.sub(
        lambda match: "{" + internal.get(match.group(1).strip().casefold(), match.group(1)) + "}", pattern)


def to_words(pattern):
    """A format as it's read in Settings, without braces: "Artist - Album"."""

    names = token_names()
    return _TOKEN_RE.sub(
        lambda match: names[match.group(1)].capitalize() if match.group(1) in names else match.group(0), pattern)


def clean_name(name, username=None):
    """The original name without the usual junk. "03_stereolab-brakhage" › "03 stereolab-brakhage"."""

    for junk_re in _JUNK_RES:
        name = junk_re.sub(" ", name)

    if username and len(username) > 2:
        name = re.sub(re.escape(username), " ", name, flags=re.IGNORECASE)

    name = name.replace("_", " ")
    name = re.sub(r"\(\s*\)|\[\s*\]", " ", name)        # brackets left empty
    name = re.sub(r"\s+", " ", name)
    return name.strip(" -.·")


def read_tags(file_path, username=None):

    values = {"format": os.path.splitext(file_path)[1].lstrip(".").upper(), "user": username or ""}

    try:
        from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

        tag = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=False)

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Names: no tags in %s: %s", (file_path, error))
        return values

    from pynicotine.sdtags import strip_webs  # pylint: disable=import-outside-toplevel

    track = str(tag.track or "").partition("/")[0].strip()

    values.update({
        "artist": strip_webs((tag.albumartist or tag.artist or "").strip()),
        "album": strip_webs((tag.album or "").strip()),
        "year": str(tag.year or "").strip()[:4],
        "track": track.zfill(2) if track.isdigit() else track,
        "title": strip_webs((tag.title or "").strip()),
        "genre": (tag.genre or "").strip()
    })
    return values


def render(pattern, values, needs):
    """The pattern filled in, as a list of path parts, or None if a needed tag is missing."""

    if any(not values.get(token) for token in needs if "{" + token + "}" in pattern):
        return None

    if not any(values.get(token) for token in _TOKEN_RE.findall(pattern)):
        return None

    # A slash inside a tag ("AC/DC") is part of the name, not a folder of its own
    text = _TOKEN_RE.sub(
        lambda match: re.sub(r"[\\/]", "_", str(values.get(match.group(1)) or "").replace(_MISSING, "")) or _MISSING,
        pattern)

    for missing_re, replacement in _MISSING_RES:
        text = missing_re.sub(replacement, text)

    parts = []

    for part in re.split(r"[\\/]", text):
        # "2004 - Album" without a year must not become " - Album"
        part = re.sub(r"\s+", " ", part).strip(" -·")

        if part:
            parts.append(_safe_part(clean_file(part)))

    return parts or None


# Names Windows reserves for devices: a folder "Con" or a file "Aux.mp3" can't be created
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{number}" for number in range(10)),
                     *(f"LPT{number}" for number in range(10))}
# A tag can be very long; a part of a path can't be over 255 bytes
MAX_PART_BYTES = 200


def _safe_part(part):

    part = truncate_string_byte(part, MAX_PART_BYTES).rstrip(". ")

    if part.split(".", 1)[0].rstrip(" ").upper() in _WINDOWS_RESERVED:
        part = "_" + part

    return part


def get_file_name(file_path, values, username=None, pattern=None):
    """The new name of a file (with its extension), or None to keep it. With the saved pattern, if none is given."""

    extension = os.path.splitext(file_path)[1]
    parts = render(pattern or config.sections["souldigger"]["rename_file_pattern"], values, FILE_NEEDS)

    if parts:
        return " - ".join(parts) + extension

    if config.sections["souldigger"]["rename_clean_untagged"]:
        name = clean_name(os.path.splitext(os.path.basename(file_path))[0], username)

        if name:
            return _safe_part(clean_file(name)) + extension

    return None


def get_folder_parts(folder_name, values, username=None, pattern=None):
    """The new album folder, as path parts under the download folder, or None to keep it. With the saved pattern, if
    none is given."""

    parts = render(pattern or config.sections["souldigger"]["rename_folder_pattern"], values, FOLDER_NEEDS)

    if parts:
        return parts

    if config.sections["souldigger"]["rename_clean_untagged"]:
        name = clean_name(folder_name, username)

        if name:
            return [_safe_part(clean_file(name))]

    return None


def is_enabled():
    return bool(config.sections["souldigger"].get("rename_enabled"))


# Where each renamed download went, so that Transfers can still open and play it #

def _get_map_path():
    return os.path.join(config.data_folder_path, "renamed-downloads.json")


_cache = {}


def load_map():

    if "map" in _cache:
        return _cache["map"]

    try:
        with open(encode_path(_get_map_path()), encoding="utf-8") as file_handle:
            renamed_map = json.load(file_handle)

    except (OSError, ValueError):
        renamed_map = {}

    _cache["map"] = renamed_map if isinstance(renamed_map, dict) else {}
    return _cache["map"]


def remember(username, virtual_path, file_path):

    renamed_map = load_map()
    key = f"{username}|{virtual_path}"
    renamed_map.pop(key, None)
    renamed_map[key] = file_path

    if len(renamed_map) > 20000:
        # The oldest ones go first: dicts keep their order
        for old_key in list(renamed_map)[:len(renamed_map) - 20000]:
            del renamed_map[old_key]

    try:
        with open(encode_path(_get_map_path()), "w", encoding="utf-8") as file_handle:
            json.dump(renamed_map, file_handle, ensure_ascii=False)

    except OSError as error:
        log.add_debug("Names: can't save where %s went: %s", (virtual_path, error))


def find(username, virtual_path):
    """Where a renamed download is now, if it's still there."""

    file_path = load_map().get(f"{username}|{virtual_path}")

    if file_path and os.path.isfile(encode_path(file_path)):
        return file_path

    return None
