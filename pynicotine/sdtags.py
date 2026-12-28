# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Clean the tags of your songs: the junk others leave in them, such as advertising, web addresses and who made the
file. Nothing is guessed and nothing is asked on the internet. Titles, artists and albums only lose a web address
stuck to them, and a tag this doesn't know is never touched.

What may be worth something to you, such as a comment that doesn't advertise anything, is told apart: it only goes if
you say so. What was there is kept in the database, so that it can come back.

sdembed writes the songs, and the thread of sdcovers does it."""

import json
import os
import re
import sqlite3

from collections import Counter
from typing import NamedTuple

from pynicotine import sdembed
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.sddb import DatabaseError
from pynicotine.sddb import try_to_save

# What is found, in the order it's shown
NAMES, ADS, LINKS, ENCODED_BY, BUYER, COMMENTS = "names", "ads", "links", "encoded-by", "buyer", "comments"
KINDS = (NAMES, ADS, LINKS, ENCODED_BY, BUYER, COMMENTS)
SURE_KINDS = frozenset(KINDS) - {COMMENTS}
CLEAN, RESTORE = "clean-tags", "restore-tags"  # the kinds of SongBatch
NOTHING = "nothing"  # besides what sdembed answers

# A longer comment says something: the ones of audiobooks and podcasts tell what they are about
MAX_AD_LENGTH = 100

_WEB = r"(?:https?://|www\.)"
_BARE_WEB = r"\b[a-z0-9-]{2,}\.(?:com|net|org|info|biz|ru|to|cc|me|fm|es|cat|fr|de|it|eu|co\.uk)\b"
_WEB_RE = re.compile(rf"{_WEB}|{_BARE_WEB}", re.IGNORECASE)
_AD_RE = re.compile(
    r"\b(?:(?:down|up)loaded|ripped|shared|encoded|provided|released) (?:from|by|at|on)\b|\bdescarregat d|"
    r"\bdescargado de|\bt[ée]l[ée]charg[ée] (?:sur|de)|\bscaricato da|\bheruntergeladen von|\bскачано", re.IGNORECASE)
# "Sexy Boy [www.example.com]", "Sexy Boy - www.example.com". Not "Dot.com Blues", nor a title that is only that
_BRACKETS_WEB_RE = re.compile(rf"\s*[\[({{]\s*{_WEB}[^\])}}]*[\])}}]", re.IGNORECASE)
_END_WEB_RE = re.compile(rf"\s*(?:[-–—|:~·]+\s*|\s){_WEB}\S+\s*$", re.IGNORECASE)
# The page of the artist, or of the album, is no advertising: what you buy on Bandcamp says where it's from
_KEPT_SITES_RE = re.compile(r"\b(?:bandcamp|soundcloud|musicbrainz|discogs|wikipedia|archive)\.(?:com|org)\b",
                            re.IGNORECASE)
_ENCODER_RE = re.compile(r"lame|itunes|lav[fc]|libflac|flac|exact audio|\beac\b|dbpoweramp|fraunhofer|fhg|xiph|nero|"
                         r"ffmpeg|audacity|xld|foobar", re.IGNORECASE)
_NUMBERS_RE = re.compile(r"^[\s0-9a-f+.,:-]*$", re.IGNORECASE)  # levels of the volume and the like

_ID3_NAMES = {"TIT2", "TALB", "TPE1", "TPE2"}
_ID3_LINKS = {"WXXX", "WOAF", "WOAR", "WOAS", "WORS", "WPUB", "WCOM"}
_ID3_VALUES = ("encoding", "lang", "desc", "text", "url")
# The other formats, whose tags are texts with a name
_ROLES = {
    **dict.fromkeys(("title", "artist", "album", "albumartist", "album artist", "\xa9nam", "\xa9art", "\xa9alb",
                     "aart", "author", "wm/albumtitle", "wm/albumartist"), NAMES),
    **dict.fromkeys(("comment", "comments", "description", "\xa9cmt"), COMMENTS),
    **dict.fromkeys(("url", "website", "web", "www", "weblink", "wm/authorurl", "wm/promotionurl", "wm/userweburl",
                     "wm/audiofileurl", "wm/audiosourceurl"), LINKS),
    **dict.fromkeys(("encodedby", "encoded_by", "encoded-by", "encoded by", "wm/encodedby", "\xa9enc"), ENCODED_BY),
    **dict.fromkeys(("apid", "ownr"), BUYER)  # the account and the name of who bought it on iTunes
}
_TITLE_KEYS = {"title", "\xa9nam", "tit2"}
_ARTIST_KEYS = {"artist", "\xa9art", "author", "tpe1"}
_ALBUM_ARTIST_KEYS = {"albumartist", "album artist", "aart", "wm/albumartist", "tpe2"}
_ALBUM_KEYS = {"album", "\xa9alb", "wm/albumtitle", "talb"}


class Junk(NamedTuple):
    kind: str
    key: str           # of the tag, as the format calls it
    texts: tuple       # what it says
    clean_texts: tuple = ()  # what it will say; nothing: the tag goes


class SongTags(NamedTuple):
    path: str
    title: str
    artist: str        # of the album, if it says so
    album: str
    junk: tuple


def is_enabled():
    return bool(config.sections["souldigger"].get("tags_clean")) and sdembed.is_available()


# What is junk #

def strip_webs(name):
    """A title, an artist or an album without the web address stuck to it."""

    clean_name = _END_WEB_RE.sub("", _BRACKETS_WEB_RE.sub("", name)).strip()
    return clean_name or name


def _get_comment_kind(text):
    """ADS, COMMENTS if it may be worth something, or None for what isn't a comment for people."""

    text = text.strip()

    if not text or _NUMBERS_RE.match(text):
        return None

    if len(text) > MAX_AD_LENGTH or "\n" in text or _KEPT_SITES_RE.search(text):
        return COMMENTS

    return ADS if _WEB_RE.search(text) or _AD_RE.search(text) else COMMENTS


def _find_in_tag(role, key, texts):

    if role == NAMES:
        clean_texts = tuple(map(strip_webs, texts))
        return Junk(NAMES, key, texts, clean_texts) if clean_texts != texts else None

    if not any(text.strip() for text in texts):
        return None

    if role == COMMENTS:
        kinds = {_get_comment_kind(text) for text in texts}

        if None in kinds:
            return None

        return Junk(ADS if kinds == {ADS} else COMMENTS, key, texts)

    if role == LINKS:
        is_junk = all(_WEB_RE.search(text) and not _KEPT_SITES_RE.search(text) for text in texts)
    elif role == ENCODED_BY:
        # With the program that did it, the tag is of use to know how good the file is
        is_junk = not any(_ENCODER_RE.search(text) for text in texts)
    else:
        is_junk = True

    return Junk(role, key, texts) if is_junk else None


def find_junk(song):
    """What there is to clean in a song open with sdembed.open_song."""

    found = (_find_in_tag(role, key, texts) for key, role, texts in _iterate_tags(song))
    return tuple(sorted((junk for junk in found if junk is not None), key=lambda junk: KINDS.index(junk.kind)))


# The tags of each format #

def _is_id3(song):

    from mutagen.id3 import ID3  # pylint: disable=import-outside-toplevel,import-error
    return isinstance(song.tags, ID3)


def _get_id3_role(frame):

    name = frame.FrameID

    if name in _ID3_NAMES:
        return NAMES

    if name in _ID3_LINKS:
        return LINKS

    if name == "TENC":
        return ENCODED_BY

    if name == "COMM":
        # iTunes keeps there how loud it is and where the silence is
        return None if frame.desc.lower().startswith("itun") else COMMENTS

    if name == "TXXX":
        return {"comment": COMMENTS, "comments": COMMENTS, "description": COMMENTS, "url": LINKS, "website": LINKS,
                "www": LINKS}.get(frame.desc.lower())

    return None


def _iterate_tags(song):
    """(key, role, (text,)) of the tags this knows."""

    if song.tags is None:
        return

    if _is_id3(song):
        for key, frame in song.tags.items():
            role = _get_id3_role(frame)

            if role is not None:
                yield key, role, (frame.url,) if hasattr(frame, "url") else tuple(map(str, frame.text))

        return

    for key in dict.fromkeys(song.tags.keys()):
        role = _ROLES.get(key.lower())
        value = song.tags[key] if role is not None else None

        # In APEv2 (WavPack) a value can also be something else than a text
        if role is not None and getattr(value, "kind", 0) == 0:
            yield key, role, tuple(map(str, value))


def _get_value(song, key):
    """A tag as it is, in a way that can be kept as JSON. None: there's none."""

    if song.tags is None or key not in song.tags:
        return None

    value = song.tags[key]

    if _is_id3(song):
        values = {name: getattr(value, name) for name in _ID3_VALUES if hasattr(value, name)}
        values["encoding"] = int(values.get("encoding", 3))

        if "text" in values:
            values["text"] = list(map(str, values["text"]))

        return values

    return list(map(str, value))


def _set_value(song, key, value):

    if value is None:
        if song.tags is not None and key in song.tags:
            del song.tags[key]

        return

    if song.tags is None:
        song.add_tags()

    if _is_id3(song):
        from mutagen.id3 import Frames  # pylint: disable=import-outside-toplevel,import-error

        values = dict(value)

        if key[:4] not in {"WXXX", "COMM", "TXXX"} and "url" in values:
            values.pop("encoding", None)  # a plain link has none

        song.tags.add(Frames[key[:4]](**values))
        return

    song.tags[key] = value


def _get_clean_value(song, junk):

    if not junk.clean_texts:
        return None

    value = _get_value(song, junk.key)

    if isinstance(value, dict):
        return {**value, "text": list(junk.clean_texts)}

    return list(junk.clean_texts)


def _get_all_tags(song):

    if song.tags is None:
        return {}

    return {str(key): str(value) for key, value in song.tags.items()}


# One song #

def read_song(file_path):
    """SongTags, or None if it can't be read."""

    try:
        song = sdembed.open_song(file_path)
        names = {}

        for key, role, texts in _iterate_tags(song):
            if role == NAMES and texts:
                names.setdefault(key.lower(), strip_webs(texts[0]).strip())

        def get_name(*key_sets):
            return next((names[key] for keys in key_sets for key in names if key in keys and names[key]), "")

        return SongTags(file_path, get_name(_TITLE_KEYS) or os.path.splitext(os.path.basename(file_path))[0],
                        get_name(_ALBUM_ARTIST_KEYS, _ARTIST_KEYS), get_name(_ALBUM_KEYS), find_junk(song))

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Tags: can't read %s: %s", (file_path, error))
        return None


def _is_same_value(value, other_value):
    """How the text is written inside the file doesn't count: an old ID3 can't have it in UTF-8, though some do, and
    it's put right when it's saved."""

    if isinstance(value, dict) and isinstance(other_value, dict):
        return {**value, "encoding": None} == {**other_value, "encoding": None}

    return value == other_value


def _change_values(file_path, get_changes, on_ready=None):
    """get_changes(song): [(key, old value, new value)]. on_ready(changes): see sdembed.rewrite_song.
    Returns what sdembed answers or NOTHING, and the changes."""

    changes = []

    def prepare(song):

        changes.extend(get_changes(song))

        if not changes:
            return NOTHING

        changed_keys = {key for key, _old, _new in changes}
        other_tags = {key: value for key, value in _get_all_tags(song).items() if key not in changed_keys}
        pictures = sdembed.get_pictures(song)

        def change(copy):
            for key, _old_value, new_value in changes:
                _set_value(copy, key, new_value)

        def is_right(copy):
            return (all(_is_same_value(_get_value(copy, key), new_value) for key, _old, new_value in changes)
                    and {key: value for key, value in _get_all_tags(copy).items()
                         if key not in changed_keys} == other_tags
                    and sdembed.get_pictures(copy) == pictures)

        return change, is_right

    result = sdembed.rewrite_song(
        file_path, prepare, is_size_kept=True, on_ready=on_ready and (lambda: on_ready(changes)))
    return result, changes


def clean_song(file_path, kinds, on_ready=None):
    """on_ready(changes): before the song changes; if it fails, it doesn't. Returns what sdembed answers or
    NOTHING, and what changed: [(key, old value, new value)]."""

    return _change_values(file_path, lambda song: [
        (junk.key, _get_value(song, junk.key), _get_clean_value(song, junk))
        for junk in find_junk(song) if junk.kind in kinds], on_ready)


def restore_song(file_path, changes):
    """Puts back what clean_song took, but not where you've written something else since."""

    return _change_values(file_path, lambda song: [
        (key, new_value, old_value) for key, old_value, new_value in changes
        if _is_same_value(_get_value(song, key), new_value)])[0]


# All of them #

class TagCleaner:
    __slots__ = ("_cleaned_paths",)

    def __init__(self):

        self._cleaned_paths = None  # normalized; None until they're read
        events.connect("souldigger-download-finished", self._download_finished)

    @staticmethod
    def _get_database():
        return getattr(core.souldigger, "db", None)

    def _download_finished(self, _username, _virtual_path, local_path, *_args):

        if local_path and is_enabled() and sdembed.can_embed(local_path):
            self.clean([local_path], SURE_KINDS)

    def read(self, file_paths, callback):
        """callback([SongTags]), of the ones that can be read, in the main thread."""

        def read_songs():
            songs = [song for song in map(read_song, file_paths) if song is not None]
            events.invoke_main_thread(callback, songs)

        core.covers.add_job(read_songs)

    def clean(self, file_paths, kinds, callback=None):
        """callback(SongBatch): see Covers.change_songs."""

        def clean(file_path):
            database = self._get_database()
            old_changes = database.get_cleaned_tags(file_path) if database is not None else None
            is_kept = False

            def remember(changes):
                nonlocal is_kept

                self._remember(file_path, changes)
                is_kept = True

            result, _changes = clean_song(file_path, kinds, remember)

            if is_kept and result != sdembed.DONE and database is not None:
                # In the end the song couldn't change
                try_to_save(database.set_cleaned_tags, file_path, old_changes)

            return result

        core.covers.stop_waiting(RESTORE, file_paths)
        core.covers.change_songs(CLEAN, file_paths, clean, callback)

    def _remember(self, file_path, changes):
        """Raises an error if it can't be saved: nothing is cleaned that couldn't be put back."""

        database = self._get_database()

        if database is None:
            return

        # Cleaned twice: what was there at first is what comes back
        old_values = {key: (key, old_value, new_value)
                      for key, old_value, new_value in json.loads(database.get_cleaned_tags(file_path) or "[]")}

        for key, old_value, new_value in changes:
            if key in old_values and _is_same_value(old_values[key][2], old_value):
                old_value = old_values[key][1]

            old_values[key] = (key, old_value, new_value)

        database.set_cleaned_tags(file_path, json.dumps(list(old_values.values()), ensure_ascii=False))
        events.invoke_main_thread(self._forget_cleaned_paths)

    def _forget_cleaned_paths(self):
        self._cleaned_paths = None

    def get_restorable(self, file_paths):
        """Those that were cleaned, or that will be when they're free."""

        database = self._get_database()

        if database is None:
            return []

        if self._cleaned_paths is None:
            self._cleaned_paths = database.get_cleaned_paths()

        if not self._cleaned_paths:
            return []

        return [file_path for file_path in file_paths if database.normalize_path(file_path) in self._cleaned_paths]

    def restore(self, file_paths, callback=None):

        def restore(file_path):
            database = self._get_database()

            try:
                changes = json.loads(database.get_cleaned_tags(file_path) or "[]")
                result = restore_song(file_path, changes) if changes else NOTHING

                if result in {sdembed.DONE, NOTHING}:
                    try_to_save(database.set_cleaned_tags, file_path, None)
                    events.invoke_main_thread(self._forget_cleaned_paths)

            except (DatabaseError, sqlite3.Error, ValueError) as error:
                log.add_debug("Tags: %s can't be put back: %s", (file_path, error))
                return sdembed.FAILED

            return result

        core.covers.stop_waiting(CLEAN, file_paths)
        core.covers.change_songs(RESTORE, file_paths, restore, callback)


def get_common(values):
    """The value that most songs have."""

    counter = Counter(value for value in values if value)
    return counter.most_common(1)[0][0] if counter else ""
