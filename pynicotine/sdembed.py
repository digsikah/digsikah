# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Change what a song carries besides its sound: here, put the cover inside those that have none, so that it goes with
them to a phone or a car. sdtags does the rest of the tags.

The song you have is never written on. A copy beside it gets the change, the copy is read again, and only if its
sound is the same, byte by byte, and its other tags too, it takes the place of the song in one go. Whatever fails, the
copy is deleted and the song stays as it was.

mutagen writes the tags. Without it (a Linux package that doesn't bring it) nothing is offered."""

import base64
import hashlib
import os
import shutil
import struct
import sys

from pynicotine.logfacility import log
from pynicotine.utils import encode_path

DONE, HAS_COVER, BUSY, READ_ONLY, NOT_POSSIBLE, FAILED = (
    "done", "has-cover", "busy", "read-only", "not-possible", "failed")
MAX_PICTURE_SIZE = 5 * 1024 * 1024
COPY_SUFFIX = ".digsikah-cover"
FREE_SPACE_MARGIN = 50 * 1024 * 1024
FRONT_COVER = 3
_BLOCK_SIZE = 1024 * 1024
_ASF_HEADER = bytes.fromhex("3026b2758e66cf11a6d900aa0062ce6c")
_WINDOWS_BUSY_ERRORS = {5, 32, 33}  # access denied, sharing violation, lock violation
_DELETE_ACCESS, _WRITE_ATTRIBUTES_ACCESS = 0x10000, 0x100
_TICKS_UNTIL_1970 = 116444736000000000  # Windows counts from 1601, in tenths of a microsecond


class UnknownSoundError(Exception):
    """The file isn't laid out as its format says: better not to touch it."""


def is_available():

    try:
        import mutagen  # noqa: F401  # pylint: disable=import-outside-toplevel,import-error,unused-import

    except ImportError:
        return False

    return True


def _get_types():

    # pylint: disable=import-outside-toplevel,import-error
    from mutagen.aiff import AIFF
    from mutagen.asf import ASF
    from mutagen.flac import FLAC
    from mutagen.mp3 import MP3
    from mutagen.mp4 import MP4
    from mutagen.oggopus import OggOpus
    from mutagen.oggvorbis import OggVorbis
    from mutagen.wave import WAVE
    from mutagen.wavpack import WavPack

    return {
        ".mp3": (MP3,), ".flac": (FLAC,), ".m4a": (MP4,), ".ogg": (OggVorbis, OggOpus), ".oga": (OggVorbis, OggOpus),
        ".opus": (OggOpus,), ".wav": (WAVE,), ".aif": (AIFF,), ".aiff": (AIFF,), ".wma": (ASF,), ".wv": (WavPack,)
    }


def can_embed(file_path):
    """Whether there's a place for a picture in this kind of file."""
    return is_available() and os.path.splitext(file_path)[1].lower() in _get_types()


def _is_old_id3(song):
    """ID3 2.3, the one Windows and most cars know best. mutagen would turn it into 2.4 if it isn't told."""
    return getattr(song.tags, "version", (2, 4, 0))[:2] < (2, 4) if song.tags is not None else False


def open_song(file_path, extension=None):

    from mutagen import MutagenError  # pylint: disable=import-outside-toplevel,import-error
    from mutagen.id3 import ID3  # pylint: disable=import-outside-toplevel,import-error

    extension = extension or os.path.splitext(file_path)[1].lower()
    error = None

    for song_type in _get_types()[extension]:
        try:
            song = song_type(encode_path(file_path))

            if isinstance(song.tags, ID3) and _is_old_id3(song):
                song = song_type(encode_path(file_path), v2_version=3)

            return song

        except MutagenError as type_error:
            error = type_error

    raise error


# The sound #

def _hash_part(file_handle, start, end, digest):

    file_handle.seek(start)
    remaining = end - start

    while remaining > 0:
        data = file_handle.read(min(_BLOCK_SIZE, remaining))

        if not data:
            raise UnknownSoundError("It ends too soon")

        digest.update(data)
        remaining -= len(data)


def _skip_id3(file_handle):
    """Where a file begins after the ID3 tags at its start."""

    position = 0

    while True:
        file_handle.seek(position)
        header = file_handle.read(10)

        if len(header) < 10 or header[:3] != b"ID3":
            return position

        size = (header[6] << 21) | (header[7] << 14) | (header[8] << 7) | header[9]
        position += 10 + size + (10 if header[5] & 0x10 else 0)


def _hash_mp3(file_handle, size, digest):

    start, end = _skip_id3(file_handle), size

    if end - start >= 128:
        file_handle.seek(end - 128)

        if file_handle.read(3) == b"TAG":
            end -= 128

    _hash_part(file_handle, start, end, digest)


def _hash_flac(file_handle, size, digest):

    position = _skip_id3(file_handle)
    file_handle.seek(position)

    if file_handle.read(4) != b"fLaC":
        raise UnknownSoundError("Not a FLAC")

    position += 4
    is_last = False

    while not is_last:
        file_handle.seek(position)
        header = file_handle.read(4)

        if len(header) < 4:
            raise UnknownSoundError("No sound")

        is_last = bool(header[0] & 0x80)
        block_size = int.from_bytes(header[1:], "big")

        if header[0] & 0x7F == 0:
            # What the samples are, and the MD5 of all of them
            digest.update(file_handle.read(block_size))

        position += 4 + block_size

    _hash_part(file_handle, position, size, digest)


def _hash_chunk(file_handle, size, digest, container, chunk, byte_order):
    """The samples of a WAV or an AIFF."""

    file_handle.seek(0)

    if file_handle.read(4) not in container:
        raise UnknownSoundError("Not the container it should be")

    position = 12
    is_found = False

    while position + 8 <= size:
        file_handle.seek(position)
        name, chunk_size = struct.unpack(byte_order + "4sI", file_handle.read(8))

        if name in {b"fmt ", b"COMM", chunk}:
            _hash_part(file_handle, position + 8, min(size, position + 8 + chunk_size), digest)
            is_found = is_found or name == chunk

        position += 8 + chunk_size + chunk_size % 2

    if not is_found:
        raise UnknownSoundError("No sound")


def _iterate_atoms(file_handle, start, end):

    position = start

    while position + 8 <= end:
        file_handle.seek(position)
        atom_size, name = struct.unpack(">I4s", file_handle.read(8))
        header_size = 8

        if atom_size == 1:
            atom_size = struct.unpack(">Q", file_handle.read(8))[0]
            header_size = 16

        elif atom_size == 0:
            atom_size = end - position

        if atom_size < header_size or position + atom_size > end:
            raise UnknownSoundError("An atom with a wrong size")

        yield name, position + header_size, position + atom_size
        position += atom_size


def _hash_chunk_places(file_handle, start, end, sound_start, digest):
    """Where each piece of the sound is said to be, counted from where the sound begins: a program finds it by this."""

    for name, atom_start, atom_end in _iterate_atoms(file_handle, start, end):
        if name in {b"trak", b"mdia", b"minf", b"stbl"}:
            _hash_chunk_places(file_handle, atom_start, atom_end, sound_start, digest)

        elif name in {b"stco", b"co64"}:
            file_handle.seek(atom_start + 4)
            num_places = struct.unpack(">I", file_handle.read(4))[0]
            place_size = 4 if name == b"stco" else 8

            if num_places * place_size > atom_end - file_handle.tell():
                raise UnknownSoundError("More places than there's room for")

            data = file_handle.read(num_places * place_size)

            for (place,) in struct.iter_unpack(">I" if name == b"stco" else ">Q", data):
                digest.update(struct.pack(">q", place - sound_start))


def _hash_mp4(file_handle, size, digest):

    atoms = list(_iterate_atoms(file_handle, 0, size))
    sounds = [(start, end) for name, start, end in atoms if name == b"mdat"]

    # In several pieces (moof), each one says where it is in another way
    if len(sounds) != 1 or any(name == b"moof" for name, _start, _end in atoms):
        raise UnknownSoundError("Not a plain MP4")

    for name, start, end in atoms:
        if name == b"moov":
            _hash_chunk_places(file_handle, start, end, sounds[0][0], digest)

    _hash_part(file_handle, *sounds[0], digest)


def _hash_ogg(file_handle, size, digest):
    """The pages after those with the headers. Their numbers change when the tags take more pages, and the checksum
    with them."""

    position = 0
    serial = None
    num_headers = None
    num_packets = 0

    while position < size:
        file_handle.seek(position)
        header = file_handle.read(27)

        if len(header) < 27 or header[:4] != b"OggS":
            raise UnknownSoundError("Not an Ogg page")

        flags, granule, page_serial = struct.unpack("<BqI", header[5:18])
        segments = file_handle.read(header[26])
        data = file_handle.read(sum(segments))

        if serial is None:
            serial = page_serial
            num_headers = {b"\x01vor": 3, b"Opus": 2}.get(data[:4])

        if page_serial != serial or num_headers is None:
            raise UnknownSoundError("Not only one song of a known kind")

        if num_packets >= num_headers:
            digest.update(struct.pack("<Bq", flags, granule) + segments + data)

        num_packets += sum(segment < 255 for segment in segments)
        position += 27 + len(segments) + len(data)


def _hash_asf(file_handle, size, digest):

    file_handle.seek(0)
    header = file_handle.read(24)

    if header[:16] != _ASF_HEADER:
        raise UnknownSoundError("Not a WMA")

    _hash_part(file_handle, struct.unpack("<Q", header[16:])[0], size, digest)


def _hash_wavpack(file_handle, size, digest):

    position = 0

    while position + 32 <= size:
        file_handle.seek(position)
        header = file_handle.read(8)

        if header[:4] != b"wvpk":
            break

        block_size = struct.unpack("<I", header[4:])[0] + 8
        _hash_part(file_handle, position, position + block_size, digest)
        position += block_size

    if not position:
        raise UnknownSoundError("Not a WavPack")


def hash_sound(file_path, extension=None):
    """A digest of the sound of a file as it's stored, without its tags. Raises UnknownSoundError."""

    extension = extension or os.path.splitext(file_path)[1].lower()
    digest = hashlib.sha256()

    with open(encode_path(file_path), "rb") as file_handle:
        size = os.fstat(file_handle.fileno()).st_size

        try:
            if extension == ".wav":
                _hash_chunk(file_handle, size, digest, (b"RIFF",), b"data", "<")

            elif extension in {".aif", ".aiff"}:
                _hash_chunk(file_handle, size, digest, (b"FORM",), b"SSND", ">")

            else:
                {".mp3": _hash_mp3, ".flac": _hash_flac, ".m4a": _hash_mp4, ".ogg": _hash_ogg, ".oga": _hash_ogg,
                 ".opus": _hash_ogg, ".wma": _hash_asf, ".wv": _hash_wavpack}[extension](file_handle, size, digest)

        except struct.error as error:
            raise UnknownSoundError(str(error)) from error

    return digest.digest()


# The picture #

def get_pictures(song):
    """What the file has as pictures, whatever its format."""

    from mutagen.flac import FLAC  # pylint: disable=import-outside-toplevel,import-error

    if isinstance(song, FLAC) and song.pictures:
        return song.pictures

    tags = song.tags

    if tags is None:
        return []

    return [value for key, value in tags.items() if _is_picture_key(key)]


def _is_picture_key(key):

    key = str(key).lower()
    return (key.startswith(("apic", "pic:", "cover art")) or key in {
        "covr", "metadata_block_picture", "coverart", "wm/picture"})


def _get_other_tags(song):
    """The rest of the tags, to see that they're the same afterwards."""

    if song.tags is None:
        return {}

    return {str(key): str(value) for key, value in song.tags.items() if not _is_picture_key(key)}


def _add_picture(song, data, width, height):

    # pylint: disable=import-outside-toplevel,import-error
    from mutagen.aiff import AIFF
    from mutagen.apev2 import APEValue, BINARY
    from mutagen.asf import ASF, ASFByteArrayAttribute
    from mutagen.flac import FLAC, Picture
    from mutagen.id3 import APIC
    from mutagen.mp3 import MP3
    from mutagen.mp4 import MP4, MP4Cover
    from mutagen.wave import WAVE
    from mutagen.wavpack import WavPack

    is_png = data.startswith(b"\x89PNG")
    mime = "image/png" if is_png else "image/jpeg"

    if isinstance(song, MP4):
        song["covr"] = [MP4Cover(data, MP4Cover.FORMAT_PNG if is_png else MP4Cover.FORMAT_JPEG)]
        return

    if isinstance(song, ASF):
        song["WM/Picture"] = [ASFByteArrayAttribute(
            struct.pack("<BI", FRONT_COVER, len(data)) + (mime + "\0").encode("utf-16-le") + b"\0\0" + data)]
        return

    if isinstance(song, WavPack):
        song["Cover Art (Front)"] = APEValue(
            (b"cover.png" if is_png else b"cover.jpg") + b"\0" + data, BINARY)
        return

    if isinstance(song, (MP3, WAVE, AIFF)):
        if song.tags is None:
            song.add_tags()

        song.tags.add(APIC(encoding=0, mime=mime, type=FRONT_COVER, desc="", data=data))
        return

    picture = Picture()
    picture.type, picture.mime, picture.data = FRONT_COVER, mime, data
    picture.width, picture.height, picture.depth = width, height, 32 if is_png else 24

    if isinstance(song, FLAC):
        song.add_picture(picture)
    else:
        song["metadata_block_picture"] = [base64.b64encode(picture.write()).decode("ascii")]


def has_picture(file_path):
    """None when it can't be read."""

    extension = os.path.splitext(file_path)[1].lower()

    try:
        return bool(get_pictures(open_song(file_path, extension)))

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Covers: can't read %s: %s", (file_path, error))
        return None


# The file #

def _open_handle(file_path, access):
    """A Windows handle that lets everyone else go on with the file."""

    import ctypes  # pylint: disable=import-outside-toplevel
    from ctypes import wintypes  # pylint: disable=import-outside-toplevel

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel32.SetFileTime.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.FILETIME), wintypes.LPVOID,
                                     wintypes.LPVOID)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    share_all, open_existing = 7, 3
    handle = kernel32.CreateFileW(os.fsdecode(encode_path(file_path)), access, share_all, None, open_existing, 0, None)

    if handle in {None, wintypes.HANDLE(-1).value}:
        raise ctypes.WinError(ctypes.get_last_error())

    return kernel32, handle


def _check_is_free(file_path):
    """On Windows, a file that is open in a program can't be replaced: better to know it before making a copy.
    Raises PermissionError."""

    if sys.platform == "win32":
        kernel32, handle = _open_handle(file_path, _DELETE_ACCESS)
        kernel32.CloseHandle(handle)


def _keep_creation_date(file_path, copy_path):
    """On Windows, a file that takes the place of another would be as new as the copy, and an old album would be the
    latest of your collection."""

    if sys.platform != "win32":
        return

    import ctypes  # pylint: disable=import-outside-toplevel
    from ctypes import wintypes  # pylint: disable=import-outside-toplevel

    info = os.stat(encode_path(file_path))
    created_at = getattr(info, "st_birthtime_ns", None) or info.st_ctime_ns
    ticks = created_at // 100 + _TICKS_UNTIL_1970
    file_time = wintypes.FILETIME(ticks & 0xFFFFFFFF, ticks >> 32)
    kernel32, handle = _open_handle(copy_path, _WRITE_ATTRIBUTES_ACCESS)
    kernel32.SetFileTime(handle, ctypes.byref(file_time), None, None)
    kernel32.CloseHandle(handle)


def _get_stamp(file_path):
    info = os.stat(encode_path(file_path))
    return info.st_size, info.st_mtime_ns


def _is_busy_error(error):
    return isinstance(error, PermissionError) and getattr(error, "winerror", None) in _WINDOWS_BUSY_ERRORS


def _get_padding(info):
    """The room the tags leave stays free, so the file is as large as before; if they need more, what mutagen says."""
    return info.padding if info.padding >= 0 else info.get_default_padding()


def _save_song(song, is_size_kept):

    from mutagen.id3 import ID3  # pylint: disable=import-outside-toplevel,import-error
    from mutagen.wavpack import WavPack  # pylint: disable=import-outside-toplevel,import-error

    options = {}

    if isinstance(song.tags, ID3) and _is_old_id3(song):
        options.update(v2_version=3, v23_sep=None)

    if is_size_kept and not isinstance(song, WavPack):
        options["padding"] = _get_padding

    song.save(**options)


def rewrite_song(file_path, prepare, is_size_kept=False, on_ready=None):
    """Changes the tags of a song. prepare(song) looks at it and returns why there's nothing to do, or
    (change(copy), is_right(copy)). on_ready(): right before the copy takes the place of the song, that stays as it was
    if this fails. Returns DONE or why not."""

    extension = os.path.splitext(file_path)[1].lower()

    if not can_embed(file_path):
        return NOT_POSSIBLE

    if not os.access(encode_path(file_path), os.W_OK):
        return READ_ONLY

    if os.path.islink(encode_path(file_path)):
        # The song it leads to: the copy would take the place of the link
        file_path = os.path.realpath(file_path)

    copy_path = file_path + COPY_SUFFIX

    try:
        prepared = prepare(open_song(file_path, extension))

        if isinstance(prepared, str):
            return prepared

        change, is_right = prepared
        _check_is_free(file_path)
        stamp = _get_stamp(file_path)

        if shutil.disk_usage(encode_path(os.path.dirname(file_path))).free < stamp[0] + FREE_SPACE_MARGIN:
            log.add_debug("Tags: no room for a copy of %s", file_path)
            return NOT_POSSIBLE

        sound = hash_sound(file_path, extension)

        shutil.copy2(encode_path(file_path), encode_path(copy_path))
        copy = open_song(copy_path, extension)
        change(copy)
        _save_song(copy, is_size_kept)

        if not is_right(open_song(copy_path, extension)) or hash_sound(copy_path, extension) != sound:
            log.add_debug("Tags: the copy of %s isn't the same song, nothing changed", file_path)
            return FAILED

        with open(encode_path(copy_path), "rb+") as file_handle:
            os.fsync(file_handle.fileno())

        # As new as now, so that your shares are told of the change
        os.utime(encode_path(copy_path))
        _keep_creation_date(file_path, copy_path)

        if _get_stamp(file_path) != stamp:
            return BUSY

        if on_ready is not None:
            on_ready()

        os.replace(encode_path(copy_path), encode_path(file_path))
        return DONE

    except UnknownSoundError as error:
        log.add_debug("Tags: %s is left as it is: %s", (file_path, error))
        return NOT_POSSIBLE

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Tags: can't change %s: %s", (file_path, error))
        return BUSY if _is_busy_error(error) else FAILED

    finally:
        try:
            os.remove(encode_path(copy_path))

        except OSError:
            pass


def embed_cover(file_path, data, width=0, height=0):
    """Puts a JPEG or a PNG inside a song that has none. Returns DONE or why not."""

    if not data or len(data) > MAX_PICTURE_SIZE:
        return NOT_POSSIBLE

    def prepare(song):

        if get_pictures(song):
            return HAS_COVER

        other_tags = _get_other_tags(song)
        return (lambda copy: _add_picture(copy, data, width, height),
                lambda copy: len(get_pictures(copy)) == 1 and _get_other_tags(copy) == other_tags)

    return rewrite_song(file_path, prepare)
