# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2020 Lene Preuss <lene.preuss@gmail.com>
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2007 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-FileCopyrightText: 2001-2003 Alexander Kanavin
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import hashlib
import os
import re
import sys

from collections.abc import Callable, Iterable
from functools import lru_cache
from io import StringIO
from typing import Literal, ParamSpec, TextIO, TypeVar

from pynicotine.sdfind import strip_accents
from pynicotine.sdsafety import is_reserved_name
from pynicotine.sdsafety import strip_bidi_controls

T = TypeVar("T")
P = ParamSpec("P")

# Those in colour by themselves, or any symbol asked for in colour (U+FE0F), with their skin tones, tags and joiners
EMOJI_REGEX = re.compile(
    "(?:\\s*(?:[\U0001F000-\U0001FAFF\u231A\u231B\u23E9-\u23EC\u23F0\u23F3\u25FD\u25FE\u2614\u2615\u2648-\u2653\u267F"
    "\u2693\u26A1\u26AA\u26AB\u26BD\u26BE\u26C4\u26C5\u26CE\u26D4\u26EA\u26F2\u26F3\u26F5\u26FA\u26FD\u2705\u270A\u270B"
    "\u2728\u274C\u274E\u2753-\u2755\u2757\u2764\u2795-\u2797\u27B0\u27BF\u2B1B\u2B1C\u2B50\u2B55]\uFE0F?"
    "|[\u00A9\u00AE\u203C-\u3299]\uFE0F|[0-9#*]\uFE0F?\u20E3)[\u200D\U000E0020-\U000E007F]*)+\\s*")
REPLY_REGEX = re.compile(r'> (.+?): "([^"]*)" (.+)', re.DOTALL)

UINT32_LIMIT = 4294967295
UINT64_LIMIT = 18446744073709551615
# "4,1 MB" and "310 kB/s", as in Windows (still 1024-based)
FILE_SIZE_SUFFIXES = ["B", "kB", "MB", "GB", "TB", "PB", "EB", "ZB", "YB"]
FRENCH_FILE_SIZE_SUFFIXES = {"B": "o", "kB": "ko", "MB": "Mo", "GB": "Go", "TB": "To", "PB": "Po", "EB": "Eo",
                             "ZB": "Zo", "YB": "Yo"}
DECIMAL_COMMA_LANGUAGES = {
    "ca", "cs", "da", "de", "es", "eu", "fi", "fr", "gl", "hu", "it", "lt", "lv", "nb", "nl", "pl", "pt", "ro",
    "ru", "sk", "sl", "sv", "tr", "uk"
}
# "1.332", as Windows; a narrow space that doesn't break the line in French, and a comma in the rest
THOUSANDS_SEPARATORS = {"ca": ".", "de": ".", "es": ".", "eu": ".", "fr": "\u202f", "it": "."}
# "38 %" in most languages
PERCENT_FORMATS = {"en": "%s%%", "eu": "%% %s", "fr": "%s\u202f%%", "it": "%s%%"}
PUNCTUATION = [  # ASCII and Unicode punctuation
    "!", '"', "#", "$", "%", "&", "'", "(", ")", "*", "+", ",", "-", ".", "/", ":", ";",
    "<", "=", ">", "?", "@", "[", "\\", "]", "^", "_", "`", "{", "|", "}", "~",
    "\u00A1", "\u00A7", "\u00AB", "\u00B6", "\u00B7", "\u00BB", "\u00BF", "\u037E", "\u0387",
    "\u055A", "\u055B", "\u055C", "\u055D", "\u055E", "\u055F", "\u0589", "\u058A", "\u05BE",
    "\u05C0", "\u05C3", "\u05C6", "\u05F3", "\u05F4", "\u0609", "\u060A", "\u060C", "\u060D",
    "\u061B", "\u061D", "\u061E", "\u061F", "\u066A", "\u066B", "\u066C", "\u066D", "\u06D4",
    "\u0700", "\u0701", "\u0702", "\u0703", "\u0704", "\u0705", "\u0706", "\u0707", "\u0708",
    "\u0709", "\u070A", "\u070B", "\u070C", "\u070D", "\u07F7", "\u07F8", "\u07F9", "\u0830",
    "\u0831", "\u0832", "\u0833", "\u0834", "\u0835", "\u0836", "\u0837", "\u0838", "\u0839",
    "\u083A", "\u083B", "\u083C", "\u083D", "\u083E", "\u085E", "\u0964", "\u0965", "\u0970",
    "\u09FD", "\u0A76", "\u0AF0", "\u0C77", "\u0C84", "\u0DF4", "\u0E4F", "\u0E5A", "\u0E5B",
    "\u0F04", "\u0F05", "\u0F06", "\u0F07", "\u0F08", "\u0F09", "\u0F0A", "\u0F0B", "\u0F0C",
    "\u0F0D", "\u0F0E", "\u0F0F", "\u0F10", "\u0F11", "\u0F12", "\u0F14", "\u0F3A", "\u0F3B",
    "\u0F3C", "\u0F3D", "\u0F85", "\u0FD0", "\u0FD1", "\u0FD2", "\u0FD3", "\u0FD4", "\u0FD9",
    "\u0FDA", "\u104A", "\u104B", "\u104C", "\u104D", "\u104E", "\u104F", "\u10FB", "\u1360",
    "\u1361", "\u1362", "\u1363", "\u1364", "\u1365", "\u1366", "\u1367", "\u1368", "\u1400",
    "\u166E", "\u169B", "\u169C", "\u16EB", "\u16EC", "\u16ED", "\u1735", "\u1736", "\u17D4",
    "\u17D5", "\u17D6", "\u17D8", "\u17D9", "\u17DA", "\u1800", "\u1801", "\u1802", "\u1803",
    "\u1804", "\u1805", "\u1806", "\u1807", "\u1808", "\u1809", "\u180A", "\u1944", "\u1945",
    "\u1A1E", "\u1A1F", "\u1AA0", "\u1AA1", "\u1AA2", "\u1AA3", "\u1AA4", "\u1AA5", "\u1AA6",
    "\u1AA8", "\u1AA9", "\u1AAA", "\u1AAB", "\u1AAC", "\u1AAD", "\u1B5A", "\u1B5B", "\u1B5C",
    "\u1B5D", "\u1B5E", "\u1B5F", "\u1B60", "\u1B7D", "\u1B7E", "\u1BFC", "\u1BFD", "\u1BFE",
    "\u1BFF", "\u1C3B", "\u1C3C", "\u1C3D", "\u1C3E", "\u1C3F", "\u1C7E", "\u1C7F", "\u1CC0",
    "\u1CC1", "\u1CC2", "\u1CC3", "\u1CC4", "\u1CC5", "\u1CC6", "\u1CC7", "\u1CD3", "\u2010",
    "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2016", "\u2017", "\u2018", "\u2019",
    "\u201A", "\u201B", "\u201C", "\u201D", "\u201E", "\u201F", "\u2020", "\u2021", "\u2022",
    "\u2023", "\u2024", "\u2025", "\u2026", "\u2027", "\u2030", "\u2031", "\u2032", "\u2033",
    "\u2034", "\u2035", "\u2036", "\u2037", "\u2038", "\u2039", "\u203A", "\u203B", "\u203C",
    "\u203D", "\u203E", "\u203F", "\u2040", "\u2041", "\u2042", "\u2043", "\u2045", "\u2046",
    "\u2047", "\u2048", "\u2049", "\u204A", "\u204B", "\u204C", "\u204D", "\u204E", "\u204F",
    "\u2050", "\u2051", "\u2053", "\u2054", "\u2055", "\u2056", "\u2057", "\u2058", "\u2059",
    "\u205A", "\u205B", "\u205C", "\u205D", "\u205E", "\u207D", "\u207E", "\u208D", "\u208E",
    "\u2308", "\u2309", "\u230A", "\u230B", "\u2329", "\u232A", "\u2768", "\u2769", "\u276A",
    "\u276B", "\u276C", "\u276D", "\u276E", "\u276F", "\u2770", "\u2771", "\u2772", "\u2773",
    "\u2774", "\u2775", "\u27C5", "\u27C6", "\u27E6", "\u27E7", "\u27E8", "\u27E9", "\u27EA",
    "\u27EB", "\u27EC", "\u27ED", "\u27EE", "\u27EF", "\u2983", "\u2984", "\u2985", "\u2986",
    "\u2987", "\u2988", "\u2989", "\u298A", "\u298B", "\u298C", "\u298D", "\u298E", "\u298F",
    "\u2990", "\u2991", "\u2992", "\u2993", "\u2994", "\u2995", "\u2996", "\u2997", "\u2998",
    "\u29D8", "\u29D9", "\u29DA", "\u29DB", "\u29FC", "\u29FD", "\u2CF9", "\u2CFA", "\u2CFB",
    "\u2CFC", "\u2CFE", "\u2CFF", "\u2D70", "\u2E00", "\u2E01", "\u2E02", "\u2E03", "\u2E04",
    "\u2E05", "\u2E06", "\u2E07", "\u2E08", "\u2E09", "\u2E0A", "\u2E0B", "\u2E0C", "\u2E0D",
    "\u2E0E", "\u2E0F", "\u2E10", "\u2E11", "\u2E12", "\u2E13", "\u2E14", "\u2E15", "\u2E16",
    "\u2E17", "\u2E18", "\u2E19", "\u2E1A", "\u2E1B", "\u2E1C", "\u2E1D", "\u2E1E", "\u2E1F",
    "\u2E20", "\u2E21", "\u2E22", "\u2E23", "\u2E24", "\u2E25", "\u2E26", "\u2E27", "\u2E28",
    "\u2E29", "\u2E2A", "\u2E2B", "\u2E2C", "\u2E2D", "\u2E2E", "\u2E30", "\u2E31", "\u2E32",
    "\u2E33", "\u2E34", "\u2E35", "\u2E36", "\u2E37", "\u2E38", "\u2E39", "\u2E3A", "\u2E3B",
    "\u2E3C", "\u2E3D", "\u2E3E", "\u2E3F", "\u2E40", "\u2E41", "\u2E42", "\u2E43", "\u2E44",
    "\u2E45", "\u2E46", "\u2E47", "\u2E48", "\u2E49", "\u2E4A", "\u2E4B", "\u2E4C", "\u2E4D",
    "\u2E4E", "\u2E4F", "\u2E52", "\u2E53", "\u2E54", "\u2E55", "\u2E56", "\u2E57", "\u2E58",
    "\u2E59", "\u2E5A", "\u2E5B", "\u2E5C", "\u2E5D", "\u3001", "\u3002", "\u3003", "\u3008",
    "\u3009", "\u300A", "\u300B", "\u300C", "\u300D", "\u300E", "\u300F", "\u3010", "\u3011",
    "\u3014", "\u3015", "\u3016", "\u3017", "\u3018", "\u3019", "\u301A", "\u301B", "\u301C",
    "\u301D", "\u301E", "\u301F", "\u3030", "\u303D", "\u30A0", "\u30FB", "\uA4FE", "\uA4FF",
    "\uA60D", "\uA60E", "\uA60F", "\uA673", "\uA67E", "\uA6F2", "\uA6F3", "\uA6F4", "\uA6F5",
    "\uA6F6", "\uA6F7", "\uA874", "\uA875", "\uA876", "\uA877", "\uA8CE", "\uA8CF", "\uA8F8",
    "\uA8F9", "\uA8FA", "\uA8FC", "\uA92E", "\uA92F", "\uA95F", "\uA9C1", "\uA9C2", "\uA9C3",
    "\uA9C4", "\uA9C5", "\uA9C6", "\uA9C7", "\uA9C8", "\uA9C9", "\uA9CA", "\uA9CB", "\uA9CC",
    "\uA9CD", "\uA9DE", "\uA9DF", "\uAA5C", "\uAA5D", "\uAA5E", "\uAA5F", "\uAADE", "\uAADF",
    "\uAAF0", "\uAAF1", "\uABEB", "\uFD3E", "\uFD3F", "\uFE10", "\uFE11", "\uFE12", "\uFE13",
    "\uFE14", "\uFE15", "\uFE16", "\uFE17", "\uFE18", "\uFE19", "\uFE30", "\uFE31", "\uFE32",
    "\uFE33", "\uFE34", "\uFE35", "\uFE36", "\uFE37", "\uFE38", "\uFE39", "\uFE3A", "\uFE3B",
    "\uFE3C", "\uFE3D", "\uFE3E", "\uFE3F", "\uFE40", "\uFE41", "\uFE42", "\uFE43", "\uFE44",
    "\uFE45", "\uFE46", "\uFE47", "\uFE48", "\uFE49", "\uFE4A", "\uFE4B", "\uFE4C", "\uFE4D",
    "\uFE4E", "\uFE4F", "\uFE50", "\uFE51", "\uFE52", "\uFE54", "\uFE55", "\uFE56", "\uFE57",
    "\uFE58", "\uFE59", "\uFE5A", "\uFE5B", "\uFE5C", "\uFE5D", "\uFE5E", "\uFE5F", "\uFE60",
    "\uFE61", "\uFE62", "\uFE63", "\uFE64", "\uFE65", "\uFE66", "\uFE68", "\uFE6A", "\uFE6B",
    "\uFF01", "\uFF02", "\uFF03", "\uFF05", "\uFF06", "\uFF07", "\uFF08", "\uFF09", "\uFF0A",
    "\uFF0B", "\uFF0C", "\uFF0D", "\uFF0E", "\uFF0F", "\uFF1A", "\uFF1B", "\uFF1C", "\uFF1D",
    "\uFF1E", "\uFF1F", "\uFF20", "\uFF3B", "\uFF3C", "\uFF3D", "\uFF3F", "\uFF5B", "\uFF5C",
    "\uFF5D", "\uFF5E", "\uFF5F", "\uFF60", "\uFF61", "\uFF62", "\uFF63", "\uFF64", "\uFF65",
    "\U00010100", "\U00010101", "\U00010102", "\U0001039F", "\U000103D0", "\U0001056F", "\U00010857",
    "\U0001091F", "\U0001093F", "\U00010A50", "\U00010A51", "\U00010A52", "\U00010A53", "\U00010A54",
    "\U00010A55", "\U00010A56", "\U00010A57", "\U00010A58", "\U00010A7F", "\U00010AF0", "\U00010AF1",
    "\U00010AF2", "\U00010AF3", "\U00010AF4", "\U00010AF5", "\U00010AF6", "\U00010B39", "\U00010B3A",
    "\U00010B3B", "\U00010B3C", "\U00010B3D", "\U00010B3E", "\U00010B3F", "\U00010B99", "\U00010B9A",
    "\U00010B9B", "\U00010B9C", "\U00010EAD", "\U00010F55", "\U00010F56", "\U00010F57", "\U00010F58",
    "\U00010F59", "\U00010F86", "\U00010F87", "\U00010F88", "\U00010F89", "\U00011047", "\U00011048",
    "\U00011049", "\U0001104A", "\U0001104B", "\U0001104C", "\U0001104D", "\U000110BB", "\U000110BC",
    "\U000110BE", "\U000110BF", "\U000110C0", "\U000110C1", "\U00011140", "\U00011141", "\U00011142",
    "\U00011143", "\U00011174", "\U00011175", "\U000111C5", "\U000111C6", "\U000111C7", "\U000111C8",
    "\U000111CD", "\U000111DB", "\U000111DD", "\U000111DE", "\U000111DF", "\U00011238", "\U00011239",
    "\U0001123A", "\U0001123B", "\U0001123C", "\U0001123D", "\U000112A9", "\U0001144B", "\U0001144C",
    "\U0001144D", "\U0001144E", "\U0001144F", "\U0001145A", "\U0001145B", "\U0001145D", "\U000114C6",
    "\U000115C1", "\U000115C2", "\U000115C3", "\U000115C4", "\U000115C5", "\U000115C6", "\U000115C7",
    "\U000115C8", "\U000115C9", "\U000115CA", "\U000115CB", "\U000115CC", "\U000115CD", "\U000115CE",
    "\U000115CF", "\U000115D0", "\U000115D1", "\U000115D2", "\U000115D3", "\U000115D4", "\U000115D5",
    "\U000115D6", "\U000115D7", "\U00011641", "\U00011642", "\U00011643", "\U00011660", "\U00011661",
    "\U00011662", "\U00011663", "\U00011664", "\U00011665", "\U00011666", "\U00011667", "\U00011668",
    "\U00011669", "\U0001166A", "\U0001166B", "\U0001166C", "\U000116B9", "\U0001173C", "\U0001173D",
    "\U0001173E", "\U0001183B", "\U00011944", "\U00011945", "\U00011946", "\U000119E2", "\U00011A3F",
    "\U00011A40", "\U00011A41", "\U00011A42", "\U00011A43", "\U00011A44", "\U00011A45", "\U00011A46",
    "\U00011A9A", "\U00011A9B", "\U00011A9C", "\U00011A9E", "\U00011A9F", "\U00011AA0", "\U00011AA1",
    "\U00011AA2", "\U00011B00", "\U00011B01", "\U00011B02", "\U00011B03", "\U00011B04", "\U00011B05",
    "\U00011B06", "\U00011B07", "\U00011B08", "\U00011B09", "\U00011C41", "\U00011C42", "\U00011C43",
    "\U00011C44", "\U00011C45", "\U00011C70", "\U00011C71", "\U00011EF7", "\U00011EF8", "\U00011F43",
    "\U00011F44", "\U00011F45", "\U00011F46", "\U00011F47", "\U00011F48", "\U00011F49", "\U00011F4A",
    "\U00011F4B", "\U00011F4C", "\U00011F4D", "\U00011F4E", "\U00011F4F", "\U00011FFF", "\U00012470",
    "\U00012471", "\U00012472", "\U00012473", "\U00012474", "\U00012FF1", "\U00012FF2", "\U00016A6E",
    "\U00016A6F", "\U00016AF5", "\U00016B37", "\U00016B38", "\U00016B39", "\U00016B3A", "\U00016B3B",
    "\U00016B44", "\U00016E97", "\U00016E98", "\U00016E99", "\U00016E9A", "\U00016FE2", "\U0001BC9F",
    "\U0001DA87", "\U0001DA88", "\U0001DA89", "\U0001DA8A", "\U0001DA8B", "\U0001E95E", "\U0001E95F"
]
ILLEGALPATHCHARS = [
    # ASCII printable characters
    "?", ":", ">", "<", "|", "*", '"',

    # ASCII control characters
    "\u0000", "\u0001", "\u0002", "\u0003", "\u0004", "\u0005", "\u0006", "\u0007", "\u0008",
    "\u0009", "\u000A", "\u000B", "\u000C", "\u000D", "\u000E", "\u000F", "\u0010", "\u0011",
    "\u0012", "\u0013", "\u0014", "\u0015", "\u0016", "\u0017", "\u0018", "\u0019", "\u001A",
    "\u001B", "\u001C", "\u001D", "\u001E", "\u001F"
]
ILLEGALFILECHARS = ["\\", "/"] + ILLEGALPATHCHARS
LONG_PATH_PREFIX = "\\\\?\\"
REPLACEMENTCHAR = "_"
TRANSLATE_PUNCTUATION = str.maketrans(dict.fromkeys(PUNCTUATION, " "))


def clean_file(part: str) -> str:
    """Sanitizes a file path component."""

    # No characters that hide the real extension ("song[U+202E]3pm.exe" looks like "songexe.mp3")
    part = strip_bidi_controls(part)

    for char in ILLEGALFILECHARS:
        if char in part:
            part = part.replace(char, REPLACEMENTCHAR)

    # Path component can never end with a period or space on Windows machines.
    # Also remove . and .. path traversal components.
    part_stripped = part.lstrip(" ").rstrip(". ")

    if not part_stripped:
        part_stripped = REPLACEMENTCHAR * len(part)

    # No names Windows reserves for devices
    if is_reserved_name(part_stripped):
        part_stripped = REPLACEMENTCHAR + part_stripped

    return part_stripped


def safe_path_join(base_path: str, *parts: str) -> str:
    """Safely joins a path, by removing illegal path characters and path
    traversal components from provided parts."""

    base_path = os.path.abspath(base_path)
    path = os.path.join(base_path, *(clean_file(part) for part in parts if part))

    # Final containment check, just in case.
    if os.path.commonpath([base_path, path]) != base_path:
        path = base_path

    return path


def encode_path(path: str, prefix: bool = True) -> bytes:
    """Converts a file path to bytes for processing by the system.

    On Windows, also prepend prefix to enable extended-length path.
    """

    if sys.platform == "win32" and prefix:
        path = path.replace("/", "\\")

        if path.startswith("\\\\"):
            path = "UNC" + path[1:]

        path = LONG_PATH_PREFIX + path

    return path.encode("utf-8")


def human_duration_approx(seconds: float) -> str:
    """Returns a string for an approximatation of any amount of time in a
    sensible unit of measurement, for use where precision isn't required."""

    seconds = int(seconds)

    if seconds < 120:
        return ngettext("%(num)s second", "%(num)s seconds", seconds) % {"num": seconds}

    minutes = seconds // 60

    if minutes < 60:
        return ngettext("%(num)s minute", "%(num)s minutes", minutes) % {"num": minutes}

    hours = minutes // 60

    # From one day on, in days, like File Explorer, so "47 hours ago" doesn't sit next to "2 days ago" in the same list
    if hours < 24:
        return ngettext("%(num)s hour", "%(num)s hours", hours) % {"num": hours}

    days = hours // 24

    return ngettext("%(num)s day", "%(num)s days", days) % {"num": humanize(days)}


def human_length(seconds: float) -> str:
    """Returns a string for exact ISO 8601 timestamp for track playing length
    when appropriate, approximate length otherwise."""

    # Use approximate length for days
    if seconds >= 86400:
        return human_duration_approx(seconds)

    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)

    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"

    return f"{minutes}:{seconds:02d}"


def _human_speed_or_size(number: int, unit: Literal["B"] | None = None) -> str:

    if unit == "B":
        return humanize(number)

    for index, suffix in enumerate(FILE_SIZE_SUFFIXES):
        if number < 1024:
            if index == 0:
                text = str(int(number))
            elif number > 999:
                text = f"{number:.4g}"
            else:
                # Always three digits, like Windows Explorer ("29,0 MB" next to "14,1 MB", not "29 MB")
                text = f"{number:#.3g}".rstrip(".")

            return f"{text.replace('.', get_decimal_separator())} {get_size_unit(suffix)}"

        number /= 1024

    return str(number)


def get_language() -> str:
    """The two letters of the language of the program. Numbers and dates follow it, and not the region of Windows, so
    that they go with the words around them."""

    language = (os.environ.get("LANGUAGE") or os.environ.get("LC_ALL") or os.environ.get("LANG") or "")
    language = language.split(":", maxsplit=1)[0][:2].lower()

    return language if language.isalpha() else "en"


def get_decimal_separator() -> str:
    return "," if get_language() in DECIMAL_COMMA_LANGUAGES else "."


def get_size_unit(suffix: str) -> str:
    """"MB", or "Mo" in French, as Windows says it."""
    return FRENCH_FILE_SIZE_SUFFIXES[suffix] if get_language() == "fr" else suffix


def human_speed(speed: int) -> str:
    return _human_speed_or_size(speed) + "/s"


def human_size(filesize: int, unit: Literal["B"] | None = None) -> str:
    return _human_speed_or_size(filesize, unit)


def human_speed_limit(kilobytes: int) -> str:
    """"1.000 kB/s": a limit to choose, exactly as it's set."""
    return f"{humanize(kilobytes)} {get_size_unit('kB')}/s"


def human_size_limit(megabytes: int) -> str:
    """"500 MB", "2 GB": a limit to choose, exactly as it's set."""

    if megabytes >= 1024 and not megabytes % 1024:
        return f"{humanize(megabytes // 1024)} {get_size_unit('GB')}"

    return f"{humanize(megabytes)} {get_size_unit('MB')}"


@lru_cache(maxsize=32768)
def natural_sort_key(name: str) -> tuple:
    """Sorts 2. before 10., and É with E, as Windows Explorer does. Kept, as sorting a list asks the same names many
    times."""
    # Not isdigit(): "²" is one too, and int() doesn't take it, nor a number of thousands of digits
    return tuple((0, int(part), "") if part.isdecimal() and len(part) <= 255 else (1, 0, strip_accents(part).casefold())
                 for part in re.split(r"(\d+)", name))


def folder_sort_key(folder_path: str) -> tuple:
    """Sorts shared folders by the name you see, wherever each one is; two called the same, by their path."""
    return natural_sort_key(os.path.basename(folder_path.rstrip(os.sep)) or folder_path), natural_sort_key(folder_path)


def humanize(number: float) -> str:
    """"1.332", with the separators of the language of the program."""

    text = f"{number:,}" if isinstance(number, int) else f"{number:,g}"
    integer, point, decimals = text.partition(".")
    integer = integer.replace(",", THOUSANDS_SEPARATORS.get(get_language(), ","))

    return f"{integer}{get_decimal_separator()}{decimals}" if point else integer


def human_percent(percent: float | str) -> str:
    """"38 %", as each language writes it."""

    text = percent if isinstance(percent, str) else humanize(percent)
    return PERCENT_FORMATS.get(get_language(), "%s %%") % text


def factorize(
    filesize: str, base: int = 1024
) -> tuple[int | None, int | None]:
    """Converts filesize string with a given unit into raw integer size,
    defaults to binary for "k", "m", "g" suffixes (KiB, MiB, GiB)"""

    if not filesize:
        return None, None

    filesize = filesize.lower()

    if filesize.endswith(("b", "o")):  # "Mo" in French
        base = 1000  # Byte suffix detected, prepare to use decimal if necessary
        filesize = filesize[:-1]

    if filesize.endswith("i"):
        base = 1024  # Binary requested, stop using decimal
        filesize = filesize[:-1]

    if filesize.endswith("g"):
        factor = pow(base, 3)
        filesize = filesize[:-1]

    elif filesize.endswith("m"):
        factor = pow(base, 2)
        filesize = filesize[:-1]

    elif filesize.endswith("k"):
        factor = base
        filesize = filesize[:-1]

    else:
        factor = 1

    try:
        return int(float(filesize) * factor), factor
    except ValueError:
        return None, factor


def truncate_string_byte(
    string: str, byte_limit: int, encoding: str = "utf-8", ellipsize: bool = False
) -> str:
    """Truncates a string to fit inside a byte limit."""

    string_bytes = string.encode(encoding)

    if len(string_bytes) <= byte_limit:
        # Nothing to do, return original string
        return string

    if ellipsize:
        ellipsis_char = "…".encode(encoding)
        string_bytes = string_bytes[:max(byte_limit - len(ellipsis_char), 0)].rstrip() + ellipsis_char
    else:
        string_bytes = string_bytes[:byte_limit]

    return string_bytes.decode(encoding, "ignore")


def unescape(string: str) -> str:
    """Removes quotes from the beginning and end of strings, and unescapes
    it."""

    string = string.encode("latin-1", "backslashreplace").decode("unicode-escape")

    try:
        if (string[0] == string[-1]) and string.startswith(("'", '"')):
            return string[1:-1]
    except IndexError:
        pass

    return string


def find_whole_word(word: str, text: str) -> int:
    """Returns start position of a whole word that is not in a subword."""

    if word not in text:
        return -1

    word_boundaries = [" "] + PUNCTUATION
    len_text = len(text)
    len_word = len(word)
    start = after = 0
    whole = False

    while not whole and start > -1:
        start = text.find(word, after)
        after = start + len_word

        whole = ((text[after] if after < len_text else " ") in word_boundaries
                 and (text[start - 1] if start > 0 else " ") in word_boundaries)

    return start if whole else -1


def censor_text(text: str, censored_patterns: Iterable[str], filler: str = "*") -> str:

    for word in censored_patterns:
        word = str(word).strip().lower()
        word_position = find_whole_word(word, text.lower())

        if word_position != -1:
            word_length = len(word)
            text = text[:word_position] + (filler * word_length) + text[word_position + word_length:]

    return text


def replace_text(text: str, replacements: dict[str, str]) -> str:

    for word, replacement in replacements.items():
        word = str(word).strip()
        word_position = find_whole_word(word, text)

        if word_position != -1:
            text = text[:word_position] + replacement + text[word_position + len(word):]

    return text


def quote_message(username: str, message: str, max_length: int = 60) -> str:
    """The start of a reply: > name: "the beginning of what they said". The answer goes after it, in the same line, as
    the server doesn't accept line breaks: the quotation marks tell them apart, here and in other programs."""

    reply = split_reply(message)
    text = " ".join((reply[2] if reply is not None else message).split())
    text = text.replace('"', "'")

    if len(text) > max_length:
        text = text[:max_length - 1].rstrip() + "…"

    return f'> {username}: "{text}"'


def split_reply(message: str) -> tuple[str, str, str] | None:
    """(who, what they said, the answer) of a reply made with quote_message, None if it isn't one."""

    match = REPLY_REGEX.match(message)
    return match.groups() if match is not None else None


def is_only_emoji(message: str) -> bool:
    """A message with emoji and nothing else, apart from spaces."""

    return EMOJI_REGEX.fullmatch(message) is not None


def split_message_lines(message: str, max_lines: int) -> list[str]:
    """A pasted text with line breaks goes out as one message per line, as the server doesn't accept line breaks. The
    quote of a reply (quote_message) stays with the line under it, and what doesn't fit in max_lines goes together
    in the last message."""

    lines = [line.strip() for line in message.replace("\r", "").split("\n") if line.strip()]

    if len(lines) > 1 and lines[0].startswith("> "):
        lines[:2] = [f"{lines[0]}\n{lines[1]}"]

    if len(lines) > max_lines > 0:
        lines[max_lines - 1:] = [" ".join(lines[max_lines - 1:])]

    return lines


def is_room_spam(message: str) -> bool:
    """Drawings made of letters and endless texts in rooms (the limits of Nicotine+'s Spamfilter plugin)."""

    if len(message) >= 200 and len(set(message)) < 10:
        return True

    return len(message) > 400


def execute_command(command: str, replacement: str | None = None, background: bool = True,
                    returnoutput: bool = False, hidden: bool = False, placeholder: str = "$") -> bytes | Literal[True]:
    """Executes a string with commands, with partial support for bash-style
    quoting and pipes.

    The different parts of the command should be separated by spaces, a double
    quotation mark can be used to embed spaces in an argument.
    Pipes can be created using the bar symbol (|).

    If background is false the function will wait for all the launched
    processes to end before returning.

    If hidden is true, any window created by the command will be hidden
    (on Windows).

    If the 'replacement' argument is given, every occurrence of 'placeholder'
    will be replaced by 'replacement'.

    If the command ends with the ampersand symbol background
    will be set to True. This should only be done by the request of the user,
    if you want background to be true set the function argument.

    The only expected error to be thrown is the RuntimeError in case something
    goes wrong while executing the command.

    Example commands:
    * "C:\\Program Files\\WinAmp\\WinAmp.exe" --xforce "--title=My Window Title"
    * mplayer $
    * echo $ | flite -t
    """

    # pylint: disable=consider-using-with

    from subprocess import PIPE, Popen

    # Example command: "C:\Program Files\WinAmp\WinAmp.exe" --xforce "--title=My Title" $ | flite -t
    if returnoutput:
        background = False

    command = command.strip()
    startupinfo = None

    if hidden and sys.platform == "win32":
        from subprocess import STARTF_USESHOWWINDOW, STARTUPINFO
        # Hide console window on Windows
        startupinfo = STARTUPINFO()
        startupinfo.dwFlags |= STARTF_USESHOWWINDOW

    if command.endswith("&"):
        command = command[:-1]
        if returnoutput:
            from pynicotine.logfacility import log
            log.add("Yikes, I was asked to return output but I'm also asked to launch "
                    "the process in the background. returnoutput gets precedent.")
        else:
            background = True

    unparsed = command
    arguments: list[str] = []

    while unparsed.count('"') > 1:

        (pre, argument, post) = unparsed.split('"', 2)
        if pre:
            arguments += pre.rstrip(" ").split(" ")

        arguments.append(argument)
        unparsed = post.lstrip(" ")

    if unparsed:
        arguments += unparsed.split(" ")

    # arguments is now: ['C:\Program Files\WinAmp\WinAmp.exe', '--xforce', '--title=My Title', '$', '|', 'flite', '-t']
    subcommands: list[list[str]] = []
    current: list[str] = []

    for argument in arguments:
        if argument == "|":
            subcommands.append(current)
            current = []
        else:
            current.append(argument)

    subcommands.append(current)

    # subcommands is now: [['C:\Program Files\WinAmp\WinAmp.exe', '--xforce', '--title=My Title', '$'], ['flite', '-t']]
    if replacement:
        for i, _subcommand in enumerate(subcommands):
            subcommands[i] = [x.replace(placeholder, replacement) for x in subcommands[i]]

    # Chaining commands...
    finalstdout = None
    if returnoutput:
        finalstdout = PIPE

    procs: list[Popen[bytes]] = []

    try:
        if len(subcommands) == 1:  # no need to fool around with pipes
            procs.append(Popen(subcommands[0], startupinfo=startupinfo, stdout=finalstdout))
        else:
            procs.append(Popen(subcommands[0], startupinfo=startupinfo, stdout=PIPE))

            for subcommand in subcommands[1:-1]:
                procs.append(Popen(subcommand, startupinfo=startupinfo, stdin=procs[-1].stdout,
                                   stdout=PIPE))

            procs.append(Popen(subcommands[-1], startupinfo=startupinfo, stdin=procs[-1].stdout,
                               stdout=finalstdout))

        if not background and not returnoutput:
            procs[-1].wait()

    except Exception as error:
        subcommand = subcommands[len(procs)]
        command_no = len(procs) + 1
        num_commands = len(subcommands)
        raise RuntimeError(_("Error while executing command %(command)s (%(command_no)s of "
                             "%(num_commands)s: %(error)s") % {
            "command": command,
            "command_no": command_no,
            "num_commands": num_commands,
            "error": error
        }) from error

    if not returnoutput:
        return True

    return procs[-1].communicate()[0]


def _try_open_uri(uri: str) -> None:

    if sys.platform not in {"darwin", "win32"}:
        try:
            from gi.repository import Gio  # pylint: disable=import-error
            Gio.AppInfo.launch_default_for_uri(uri)
            return

        except Exception:
            # Fall back to webbrowser module
            pass

    import webbrowser

    if not webbrowser.open(uri):
        raise webbrowser.Error(_("No known URI provider available"))


def _allow_other_window_in_front() -> None:

    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY

    except Exception:
        pass


def _open_path_windows(path: str, is_folder: bool) -> None:
    """A folder that was already open in Explorer didn't come to the front, so the button seemed to do nothing. Let
    the new window come to the front, and open folders with "explore", which always shows an Explorer window."""

    _allow_other_window_in_front()

    if is_folder:
        try:
            os.startfile(path, "explore")  # pylint: disable=no-member
            return

        except OSError:
            pass

    os.startfile(path)  # pylint: disable=no-member


def _open_path(path: str | None, is_folder: bool = False, create_folder: bool = False,
               create_file: bool = False) -> bool:
    """Currently used to either open a folder or play an audio file.

    Tries to run a user-specified command first, and falls back to the system
    default.
    """

    if path is None:
        return False

    try:
        from pynicotine.config import config

        path = os.path.abspath(path)
        basename = os.path.basename(path)
        path_encoded = encode_path(path)
        _basename_no_extension, separator, extension = basename.rpartition(".")
        extension = extension.lower()
        protocol_command = None
        protocol_handlers = config.sections["urls"]["protocols"]
        file_manager_command = config.sections["ui"]["filemanager"]

        if separator:
            from pynicotine.shares import FileTypes

            if "." + extension in protocol_handlers:
                protocol = "." + extension

            elif extension in FileTypes.AUDIO:
                protocol = "audio"

            elif extension in FileTypes.IMAGE:
                protocol = "image"

            elif extension in FileTypes.VIDEO:
                protocol = "video"

            elif extension in FileTypes.DOCUMENT:
                protocol = "document"

            elif extension in FileTypes.TEXT:
                protocol = "text"

            elif extension in FileTypes.ARCHIVE:
                protocol = "archive"

            else:
                protocol = None

            protocol_command = protocol_handlers.get(protocol)

        if not os.path.exists(path_encoded):
            if create_folder:
                os.makedirs(path_encoded)

            elif create_file:
                with open(path_encoded, "w", encoding="utf-8"):
                    # Create empty file
                    pass
            else:
                raise FileNotFoundError(_("File path does not exist"))

        if is_folder and "$" in file_manager_command:
            execute_command(file_manager_command, path)

        elif protocol_command:
            execute_command(protocol_command, path)

        elif sys.platform == "win32":
            _open_path_windows(path_encoded, is_folder)

        elif sys.platform == "darwin":
            execute_command("open $", path)

        else:
            _try_open_uri("file:///" + path)

    except Exception as error:
        from pynicotine.logfacility import log
        log.add(_("Cannot open file path %(path)s: %(error)s"), {"path": path, "error": error})
        _say_not_opened(os.path.basename(path.rstrip("\\/")) or path)
        return False

    return True


def _say_not_opened(name: str) -> None:

    from pynicotine.notifications import show_note
    show_note(_("Couldn't open “%s”: no program on this computer opens it") % name, is_error=True)


def open_file_path(file_path: str, create_file: bool = False) -> bool:
    return _open_path(path=file_path, create_file=create_file)


def open_folder_path(folder_path: str, create_folder: bool = False) -> bool:
    return _open_path(path=folder_path, is_folder=True, create_folder=create_folder)


def show_file_in_folder(file_path: str) -> bool:
    """Opens the folder of a file. On Windows, with the file selected, as "Open file location"."""

    from pynicotine.config import config

    has_own_command = "$" in config.sections["ui"]["filemanager"]

    # With a longer path, File Explorer would open the Documents folder instead
    if sys.platform == "win32" and not has_own_command and len(file_path) < 260:
        import subprocess

        try:
            _allow_other_window_in_front()
            subprocess.Popen(f'explorer /select,"{os.path.normpath(file_path)}"')  # pylint: disable=consider-using-with
            return True

        except OSError:
            pass

    return open_folder_path(os.path.dirname(file_path))


def open_uri(uri: str) -> bool:
    """Open a URI in an external (web) browser."""

    from pynicotine.config import config

    try:
        if uri.startswith("www."):
            uri = "http://" + uri

        # Situation 1, user defined a way of handling the protocol
        protocol = uri[:uri.find(":")].lower()

        if not protocol.startswith(".") and protocol not in {"audio", "image", "video", "document", "text", "archive"}:
            protocol_handlers = config.sections["urls"]["protocols"]
            protocol_command = protocol_handlers.get(protocol + "://") or protocol_handlers.get(protocol)

            if protocol_command:
                execute_command(protocol_command, uri)
                return True

            if protocol == "slsk":
                from pynicotine.core import core
                core.userbrowse.open_soulseek_url(uri.strip())
                return True

        # Only web, e-mail and slsk:// links. A file:// link sent in a chat could run a program, or send your Windows
        # password hash to another computer
        from pynicotine.sdsafety import is_safe_link

        if not is_safe_link(uri):
            from pynicotine.logfacility import log
            from pynicotine.notifications import show_note
            log.add(_("Digsikah only opens web, email and slsk:// links: %s"), uri)
            show_note(_("Not opened: only web, email and slsk:// links are safe"), is_error=True)
            return False

        # Situation 2, user did not define a way of handling the protocol
        _try_open_uri(uri)

        return True

    except Exception as error:
        from pynicotine.logfacility import log
        log.add(_("Cannot open URL %(url)s: %(error)s"), {"url": uri, "error": error})
        _say_not_opened(uri[:40])

    return False


def load_file(file_path: str, load_func: Callable[[str], T], use_old_file: bool = False) -> T | None:

    try:
        if use_old_file:
            file_path = f"{file_path}.old"

        elif os.path.isfile(encode_path(f"{file_path}.old")):
            file_path_encoded = encode_path(file_path)

            if not os.path.isfile(file_path_encoded):
                raise OSError(_("*.old file is present but main file is missing"))

            if os.path.getsize(file_path_encoded) <= 0:
                # Empty files should be considered broken/corrupted
                raise OSError(_("*.old file is present but main file is empty"))

        return load_func(file_path)

    except Exception as error:
        from pynicotine.logfacility import log
        log.add(_("Something went wrong while reading file %(filename)s: %(error)s"),
                {"filename": file_path, "error": error})

        if not use_old_file:
            # Attempt to load data from .old file
            log.add(_("Attempting to load backup of file %s"), file_path)
            return load_file(file_path, load_func, use_old_file=True)

    return None


_saved_files = {}  # path: (digest of the contents, size and time of the file) as it was left


def _get_file_mark(path_encoded: bytes) -> tuple[int, int] | None:

    try:
        file_stat = os.stat(path_encoded)

    except OSError:
        return None

    return file_stat.st_size, file_stat.st_mtime_ns


def write_file_and_backup(path: str, callback: Callable[[TextIO], None], protect: bool = False) -> None:
    """Nothing is written if the file already says the same: lists that are saved every few minutes would keep the
    disk awake all day."""

    from pynicotine.logfacility import log

    path_encoded = encode_path(path)

    try:
        contents = StringIO()
        callback(contents)
        text = contents.getvalue()
        digest = hashlib.blake2b(text.encode("utf-8", "surrogatepass")).digest()

    except Exception as error:
        # The file stays as it was
        log.add(_("Unable to save file %(path)s: %(error)s"), {
            "path": path,
            "error": error
        })
        return

    saved_digest, file_mark = _saved_files.get(path, (None, None))

    if digest == saved_digest and file_mark is not None and file_mark == _get_file_mark(path_encoded):
        return

    _saved_files.pop(path, None)
    path_old_encoded = encode_path(f"{path}.old")

    # Back up old file to path.old
    try:
        if os.path.exists(path_encoded) and os.stat(path_encoded).st_size > 0:
            os.replace(path_encoded, path_old_encoded)

            if protect:
                os.chmod(path_old_encoded, 0o600)

    except Exception as error:
        log.add(_("Unable to back up file %(path)s: %(error)s"), {
            "path": path,
            "error": error
        })
        return

    # Save new file
    old_umask = os.umask(0o077) if protect else None

    try:
        with open(path_encoded, "w", encoding="utf-8") as file_handle:
            file_handle.write(text)

            # Force write to file immediately in case of hard shutdown
            file_handle.flush()
            os.fsync(file_handle.fileno())

        _saved_files[path] = (digest, _get_file_mark(path_encoded))
        log.add_debug("Backed up and saved file %s", path)

    except Exception as error:
        log.add(_("Unable to save file %(path)s: %(error)s"), {
            "path": path,
            "error": error
        })

        # Attempt to restore file
        try:
            if os.path.exists(path_old_encoded):
                os.replace(path_old_encoded, path_encoded)

        except Exception as second_error:
            log.add(_("Unable to restore previous file %(path)s: %(error)s"), {
                "path": path,
                "error": second_error
            })

    finally:
        if old_umask is not None:
            os.umask(old_umask)


# Debugging #


def debug(*args: object) -> None:
    """Prints debugging info."""

    from pynicotine.logfacility import log

    truncated_args = [arg[:200] if isinstance(arg, str) else arg for arg in args]
    log.add("*" * 8, truncated_args)


def strace(function: Callable[P, T]) -> Callable[P, T]:
    """Decorator for debugging."""

    from pynicotine.logfacility import log

    def newfunc(*args: P.args, **kwargs: P.kwargs) -> T:
        name = function.__name__
        arguments = ', '.join(repr(x) for x in (*args, *kwargs.values()))

        log.add(f"{name}({arguments})")
        retvalue = function(*args, **kwargs)
        log.add(f"{name}({arguments}): {retvalue!r}")
        return retvalue

    return newfunc
