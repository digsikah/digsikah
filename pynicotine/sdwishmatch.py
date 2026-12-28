# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Whether the name of something shared is what a wish asks for. "Home" isn't "Home Alone", "Led Zeppelin II" isn't
"Led Zeppelin", and a film isn't its trailer.

A name is read in parts ("Artist - 1997 - Album - 03 - Song"), and the title has to be one of them, without other words
beside it than those that people add: numbers, years, formats, editions… The answer has three values, because names
don't always say it all: what is only LIKELY is shown as found, but it's never downloaded by itself."""

import re
import unicodedata

from pynicotine.sdversions import CUTS
from pynicotine.sdversions import OTHER_VERSIONS
from pynicotine.sdversions import split_version
from pynicotine.sdversions import version_matches

NO = 0
LIKELY = 1
SURE = 2

MAX_NAME_LENGTH = 255

VIDEO_EXTENSIONS = {
    "3gp", "avi", "divx", "flv", "m2ts", "m4v", "mkv", "mov", "mp4", "mpeg", "mpg", "ogm", "ogv", "rmvb", "ts", "vob",
    "webm", "wmv"
}
COMIC_EXTENSIONS = {"cb7", "cbr", "cbt", "cbz"}
BOOK_EXTENSIONS = COMIC_EXTENSIONS | {
    "azw", "azw3", "chm", "djvu", "doc", "docx", "epub", "fb2", "kfx", "lit", "mobi", "odt", "pdf", "prc", "rtf"
}

_NOT_WORD = re.compile(r"[\W_]+")
_BRACKETS = re.compile(r"[\(\[\{]([^\)\]\}]*)[\)\]\}]")
_GUEST_BRACKETS = re.compile(r"[\(\[]\s*(?:feat|ft|featuring|with|prod)\b[^\)\]]*[\)\]]", re.IGNORECASE)
_SEPARATOR = re.compile(r"\s+[-–—]+\s*|\s*[-–—]+\s+|\s*[–—]+\s*|:\s+|_\s+|_-+_|\s*[|~•]\s*")
_PEOPLE_SEPARATOR = re.compile(r"\s*[&,;+/]\s*|\s+(?:feat|ft|featuring|vs|with|and|x)\b\.?\s*", re.IGNORECASE)
_NUMBER = re.compile(r"^(?:[a-d]?\d{1,3}|(?:19|20)\d\d)$")
_YEAR = re.compile(r"^(?:19|20)\d\d$")
# "320kbps", "2cd", "cd1", "24bit", "25th"
_AMOUNT = re.compile(r"^(?:v\d|\d+(?:th|st|nd|rd|cds?|lps?|bits?|khz|kbps|k|p|fps)|(?:cd|dvd|disc|disk|lp)\d+)$")
_AUDIO_NUMBERS = {"16", "24", "32", "44", "48", "88", "96", "128", "160", "176", "192", "224", "256", "320"}
_ROMAN = {"ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"}
_PART_WORDS = {"part", "parts", "pt", "pts"}
_PART = re.compile(r"\b(?:pts?|parts?|vol|volumes?|no|chapter|act)[\s._]*(\d{1,2}|[ivx]+|one|two|three|four|five)\b")
_PART_NUMBERS = {word: str(number) for words in (
    ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"), ("one", "two", "three", "four", "five"))
    for number, word in enumerate(words, start=1)}

_ARTICLES = {"the", "el", "la", "els", "les", "los", "las", "le", "l", "der", "die", "das"}
_JOINERS = {"and"}
_GUESTS = {"feat", "ft", "featuring", "with", "prod"}

# What people add after the title of a song or an album, or instead of an artist
_FILLERS = {
    "aac", "album", "anniversary", "audio", "bit", "bonus", "box", "by", "cbr", "cd", "cds", "clean", "complete",
    "deluxe", "digipak", "digital", "disc", "disk", "dsd", "edition", "ep", "expanded", "explicit", "flac", "full",
    "hd", "hq", "immersion", "japan", "japanese", "kbit", "kbps", "khz", "limited", "lossless", "lp", "lyrics",
    "m4a", "master", "mfsl", "mono", "mp3", "official", "ogg", "ost", "original", "promo", "quality", "reissue",
    "remaster", "remastered", "retail", "rip", "sacd", "set", "side", "single", "special", "stereo", "track",
    "tracks", "va", "various", "artists", "vbr", "version", "vinyl", "wav", "web", "www", "com"
}
_FILLERS_BEFORE = {"cd", "disc", "disk", "flac", "mp3", "ost", "side", "track", "va"}
_ARTIST_FILLERS = _FILLERS | {
    "albums", "band", "collection", "discografia", "discographie", "discography", "ensemble", "group", "live", "music",
    "orchestra", "quartet", "quintet", "septet", "sextet", "singles", "songs", "studio", "the", "trio"
}
_SINGLE = {"cdm", "cds", "maxi", "single", "singles"}

# Someone else playing it
_IMITATIONS = {"karaoke", "tribute", "tributo", "lullaby", "lullabies", "nightcore", "ringtone", "ringtones"}
_LIVE_FOLDER = re.compile(
    r"[\(\[][^\)\]]*\b(?:live|en directo|en vivo|ao vivo|dal vivo|en directe|en concert)\b[^\)\]]*[\)\]]|"
    r"\blive\s+(?:at|in|from|on|@|(?:19|20)\d\d)(?:\s|$)|\s(?:live|en directo|en vivo|ao vivo|dal vivo|en directe)\s*$|"
    r"^live$|\b(?:unplugged|(?:bbc|peel|radio)\s+sessions?|bootlegs?)\b")
_OTHER_FOLDER = re.compile(r"\b(?:acoustic|instrumentals?|demos)\b")

# In the name of an album, the words that make it another record
_OTHER_ALBUM = {"acoustic", "bootleg", "demo", "demos", "directo", "instrumental", "live", "remix", "remixed",
                "remixes", "unplugged", "vivo"}

# After the title of a film, a series, a book…
_OTHER_FILLERS = _FILLERS | {
    "aka", "bdrip", "bluray", "blu", "brrip", "cam", "cap", "capitol", "capitulo", "castellano", "catala",
    "catalan", "chapter", "cut", "cd", "director", "directors", "dl", "dual", "dubbed", "dvd", "dvdrip", "ebook",
    "en", "eng", "english", "ep", "episode", "espanol", "extended", "final", "french", "fre", "german", "h264",
    "h265", "hdr", "hdtv", "hevc", "ita", "italian", "multi", "novel", "remux", "s", "saison", "season", "seasons",
    "serie", "series", "spa", "spanish", "stagione", "staffel", "sub", "subs", "subbed", "temporada", "temporades",
    "temporadas", "theatrical", "uhd", "uncut", "unrated", "vo", "vose", "vost", "vostfr", "webrip", "x264", "x265",
    "xvid", "divx", "a", "h", "x"
}
_VOLUMES = {"book", "issue", "libro", "llibre", "numero", "t", "tom", "tome", "tomo", "vol", "volum", "volume"}
_CHAPTER = re.compile(r"^(?:s\d{1,2}(?:e\d{1,3})*|(?:ep?|cap|t|v|vol)\d{1,3}|\d{1,2}x\d{1,3}|0\d{1,2}|\d{2,3})$")

# About it, but not it
_ABOUT = {
    "extras", "featurette", "gameplay", "interview", "karaoke", "making", "ost", "review", "sample", "soundtrack",
    "teaser", "trailer", "trailers", "walkthrough"
}
_CLIP = re.compile(r"\b(?:official|music|lyrics?)\s+(?:music\s+)?video\b|\b(?:video\s?clip|clip)\b")


def plain(text):
    """Without case or accents: "Björk" and "bjork" are the same."""

    text = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in text if not unicodedata.combining(char))


def _split(text):
    return [word for word in _NOT_WORD.split(plain(text)) if word and word not in _JOINERS]


def title_tokens(title):
    """The words of a title in their order, without what's in brackets unless there's nothing else."""

    base_title = split_version(title)[0]
    return _split(_BRACKETS.sub(" ", base_title)) or _split(base_title)


def _is_tight(name):
    """"miles_davis-bitches_brew-1970": without spaces, where a dash is always a separator."""
    return " " not in name and "-" in name


def _get_segments(name):

    name = _BRACKETS.sub("" if _is_tight(name) else " ", name).strip()
    segments = [_split(part) for part in (name.split("-") if _is_tight(name) else _SEPARATOR.split(name))]
    return [segment for segment in segments if segment]


def _drop_group(name, segments, last):
    """Without who made the copy, at the end: "03-artist-song-grp", "Film.1979.x264-GRP". last: where the title ends."""

    if _is_tight(name) and len(segments) - 1 > last and len(segments[-1]) == 1:
        return segments[:-1]

    return segments


def _find(segments, title):
    """[(index of the first segment, index of the last, word before, word after)] of each time the title is there."""

    words = [(word, index) for index, segment in enumerate(segments) for word in segment]
    found = []

    for start in range(len(words) - len(title) + 1):
        end = start + len(title)

        if [word for word, _index in words[start:end]] != title:
            continue

        first, last = words[start][1], words[end - 1][1]
        before = words[start - 1][0] if start and words[start - 1][1] == first else None
        after = words[end][0] if end < len(words) and words[end][1] == last else None
        found.append((first, last, before, after))

    return found


def _is_filler(word, fillers=frozenset(_FILLERS)):
    return word in fillers or _NUMBER.match(word) is not None or _AMOUNT.match(word) is not None


def _is_content(segment, artist):
    """If a part of a name says something: not the artist, a number, a format or a version."""

    if all(word in artist or word in _GUESTS or _is_filler(word) for word in segment):
        return False

    # "Someone Remix", "Radio Edit": which version it is, is looked at apart
    return not {"mix", "remix", "rmx", "edit", "version", "remaster", "remastered"} & set(segment)


def _fits_beside(before, after, artist, full_title, segment):
    """If the words beside the title are only what people add to it."""

    if before is not None and before not in _ARTICLES | _FILLERS_BEFORE | artist | full_title \
            and not _NUMBER.match(before) and not _AMOUNT.match(before):
        return False

    if after is None or after in artist or after in full_title or after in _GUESTS or after in OTHER_VERSIONS:
        return True

    if after in _ROMAN:
        return False

    if after in _PART_WORDS:
        # Which one it is, is looked at apart
        return True

    if after.isdigit():
        # "Greatest Hits 2" is another one
        return _YEAR.match(after) is not None or after in _AUDIO_NUMBERS

    if _is_filler(after):
        return True

    # "Home Radio Edit", but not "Home Video". "Home Someone Remix" is for version_matches to say
    return bool({"mix", "remix", "rmx", "edit", "version", "bootleg", "rework"} & set(segment))


def _get_part(text):

    match = _PART.search(plain(text))
    return _PART_NUMBERS.get(match.group(1), match.group(1).lstrip("0")) if match else None


def _split_path(path):
    """Nothing if a name is longer than any system lets it be: only someone who wants to stop the program shares it, and
    a dash every few letters takes longer and longer to look at."""

    parts = [part for part in path.replace("/", "\\").split("\\") if part and not part.startswith("@@")]
    return parts if all(len(part) <= MAX_NAME_LENGTH for part in parts) else []


def _match_artist(names, artist, title):
    """The artist on its own in one of the names. "On Air" isn't Air, and it may not be "Pink Floyd Tribute Band"."""

    artist = frozenset(_split(artist))

    if not artist:
        return SURE

    if not artist <= {word for name in names for word in _split(name)}:
        return NO

    known_words = artist | title

    for name in names:
        name = _BRACKETS.sub("" if _is_tight(name) else " ", name).strip()
        segments = _SEPARATOR.split(name)

        if _is_tight(name):
            # The dash may also be in the name of the artist: "jay-z-99_problems"
            pieces = name.split("-")
            segments = [" ".join(pieces[start:end]) for start in range(len(pieces))
                        for end in range(start + 1, len(pieces) + 1)]

        for segment in segments:
            for piece in (segment, *_PEOPLE_SEPARATOR.split(segment)):
                words = set(_split(piece))

                if artist <= words and all(
                        word in known_words or _is_filler(word, _ARTIST_FILLERS) for word in words):
                    return SURE

    return LIKELY


def _match_loose_title(segments, title):
    """Written by hand without a dash, "papa gumbo one day" has the artist too: every part has to be made of it."""

    title = set(title)
    content = [segment for segment in segments if _is_content(segment, frozenset())]

    return bool(content) and title <= {word for segment in segments for word in segment} and all(
        word in title or _is_filler(word) for segment in content for word in segment)


def _match_song_title(name, folder_words, artist, title):

    segments = _get_segments(name)
    tokens = title_tokens(title)
    full_title = frozenset(_split(title))
    result = NO

    if not tokens:
        return NO

    found = _find(segments, tokens)

    if not found and tokens[-1] in OTHER_VERSIONS | {"edit", "mix", "version"}:
        # "One Day Someone Remix" is also "One Day (Someone Remix)"
        segments = _get_segments(re.sub(r"[\(\)\[\]{}]", " ", _GUEST_BRACKETS.sub(" ", name)))
        found = _find(segments, tokens)

    for first, last, before, after in found:
        if not _fits_beside(before, after, artist, full_title, segments[last]):
            continue

        earlier = [segment for segment in segments[:first] if _is_content(segment, artist)]

        if any(_is_content(segment, artist) and not set(segment) <= folder_words
               for segment in _drop_group(name, segments, last)[last + 1:]):
            # "Daft Punk - Discovery - 03 - Digital Love" isn't the song Discovery
            continue

        strangers = [segment for segment in earlier if not set(segment) <= folder_words and not artist & set(segment)]

        if set(tokens) <= artist and len(found) == 1 and strangers:
            # "Iron Man - Black Sabbath" isn't the song Black Sabbath
            continue

        if any(artist <= set(segment) for segment in segments[:first]):
            strangers = []

        # Another name before the title may be of someone else who plays it
        result = max(result, LIKELY if strangers and artist else SURE)

    if not result and not artist and _match_loose_title(segments, tokens):
        return SURE

    return result


def match_song(file_path, artist, title):
    """How sure it is that a file is a song."""

    parts = _split_path(file_path)

    if not parts:
        return NO

    name = parts[-1].rpartition(".")[0] or parts[-1]
    folder_name = parts[-2] if len(parts) >= 2 else ""
    folder_words = {word for part in parts[:-1] for word in _split(part)}
    artist_words = frozenset(_split(artist))
    full_title = frozenset(_split(title))
    wanted_live = bool(full_title & {"live", "directo", "vivo", "unplugged"})
    live_folder = _LIVE_FOLDER.search(plain(folder_name)) is not None and _split(folder_name) != _split(artist)

    result = min(_match_song_title(name, folder_words, artist_words, title),
                 _match_artist(parts[:-1] + [name], artist, full_title))

    if not result:
        return NO

    # In a live album, the songs seldom say that they are
    if not version_matches(f"{name} (Live)" if wanted_live and live_folder else name, artist, title,
                           folder_words):
        return NO

    if _IMITATIONS & (folder_words | set(_split(name))) - artist_words - full_title:
        return NO

    part, wanted_part = _get_part(name), _get_part(title)

    if part != wanted_part and part is not None:
        if wanted_part is not None:
            return NO

        # "Shine On You Crazy Diamond" is only in parts
        result = LIKELY

    if (live_folder and not wanted_live) or (
            _OTHER_FOLDER.search(plain(folder_name)) and not _OTHER_FOLDER.search(plain(title))):
        result = LIKELY

    return result


def match_album(folder_path, artist, title, name, is_album=False):
    """How sure it is that a folder is a record. name: that of its folder, without the one of a disc. is_album: a
    single with the same name isn't."""

    parts = _split_path(folder_path)
    tokens = title_tokens(title)

    if not parts or not tokens:
        return NO

    segments = _get_segments(name)
    artist_words = frozenset(_split(artist))
    full_title = frozenset(_split(title))
    name_words = set(_split(name))
    result = NO

    found = [place for place in _find(segments, tokens)
             if _fits_beside(place[2], place[3], artist_words, full_title, segments[place[1]])]

    for first, last, _before, _after in found:
        others = [segment for index, segment in enumerate(_drop_group(name, segments, last))
                  if not first <= index <= last and _is_content(segment, artist_words)]
        has_artist = artist_words <= {word for segment in segments for word in segment}
        level = SURE

        if set(tokens) <= artist_words and len(found) == 1:
            # "Led Zeppelin - Houses of the Holy" isn't the album Led Zeppelin
            if others:
                continue

            wanted_words = {word for word in full_title - set(tokens) if not _is_filler(word)}
            other_words = {word for word in name_words - set(tokens) - artist_words if not _is_filler(word)}

            if wanted_words and other_words and not wanted_words & other_words:
                # "Weezer (Green Album)" isn't "Weezer (Blue Album)"
                continue

            if not artist_words <= {word for part in parts[:parts.index(name)] for word in _split(part)}:
                # It may be a folder with some of their songs
                level = LIKELY

        elif others and not (has_artist and all(segments.index(segment) < first for segment in others)):
            level = LIKELY

        result = max(result, level)

    if not result and not artist_words and _match_loose_title(segments, tokens):
        result = SURE

    if not result:
        return NO

    if _get_part(name) not in {None, _get_part(title)}:
        return NO

    if (_IMITATIONS | (_SINGLE if is_album else set())) & name_words - artist_words - full_title:
        return NO

    if full_title & _OTHER_ALBUM != (name_words - (artist_words - full_title)) & _OTHER_ALBUM:
        return NO

    return min(result, _match_artist(parts, artist, full_title))


def keep_album_version(name, clean_name):
    """clean_name (without brackets) with what makes it another record in that name: "The Wall (Demos)"."""

    versions = [text.strip() for text in _BRACKETS.findall(name)
                if set(_split(text)) & (_OTHER_ALBUM | _SINGLE) or _get_part(text)]
    return " ".join([clean_name] + [f"({version})" for version in versions])


def is_live_album(folder_path):

    parts = _split_path(folder_path)
    return bool(parts) and _LIVE_FOLDER.search(plain(parts[-1])) is not None


def is_cut(name, title):
    """A radio edit or an extended mix that wasn't asked for: the song as it is goes before."""

    words = set(_split(name)) - set(_split(title))
    return bool(words & (CUTS - {"main", "long", "short", "single", "video", "vocal", "club"}))


# What isn't music #

def _match_other_title(name, artist, title, extension):

    segments = _get_segments(name)
    tokens = _split(_BRACKETS.sub(" ", title)) or _split(title)
    full_title = frozenset(_split(title))
    is_book = extension in BOOK_EXTENSIONS
    is_video = extension in VIDEO_EXTENSIONS
    result = NO

    if not tokens:
        return NO

    for first, last, before, after in _find(segments, tokens):
        if before is not None and before not in _ARTICLES | artist | full_title and not _is_filler(before):
            continue

        is_chapter = after is not None and _CHAPTER.match(after) is not None and not _YEAR.match(after)
        level = SURE

        if after is not None and not is_chapter and after not in artist and after not in full_title \
                and not _YEAR.match(after):
            if after == "part" and _get_part(name) == "1":
                level = LIKELY

            elif after in _VOLUMES:
                if is_video:
                    continue

            elif after.isdigit():
                # "Toy Story 2" isn't Toy Story; a comic is numbered like this
                if extension not in COMIC_EXTENSIONS:
                    continue

            elif after in _ROMAN or not (after in _OTHER_FILLERS or _AMOUNT.match(after)):
                continue

        def is_content(segment):
            return not all(word in artist or word in _OTHER_FILLERS or word in _VOLUMES or _is_filler(word)
                           or _CHAPTER.match(word) for word in segment)

        earlier = any(is_content(segment) for segment in segments[:first])
        rest = _drop_group(name, segments, last)[last + 1:]
        later = any(is_content(segment) for segment in rest)
        is_numbered = is_chapter or after in _VOLUMES or any(
            (word.isdigit() or _CHAPTER.match(word)) and not _YEAR.match(word) for segment in rest for word in segment)

        if later and is_book and extension not in COMIC_EXTENSIONS and is_numbered:
            # "Dune 02 - Dune Messiah": the title is the name of the whole series
            continue

        if (later and not is_numbered) or (earlier and is_video):
            # "Star Wars - A New Hope", "Prince - Purple Rain.mp4"
            level = LIKELY

        result = max(result, level)

    return result


def match_other_file(file_path, artist, title):
    """How sure it is that a file is a film, a book, a chapter…"""

    parts = _split_path(file_path)

    if not parts:
        return NO

    name, _dot, extension = parts[-1].rpartition(".")
    extension = extension.lower()
    artist_words = frozenset(_split(artist))
    words = set(_split(name))
    result = min(_match_other_title(name, artist_words, title, extension),
                 _match_artist(parts[:-1] + [name], artist, frozenset(_split(title))))

    if not result or _ABOUT & words - set(_split(title)):
        return NO

    if extension in VIDEO_EXTENSIONS:
        if not artist_words and _CLIP.search(_NOT_WORD.sub(" ", plain(name))):
            return NO

        if artist_words and OTHER_VERSIONS & words - artist_words - set(_split(title)):
            # The video of a song, live or by someone else
            return LIKELY

    return result


def match_other_folder(folder_path, artist, title, is_season=False):
    """is_season: "Twin Peaks\\Season 1", where the title is in the folder above."""

    parts = _split_path(folder_path)

    if not parts:
        return NO

    artist_words = frozenset(_split(artist))
    result = NO

    for name in parts[-1:-3 if is_season else -2:-1]:
        if not _ABOUT & set(_split(name)) - set(_split(title)):
            result = max(result, _match_other_title(name, artist_words, title, ""))

    return min(result, _match_artist(parts, artist, frozenset(_split(title))))
