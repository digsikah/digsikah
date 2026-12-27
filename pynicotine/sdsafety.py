# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Protection against what other users send on purpose to do harm.

What Nicotine+ already protects (checked in the code): download paths can't leave the download folder
(utils.safe_path_join), messages have a maximum size and compressed lists can't grow without limit (slskproto,
slskmessages), and only files in the list of shared files can be uploaded (shares.file_is_shared).

What is added here:

- Names: the characters that turn text around (U+202E...) are taken out of file names, so that
  "song[U+202E]3pm.exe" can't look like "songexe.mp3"; the names Windows reserves for devices
  (CON, NUL, COM1...) get a "_" in front (utils.clean_file).
- Programs: is_program() tells the files that Windows would run when they're opened (.exe, .scr, .bat,
  .lnk...). Digsikah doesn't open them itself: it shows them in their folder. Downloading a folder skips them.
- The mark of the web: on Windows every download is marked as coming from the internet, as browsers do, so
  that Windows warns (SmartScreen) before it runs a program from Soulseek, and Office opens documents in
  Protected View.
- Links: only web, e-mail and slsk:// links are opened. A file:// link in a chat could run a program or
  send your Windows password hash to another computer.
- Profiles: a profile text is cut at MAX_PROFILE_TEXT characters, and a picture is only shown if it's a
  PNG, JPEG, GIF, BMP or WebP of a sensible size (a 30,000 × 30,000 PNG weighs little but needs 3.6 GB to
  be shown)."""

import os
import struct
import sys

# Characters that change the direction of the text after them (Unicode "bidi" controls). In a file name they
# hide the real extension. The marks U+200E/U+200F stay: they're used in Arabic and Hebrew names
BIDI_CONTROLS = ("\u202a", "\u202b", "\u202c", "\u202d", "\u202e", "\u2066", "\u2067", "\u2068", "\u2069")
_BIDI_TABLE = str.maketrans(dict.fromkeys(BIDI_CONTROLS))

# Names Windows keeps for devices: "nul.mp3" can be made with the long path prefix, but then Explorer
# can't open it or delete it
WINDOWS_RESERVED_NAMES = frozenset({
    "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
    *(f"COM{number}" for number in "0123456789¹²³"),
    *(f"LPT{number}" for number in "0123456789¹²³")
})

# What Windows runs, or uses to run something, when the file is opened (double click or "Open file")
PROGRAM_EXTENSIONS = frozenset({
    "ade", "adp", "app", "appref-ms", "appx", "appxbundle", "application", "bat", "cab", "chm", "cmd", "com",
    "cpl", "crt", "diagcab", "dll", "exe", "gadget", "hlp", "hta", "inf", "ins", "iso", "isp", "img", "jar",
    "js", "jse", "library-ms", "lnk", "mde", "msc", "msi", "msix", "msixbundle", "msp", "mst", "ocx",
    "pif", "ps1", "ps1xml", "ps2", "ps2xml", "psc1", "psc2", "psd1", "psm1", "py", "pyc", "pyw", "reg", "scf",
    "scr", "sct", "search-ms", "settingcontent-ms", "shb", "shs", "sys", "url", "vb", "vbe", "vbs", "vhd",
    "vhdx", "vxd", "website", "ws", "wsc", "wsf", "wsh", "xll", "xnk"
})

# Whole albums are shared as disk images too, so these don't count when a folder is downloaded
DISK_IMAGE_EXTENSIONS = frozenset({"img", "iso"})

# Links that are opened when clicked. The rest (file://, ms-…://, search-ms:…) are not
SAFE_LINK_SCHEMES = frozenset({"http", "https", "mailto", "slsk"})

MAX_PROFILE_TEXT = 20_000            # characters; a long profile is 2,000
MAX_PICTURE_BYTES = 16 * 1024 * 1024
MAX_PICTURE_SIDE = 8192
MAX_PICTURE_PIXELS = 4096 * 4096     # 64 MB once it's shown
MAX_COVER_PIXELS = 6000 * 6000       # of the images among your music, that are shown small
MAX_JPEG_COVER_PIXELS = 8000 * 8000  # a JPEG is read at a smaller size, so it takes less memory
MAX_PATH_LENGTH = 4096               # characters of the path of a file someone shares
MAX_NAME_LENGTH = 300                # of each folder or file in it; no disk takes more than 255
MAX_REASON = 300                     # characters of why someone's program refuses a download
MAX_SHOWN_MESSAGE = 20_000           # characters of a chat message that are shown

ZONE_IDENTIFIER = "[ZoneTransfer]\r\nZoneId=3\r\n"   # 3 = internet


def strip_bidi_controls(text):
    return text.translate(_BIDI_TABLE) if text else text


def is_reserved_name(name):
    """"con", "Nul.mp3", "com1.tar.gz": Windows reads them as devices, whatever comes after the first dot."""
    return name.split(".", 1)[0].rstrip(" ").upper() in WINDOWS_RESERVED_NAMES


def get_extension(file_path):
    """"C:\\x\\Song.MP3.exe" › "exe". Without the dots and spaces Windows ignores at the end."""

    basename = strip_bidi_controls(os.path.basename(file_path.replace("\\", os.sep))).rstrip(". ")
    _name, dot, extension = basename.rpartition(".")
    return extension.lower() if dot else ""


def is_program(file_path):
    return get_extension(file_path) in PROGRAM_EXTENSIONS


def is_skipped_in_folders(file_path):
    """A program or a shortcut has no place among the files of an album: it's only downloaded when it's picked on its
    own."""
    return is_program(file_path) and get_extension(file_path) not in DISK_IMAGE_EXTENSIONS


def is_safe_link(uri):

    uri = uri.strip()

    if uri.lower().startswith("www."):
        return True

    scheme, separator, _rest = uri.partition(":")
    return bool(separator) and scheme.lower() in SAFE_LINK_SCHEMES


def mark_as_downloaded(file_path_encoded):
    """The mark of the web (a "Zone.Identifier" stream beside the file), as browsers write it. Only on
    Windows, and only where the disk can hold it (NTFS): elsewhere nothing happens."""

    if sys.platform != "win32":
        return False

    try:
        with open(file_path_encoded + b":Zone.Identifier", "w", encoding="ascii") as stream:
            stream.write(ZONE_IDENTIFIER)

    except OSError:
        return False

    return True


def limit_text(text, max_length):
    """The text, cut with "…" if it's longer than max_length characters."""

    if not text or len(text) <= max_length:
        return text

    return text[:max_length].rstrip() + "…"


def get_cell_text(text):
    """A name someone else chose, for a spreadsheet: "=…" would be a formula there, which can open links."""
    return "'" + text if text and text.lstrip().startswith(("=", "+", "-", "@")) else text


def get_picture_size(data):
    """(width, height) of a PNG, JPEG, GIF, BMP or WebP, read from its first bytes without decoding it.
    None if it's something else or it's broken."""

    try:
        return _get_picture_size(bytes(data[:65536]) if len(data) > 65536 else bytes(data), data)

    except (struct.error, IndexError, ValueError):
        return None


def _get_picture_size(head, data):

    if head.startswith(b"\x89PNG\r\n\x1a\n") and head[12:16] == b"IHDR":
        return struct.unpack(">II", head[16:24])

    if head[:6] in {b"GIF87a", b"GIF89a"}:
        return struct.unpack("<HH", head[6:10])

    if head.startswith(b"BM"):
        width, height = struct.unpack("<ii", head[18:26])
        return abs(width), abs(height)

    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        chunk = head[12:16]

        if chunk == b"VP8 ":
            width, height = struct.unpack("<HH", head[26:30])
            return width & 0x3FFF, height & 0x3FFF

        if chunk == b"VP8L":
            bits = int.from_bytes(head[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1

        if chunk == b"VP8X":
            return int.from_bytes(head[24:27], "little") + 1, int.from_bytes(head[27:30], "little") + 1

        return None

    if head.startswith(b"\xff\xd8"):
        return _get_jpeg_size(data)

    return None


def _get_jpeg_size(data):

    data = bytes(data)
    position = 2
    length = len(data)

    while position + 4 <= length:
        if data[position] != 0xFF:
            return None

        marker = data[position + 1]

        if marker == 0xFF:
            # Padding
            position += 1
            continue

        if marker in {0xD8, 0x01} or 0xD0 <= marker <= 0xD7:
            position += 2
            continue

        segment_length = struct.unpack(">H", data[position + 2:position + 4])[0]

        if 0xC0 <= marker <= 0xCF and marker not in {0xC4, 0xC8, 0xCC}:
            height, width = struct.unpack(">HH", data[position + 5:position + 9])
            return width, height

        if segment_length < 2:
            return None

        position += 2 + segment_length

    return None


def is_safe_cover(data):
    """The same for the cover of an album, which comes with the music. A scan can be larger than a profile picture."""

    size = get_picture_size(data) if data else None

    if size is None:
        return False

    width, height = size
    max_pixels = MAX_JPEG_COVER_PIXELS if data[:2] == b"\xff\xd8" else MAX_COVER_PIXELS
    return width > 0 and height > 0 and width * height <= max_pixels


def is_possible_path(path):
    """False for a path that no disk could have. Long names made on purpose take very long to look at."""

    if len(path) <= MAX_NAME_LENGTH:
        return True

    return len(path) <= MAX_PATH_LENGTH and all(len(name) <= MAX_NAME_LENGTH for name in path.split("\\"))


def is_safe_picture(data):
    """True if a picture someone sent can be shown without hanging or closing the program."""

    if not data or len(data) > MAX_PICTURE_BYTES:
        return False

    size = get_picture_size(data)

    if size is None:
        return False

    width, height = size
    return 0 < width <= MAX_PICTURE_SIDE and 0 < height <= MAX_PICTURE_SIDE and width * height <= MAX_PICTURE_PIXELS
