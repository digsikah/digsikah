# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The albums and the loose songs of "Your collection", as its page shows them: what each one is, how they are put
together and how they are found. Without GTK, so it can be tested on its own; the page is in
gtkgui/sdcollectionpage."""

import os
import re
import time

from collections import Counter
from datetime import date
from datetime import timedelta
from typing import NamedTuple

from pynicotine.sdcollection import DISC_IN_TITLE_PATTERN
from pynicotine.sdcollection import get_album_folder
from pynicotine.sdcollection import group_albums
from pynicotine.sdfind import fold
from pynicotine.sdgenres import group_genres
from pynicotine.sdstats import NO_TAGS
from pynicotine.sdstats import get_album_artist
from pynicotine.sdstats import get_song_title
from pynicotine.sdstats import get_spellings
from pynicotine.sdtitles import format_artist
from pynicotine.sdtitles import is_same_artist

_WORD_PATTERN = re.compile(r"[^\W_]+(?:[·'’][^\W_]+)*")

# Where shops and programs put what fits nowhere else: two artists in them may have nothing in common
_VAGUE_GENRES = {
    "world", "world music", "worldmusic", "world ethnic", "ethnic", "international", "folk world country",
    "musica del mon", "musiques del mon", "musica del mundo", "musicas del mundo", "musique du monde",
    "musiques du monde", "weltmusik", "musica dal mondo", "etnica",
    "other", "others", "misc", "miscellaneous", "various", "general", "unknown", "unknown genre", "genre", "music",
    "none", "undefined", "unclassifiable", "altres", "otros", "otro", "autre", "autres", "andere", "sonstige", "altro"
}
_GENRE_WORD = re.compile(r"\w+")

YEARS, GENRES, RECENT, PLAYED = GROUPINGS = ("years", "genres", "recent", "played")
THIS_WEEK, THIS_MONTH, EARLIER = ("week", "month", "earlier")  # the sections by date
LATELY, LONG_AGO, NEVER_PLAYED = ("lately", "long_ago", "never")  # and by what you listen to
LATELY_DAYS = 90
NAME = "name"
ARTIST_ORDERS = (NAME, GENRES, RECENT)
_NAME_SEPARATOR = re.compile(r"\s*[,;&]\s*|\s+(?:feat|ft|featuring|with|vs)\b\.?\s*", re.IGNORECASE)
# Whoever is in "Ixindamix + La Terrorista", "The Geek x Vrv" or "Panda Dub meets Jamma Dim". After "and" there can be
# half a name ("Florence and the Machine"), so there only the first one counts
_COLLABORATION = re.compile(rf"{_NAME_SEPARATOR.pattern}|\s*\+\s*|\s+/\s+|\s+(?:x|versus|meets)\s+", re.IGNORECASE)
_AND = re.compile(r"\s+(?:and|y|i|e|et|und|con|amb|avec|mit)\s+", re.IGNORECASE)
_FEATURING = re.compile(r"\s*[\[(]?(?<!\w)(?:feat|ft|featuring)\b\.?\s*", re.IGNORECASE)
_JOINER = re.compile(r"\s*[,;/+&]\s*|\s+[\[(]?(?:feat|ft|featuring)\b\.?\s*"
                     r"|\s+[\[(]?(?:with|vs|versus|meets|and|x|y|i|e|et|und|con|amb|avec|mit)\b\.?\s+")
_JOINER_AT_END = re.compile(rf"(?:{_JOINER.pattern})$")
_TITLE_CREDITS = re.compile(r"[(\[]|\s[-–]\s|\s(?:feat|ft|featuring|with|amb|con)\b")
_WORD = re.compile(r"\w+")
_SIGNS_AT_START = re.compile(r"^[\W_]+")
_IN_BRACKETS = re.compile(r"\s*[(\[][^()\[\]]*[)\]]")
MAX_COVER_SONGS = 24  # looked at, for the four covers of a pile
MIN_GENRE_ITEMS = 3  # with fewer, a genre goes to "Other genres": rows of one cover are mostly gaps
MIN_FAMILIES = 3     # with fewer, the page goes by genres: all of it would be in one or two sections
NO_NAME_RANK = 7  # of what a search only finds by its genre or its year
VARIOUS = "V.A."  # whose a compilation is, in any language; its whole name goes under the pointer
_VARIOUS_NAMES = ("various artists", "varios artistas", "diversos artistes")
_VARIOUS_ALIASES = r"v\.?a\.?"
MIN_VARIOUS_LETTERS = 4  # "vari" is on its way to "various artists"; with fewer it can be anything


class CollectionItem(NamedTuple):
    """An album, or a song that isn't of any."""

    file_paths: tuple
    folder_path: str
    title: str
    artist: str              # "" for a compilation, or when the tags don't say it
    is_compilation: bool
    year: "int | None"
    genre: str
    added_at: float
    is_song: bool
    sort_name: str           # the artist, without case or accents
    search_text: str
    album_title: str = ""    # of a song that is in one

    @property
    def key(self):
        return self.is_song, self.file_paths[0]

    # What the cover is read from, as sdstats.Album

    @property
    def cover_kind(self):
        return "song" if self.is_song else "album"

    @property
    def file_path(self):
        return self.file_paths[0]

    @property
    def folder_paths(self):
        return tuple(sorted({os.path.dirname(file_path) for file_path in self.file_paths} | {self.folder_path}))


class PileItem(NamedTuple):
    """The loose songs of a genre or of a decade, that open and play as if they were an album. The pages ask it the same
    as a CollectionItem."""

    title: str
    grouping: str
    name: object             # as in Section
    songs: tuple             # (CollectionItem, ...)
    file_paths: tuple
    first_songs: tuple = ()  # what its cover is made from, if it isn't the order of its songs

    artist = album_title = sort_name = genre = folder_path = ""
    folder_paths = ()
    is_song = False
    is_compilation = True
    cover_kind = "pile"
    year = None

    @property
    def key(self):
        return "pile", self.grouping, self.name

    @property
    def file_path(self):
        return self.file_paths[0]

    @property
    def cover_songs(self):
        """What its cover is made from: one song by each artist first, so that it isn't four times the same one."""

        firsts, others, artists = [], [], set()

        for song in self.first_songs or self.songs:
            (others if song.sort_name in artists else firsts).append(song)
            artists.add(song.sort_name)

        return (firsts + others)[:MAX_COVER_SONGS]


class ListItem(PileItem):
    """One of your lists, in the order it's shown and played. name: its id. It can be empty."""

    __slots__ = ()
    is_compilation = False

    @property
    def key(self):
        # With other songs, it has another cover
        return "list", self.name, tuple(song.file_path for song in self.cover_songs)

    @property
    def file_path(self):
        return self.file_paths[0] if self.file_paths else ""

    @property
    def search_text(self):
        return fold(self.title)[0]


class ArtistItem(NamedTuple):
    """An artist of the collection, with what their page counts."""

    name: str
    genre: str
    num_albums: int
    num_songs: int           # the ones that aren't in those albums
    added_at: float          # the last thing of theirs that came
    sort_name: str
    search_text: str

    cover_kind = "artist"
    is_song = False
    is_compilation = False
    year = None

    @property
    def key(self):
        return "artist", self.sort_name

    @property
    def title(self):
        return self.name


class Section(NamedTuple):
    """A decade, a genre... name: 2010, "Dub", None for what has no year or for the other genres."""

    name: object
    items: list


def _split_names(artist):
    """Each of the names in "Mak & Sak, Xana" or "A feat. B"."""
    return [name for name in _NAME_SEPARATOR.split(artist or "") if name]


def _get_names(artist):
    return {fold(name)[0] for name in _split_names(artist)}


def split_guests(artist, main_artist):
    """Who is in a song with its main artist: "Quinto" for "Malifeta & Quinto", if the main one is Malifeta. "" if
    there's nobody else, None if the main one isn't there. The main one has to be there whole, and what is left isn't
    taken apart: "Amadou & Mariam" is one guest as well as two."""

    folded, positions = fold(artist or "")
    main_name = fold(main_artist or "")[0].strip()

    for match in re.finditer(re.escape(main_name), folded) if main_name else ():
        before, after = folded[:match.start()], folded[match.end():]
        left, right = _JOINER_AT_END.search(before), _JOINER.match(after)

        if (before.strip() and not left) or (after.strip() and not right):
            # Inside a longer name
            continue

        ends = (0, left.start() if left else 0), (match.end() + right.end() if right else len(folded), len(folded))
        guests = []

        for start, end in ends:
            text = artist[positions[start]:positions[end - 1] + 1] if start < end else ""
            text = _FEATURING.sub(", ", text).strip(" ,;")

            for opening, closing in ("()", "[]"):
                if text.count(closing) > text.count(opening):
                    text = text.replace(closing, "")

            if text:
                guests.append(text)

        return ", ".join(guests)

    return None


def get_song_artists(song, album):
    """(artist, guests) of a song of an album, each one "" unless it says something new. The artist, whole, when it
    isn't the one of the album: in a compilation, always. The guests, without the artist of the album or whoever is
    already in the title: "Lluitaré (feat. Xana)"."""

    if album.is_compilation or not album.artist:
        return song.artist or "", ""

    def is_in(name, text):
        return re.search(rf"(?<!\w){re.escape(fold(name)[0])}(?!\w)", text)

    title = fold(song.title)[0]
    guests = split_guests(song.artist, album.artist)

    if guests is None:
        is_new = any(not is_in(name, title) for name in _get_names(song.artist) - _get_names(album.artist))
        return song.artist if is_new else "", ""

    # Where a title says who is in the song. "Quinto", by Malifeta and Quinto, doesn't
    credits_match = _TITLE_CREDITS.search(title)
    title_credits = title[credits_match.start():] if credits_match else ""

    if guests and is_in(guests, title_credits):
        return "", ""

    names = [name for name in _NAME_SEPARATOR.split(guests) if name]
    new_names = [name for name in names if not is_in(name, title_credits)]
    return "", guests if len(new_names) == len(names) else ", ".join(new_names)


def _most_common(values):

    found = Counter(value for value in values if value).most_common(1)
    return found[0][0] if found else None


def _create_item(file_paths, folder_path, title, artist, is_compilation, tags, dates, genres, is_song):

    artist = format_artist(artist)
    year = _most_common(file_tags.year for file_tags in tags)
    genre = _most_common(file_tags.genre for file_tags in tags) or ""
    genre = genres.get(genre.casefold(), genre)
    known_dates = [dates[file_path] for file_path in file_paths if file_path in dates]

    return CollectionItem(
        tuple(file_paths), folder_path, title, artist, is_compilation, year, genre, min(known_dates, default=0),
        is_song, fold(artist)[0], fold(" ".join((title, artist, str(year or ""), genre)))[0])


def create_items(albums, loose, tags, dates):
    """(albums, loose songs), from what sdcollection.group_albums returned. tags: {path: FileTags}, dates: {path: when
    it got to this disk}."""

    genres = get_spellings(file_tags.genre for file_tags in tags.values())
    album_items = []
    song_items = []

    for folder_path, file_paths in albums:
        file_paths = sorted(file_paths)
        album_tags = [tags.get(file_path) or NO_TAGS for file_path in file_paths]
        titles = {file_tags.album for file_tags in album_tags if file_tags.album}
        title = _most_common(file_tags.album for file_tags in album_tags) or os.path.basename(folder_path)

        if len(titles) > 1:
            # "Title (CD 1)" and "Title (CD 2)"
            title = DISC_IN_TITLE_PATTERN.sub("", title).strip() or title

        album_items.append(_create_item(
            file_paths, folder_path, title, *get_album_artist(album_tags), album_tags, dates, genres, False))

    for file_path in loose:
        file_tags = tags.get(file_path) or NO_TAGS
        title = get_song_title(file_path, file_tags.artist, file_tags.title)

        if title != file_tags.title and file_tags.artist and " - " in title:
            # "A - Title" and "A, B - Title", when the tag says "A; B"
            start, _separator, rest = title.partition(" - ")
            words = set(re.findall(r"\w+", start.casefold()))

            if words and words.issubset(re.findall(r"\w+", file_tags.artist.casefold())):
                title = rest.strip() or title

        song_items.append(_create_item(
            (file_path,), os.path.dirname(file_path), title, file_tags.artist, False, [file_tags], dates, genres, True))

    return album_items, song_items


def create_folder_album(folder_path, file_paths, tags):
    """The album a folder is, when everything inside it is that album, in one folder or in one for each disc. None for a
    bit of everything, a folder of albums, one of the discs, or songs whose tags don't say it. As create_items."""

    albums, loose = group_albums({path: (tags.get(path) or NO_TAGS).album for path in file_paths})

    if loose or len(albums) != 1 or albums[0][0] != folder_path.rstrip("\\/"):
        return None

    return create_items(albums, loose, tags, {})[0][0]


class ArtistSong(NamedTuple):
    """A song that isn't in an album of the artist: a loose one, or one inside of an album of others."""

    file_path: str
    title: str
    artist: str
    item: CollectionItem


class ArtistTitles(NamedTuple):
    """An artist of the collection, and what tells who they are."""

    name: str
    genres: set
    albums: list
    songs: list


def create_artist_items(albums, songs, song_artists, song_titles):
    """[ArtistItem], by name. song_titles: {path: what its tag says}. Their numbers are those of find_artist_music, that
    for hundreds of artists, one by one, would take seconds: here each text is compared only with the artists that share
    a word with it."""

    artists = {fold(artist.name)[0]: artist.name for artist in list_artists(albums, songs, song_artists)}
    names = {key: _get_names(name) for key, name in artists.items()}
    by_word = {}

    for key in artists:
        by_word.setdefault(_get_first_word(key), []).append(key)

    known = {}

    def find_in(text):
        """The artists that are in this text."""

        if text not in known:
            folded = fold(text or "")[0]
            words = {"", *_WORD.findall(fold(format_artist(text))[0])}
            text_names = _get_names(format_artist(text))
            # As _is_by_artist(), which only finds the ones whose name is written there
            known[text] = [key for word in words for key in by_word.get(word, ()) if names[key] and (
                names[key] <= text_names
                or key.strip() in folded and split_guests(text, artists[key]) is not None)] if text else []

        return known[text]

    own_albums = {key: [] for key in artists}
    own_songs = {key: {} for key in artists}

    for item in albums:
        owners = [] if item.is_compilation else find_in(item.artist)

        for key in owners:
            own_albums[key].append(item)

        for file_path in item.file_paths:
            song_artist = song_artists.get(file_path)

            for key in find_in(song_artist):
                if key not in owners:
                    own_songs[key].setdefault(
                        fold(get_song_title(file_path, song_artist, song_titles.get(file_path)))[0], item)

    for item in songs:
        for key in find_in(item.artist):
            own_songs[key][fold(item.title)[0]] = item

    found = []

    for key, name in artists.items():
        items = own_albums[key] or list(own_songs[key].values())
        genre = _most_common(item.genre for item in items) or ""
        added_at = max((item.added_at for item in (*own_albums[key], *own_songs[key].values())), default=0)
        found.append(ArtistItem(name, genre, len(own_albums[key]), len(own_songs[key]), added_at, key,
                                fold(f"{name} {genre}")[0]))

    return sorted(found, key=lambda item: item.sort_name)


def list_artists(albums, songs, song_artists):
    """[ArtistTitles], those with more music first. Each one once: who the page of an artist would be about."""

    found = {}
    names = {}
    counts = Counter()
    known = _count_artists(song_artists)

    for item in (*albums, *songs):
        if item.is_compilation or not item.sort_name:
            continue

        if item.artist not in names:
            names[item.artist] = pick_artist(item.artist, song_artists, known)

        name = names[item.artist]
        key = fold(name)[0]
        artist = found.setdefault(key, ArtistTitles(name, set(), [], []))
        artist.genres.add(item.genre)
        (artist.songs if item.is_song else artist.albums).append(item.title)
        counts[key] += len(item.file_paths)

    return [found[key] for key in sorted(found, key=lambda key: (-counts[key], key))]


def count_artist_songs(albums, songs, song_artists):
    """{sort name of an ArtistItem: how many songs are in what is theirs}."""

    names = {}
    counts = Counter()
    known = _count_artists(song_artists)

    for item in (*albums, *songs):
        if item.is_compilation or not item.sort_name:
            continue

        if item.artist not in names:
            names[item.artist] = fold(pick_artist(item.artist, song_artists, known))[0]

        counts[names[item.artist]] += len(item.file_paths)

    return counts


def _count_artists(song_artists):
    """(how many songs by each, how each is written), without case or accents. song_artists: {path: artist}."""

    counts = Counter()
    spellings = {}

    for artist, num_songs in Counter(song_artists.values()).items():
        artist = format_artist(artist)
        key = fold(artist)[0]
        counts[key] += num_songs
        spellings.setdefault(key, Counter())[artist] += num_songs

    return counts, spellings


def _get_usual_spelling(name, known):
    """"Björk" for "BJÖRK", if most of the songs say so. As often, one with capitals, but not only capitals."""

    spellings = known[1].get(fold(name)[0])
    return max(spellings, key=lambda text: (
        spellings[text], text != text.lower(), text != text.upper())) if spellings else name


def pick_artist(text, song_artists, known=None):
    """Who the page of an artist is about, when you come from "KOAN Sound & Asa": KOAN Sound, if you have more by them
    alone than by both, or if what you have by both is little beside it: one record of "FAENNA & Trozos De Groove" and
    two songs of FAENNA. "Mak & Sak" are always two. song_artists: {path: artist}. known: from
    _count_artists(), to ask about many."""

    text = format_artist(text)
    names = [name for name in _COLLABORATION.split(text) if name]
    first_name = _AND.split(names[0])[0] if names else ""
    names = [name for name in (*names, first_name) if name and name != text]
    known = known or _count_artists(song_artists)

    if not names:
        return _get_usual_spelling(text, known)

    counts, spellings = known
    num_together = counts[fold(text)[0]]

    for name in names:
        key = fold(name)[0]

        if counts[key] and counts[key] >= num_together:
            return _get_usual_spelling(name, known)

    # A record together counts as two songs. Only for who is named first, or one song by someone called Status would
    # take "Chase & Status"
    key = next((key for name in (names[0], first_name or names[0]) if counts[key := fold(name)[0]] >= 2), None)

    if key is not None:
        together = spellings[fold(text)[0]]
        folder_paths = {get_album_folder(os.path.dirname(file_path)) for file_path, artist in song_artists.items()
                        if format_artist(artist) in together}

        if counts[key] >= 2 * len(folder_paths):
            return _get_usual_spelling(key, known)

    return _get_usual_spelling(text, known)


def _get_first_word(text):
    found = _WORD.search(text)
    return found.group() if found else ""


def _is_by_artist(text, names, artist):
    """If this artist is in what a tag says. names: from _get_names(), those of the artist."""
    return bool(names) and (names <= _get_names(format_artist(text)) or split_guests(text, artist) is not None)


def get_release_order(year, title):
    """The order of a career: from the first album to the last, and at the end the ones with no known year."""

    return not year, int(year or 0), title.casefold()


def find_artist_music(artist, albums, songs, song_artists, song_titles):
    """(albums, [ArtistSong]) by an artist, alone or with others, from the first to the latest."""

    names = _get_names(format_artist(artist))
    known = {}

    def is_by_artist(text):
        if text not in known:
            known[text] = _is_by_artist(text, names, artist)

        return known[text]

    own_albums = sorted((item for item in albums if not item.is_compilation and is_by_artist(item.artist)),
                        key=lambda item: get_release_order(item.year, item.title))
    own_keys = {item.key for item in own_albums}
    found = [ArtistSong(item.file_path, item.title, item.artist, item) for item in songs if is_by_artist(item.artist)]

    for item in albums:
        if item.key not in own_keys:
            for file_path in item.file_paths:
                song_artist = song_artists.get(file_path)

                if is_by_artist(song_artist):
                    found.append(ArtistSong(
                        file_path, get_song_title(file_path, song_artist, song_titles.get(file_path)),
                        format_artist(song_artist), item))

    # The same song, loose and in a compilation, once
    titles = {}

    for song in found:
        titles.setdefault(fold(song.title)[0], song)

    return own_albums, sorted(titles.values(), key=lambda song: get_release_order(song.item.year, song.title))


def find_artist_appearances(artist, albums, song_artists):
    """[(album, [paths of their songs])]: the compilations and the albums of others where an artist is, from
    the first to the latest. Also with a song that you have loose too."""

    names = _get_names(format_artist(artist))
    known = {}

    def is_by_artist(text):
        if text not in known:
            known[text] = _is_by_artist(text, names, artist)

        return known[text]

    found = []

    for item in albums:
        if not item.is_compilation and is_by_artist(item.artist):
            continue

        if file_paths := [path for path in item.file_paths if is_by_artist(song_artists.get(path))]:
            found.append((item, file_paths))

    return sorted(found, key=lambda appearance: get_release_order(appearance[0].year, appearance[0].title))


def find_artist_transfers(artist, file_paths, transfers):
    """The songs of the history that are by an artist: those you have now, and the ones with their name, wherever they
    were."""

    names = _get_names(format_artist(artist))
    file_paths = set(file_paths)
    known = {}

    def is_by_artist(text):
        if text not in known:
            known[text] = text is not None and _is_by_artist(text, names, artist)

        return known[text]

    return [transfer for transfer in transfers
            if transfer.song is not None and (transfer.song in file_paths or is_by_artist(transfer.artist))]


def is_vague_genre(genre):
    """Whether it says nothing of how it sounds."""
    return " ".join(_GENRE_WORD.findall(fold(genre)[0])) in _VAGUE_GENRES


def find_same_genre(artist, artists):
    """[ArtistItem] of the others whose genre is the one of this artist, those with more music first. None for a genre
    that says nothing of how they sound."""

    sort_name = fold(artist)[0]
    genre = next((item.genre for item in artists if item.sort_name == sort_name), "")

    if not genre or is_vague_genre(genre):
        return []

    return sorted((item for item in artists if item.genre == genre and item.sort_name != sort_name),
                  key=lambda item: (-item.num_albums, -item.num_songs, item.sort_name))


def _split_various(text):
    """(what is left of a folded text without the name of the compilations, if the name is whole): for "va house",
    (["house"], True), and for "vari", ([], False). (None, False) when it isn't in it."""

    names = {*_VARIOUS_NAMES, fold(_("Various artists"))[0]}
    pattern = "|".join((*map(re.escape, names), _VARIOUS_ALIASES))
    rest, num_names = re.subn(rf"(?<!\S)(?:{pattern})(?!\S)", " ", text)

    if num_names:
        return rest.split(), True

    is_start = len(text) >= MIN_VARIOUS_LETTERS and any(name.startswith(text) for name in names)
    return ([] if is_start else None), False


def find_same_album(albums, album):
    """The one of these with the title and the artist of an sdstats.Album, or None. In doubt, none."""

    title = fold(album.title)[0]
    found = [item for item in albums if fold(item.title)[0] == title and (
        item.is_compilation if album.is_compilation else is_same_artist(item.artist, album.artist))]
    return found[0] if len(found) == 1 else None


def find_items(items, text):
    """Those with all the words, wherever they are, without case or accents. The compilations, also by what they are
    called: "VA", "V.A." or the whole name."""

    text = fold(text)[0].strip()
    words = text.split()

    if not words:
        return items

    various_words, _is_whole = _split_various(text)

    return [item for item in items if all(word in item.search_text for word in words) or (
        various_words is not None and item.is_compilation
        and all(word in item.search_text for word in various_words))]


def count_words(items):
    """{word: (as it's written, how many have it)}, of the titles and the artists. For suggest_query()."""

    found = {}

    for item in items:
        for word in set(_WORD_PATTERN.findall(f"{item.title} {item.artist or ''}")):
            folded = fold(word)[0]
            written, num_items = found.get(folded, (word.lower(), 0))
            found[folded] = (written, num_items + 1)

    return found


def _count_changes(word, other, limit):
    """How many letters have to be added, left out, changed or swapped with the next one, or limit + 1 if more."""

    if abs(len(word) - len(other)) > limit:
        return limit + 1

    before, last = None, list(range(len(other) + 1))

    for row, letter in enumerate(word, start=1):
        current = [row]

        for column, other_letter in enumerate(other, start=1):
            cost = min(last[column] + 1, current[column - 1] + 1, last[column - 1] + (letter != other_letter))

            if row > 1 and column > 1 and letter == other[column - 2] and word[row - 2] == other_letter:
                cost = min(cost, before[column - 2] + 1)

            current.append(cost)

        if min(current) > limit:
            return limit + 1

        before, last = last, current

    return last[-1]


def suggest_query(items, words, text):
    """What you may have wanted to write when nothing is found: each word that nothing has, as the most alike there is.
    None if there's none, or if nothing would be found with it either. Short words are too much like each other."""

    suggested = []
    is_changed = False

    for word in fold(text)[0].split():
        if any(word in other for other in words):
            suggested.append(word)
            continue

        limit = 0 if len(word) < 4 else 1 if len(word) < 8 else 2
        alike = []

        for other, (written, num_items) in words.items() if limit else ():
            if len(other) >= 4 and (num_changes := _count_changes(word, other, limit)) <= limit:
                alike.append((num_changes, other[0] != word[0], -num_items, written))

        if not alike:
            return None

        suggested.append(min(alike)[-1])
        is_changed = True

    query = " ".join(suggested)
    return query if is_changed and find_items(items, query) else None


def create_album_songs(albums, song_artists, song_titles):
    """[CollectionItem], one for each song that is inside of an album: only a search sees them one by one."""

    songs = []

    for album in albums:
        for file_path in album.file_paths:
            song_artist = song_artists.get(file_path)
            artist = format_artist(song_artist) or album.artist
            title = get_song_title(file_path, song_artist, song_titles.get(file_path))
            songs.append(album._replace(
                file_paths=(file_path,), folder_path=os.path.dirname(file_path), title=title, artist=artist,
                is_compilation=False, is_song=True, sort_name=fold(artist)[0],
                search_text=fold(f"{title} {artist}")[0], album_title=album.title))

    return songs


def _create_ranker(text):
    """A function that says how well the title of an item is what you typed: 0 if it's just that, and more the less it
    looks like it."""

    text = fold(text)[0].strip()
    words = text.split()
    various_words, is_whole = _split_various(text)
    start = re.escape(text)
    patterns = [re.compile(pattern) for pattern in (
        rf"^{start}(?!\w)", rf"(?<!\w){start}(?!\w)", rf"^{start}", rf"(?<!\w){start}")]

    def get_name_rank(name):
        """name: folded."""

        if name == text:
            return 0

        # "(feat. ...)" and "(... Remix)" say less about what it is, and they're the first thing to be cut
        name_start = _IN_BRACKETS.sub(" ", name)

        for rank, pattern in enumerate(patterns, 1):
            if pattern.search(name_start):
                return rank

        return 5 if all(word in name for word in words) else NO_NAME_RANK

    def get_rank(item):

        is_various = (various_words is not None and item.is_compilation
                      and all(word in item.search_text for word in various_words))

        if is_various and is_whole:
            return 0

        title = fold(item.title)[0]
        rank = get_name_rank(title)

        if not item.is_song and not isinstance(item, ArtistItem):
            # The albums of who you typed are all alike: the one with their name on it isn't better than the others
            rank = min(rank, get_name_rank(item.sort_name))

        if rank < NO_NAME_RANK:
            return rank

        is_named = is_various or all(word in f"{title} {item.sort_name}" for word in words)
        return 6 if is_named else NO_NAME_RANK

    return get_rank


def sort_found(found, text):
    """What find_items() found, {kind: items}, with the best first: a title that is what you typed, one that has it as
    whole words, at its start or further on ("Ska Dub", "Klub Ska"), one where it only starts a word ("Skank"), and one
    that has all the words, or has them in brackets. What only matches by its genre or its year is left out when a name
    has it: nothing on it would say why it's there.

    Those that are as good as each other go as in the page of an artist: from the first album to the last. The songs of
    an album keep the order they have in it, and the loose ones go before them."""

    def get_order(item):

        if isinstance(item, ArtistItem):
            return (-item.num_albums,)

        album_title = item.album_title if item.is_song else item.title
        return bool(item.album_title), item.sort_name, *get_release_order(item.year, album_title or "")

    get_rank = _create_ranker(text)
    ranked = {kind: [(get_rank(item), item) for item in items] for kind, items in found.items()}
    has_names = any(rank < NO_NAME_RANK for items in ranked.values() for rank, _item in items)

    return {kind: [item for _rank, item in sorted(
        (pair for pair in items if pair[0] < NO_NAME_RANK or not has_names),
        key=lambda pair: (pair[0], *get_order(pair[1])))] for kind, items in ranked.items()}


def has_title(item, text, has_brackets=True):
    """If all the words are in its own title, and not only in the name of its artist. has_brackets: also in "(Ska-P
    Remix)", that says who and not what."""

    title = fold(item.title)[0]

    if not has_brackets:
        title = _IN_BRACKETS.sub(" ", title)

    return all(word in title for word in fold(text)[0].split())


def _by_artist(item):
    """Compilations at the end, and before them those whose artist isn't known. "(Sandy) Alex G" is among the S, which
    is where its letter goes to, and the names that are only signs are the first ones."""

    name = _SIGNS_AT_START.sub("", item.sort_name)
    return (item.is_compilation, not item.sort_name, bool(name), name, item.sort_name, item.year or 0,
            item.title.casefold())


def _by_year(item):
    return -(item.year or 0), item.is_compilation, item.sort_name, item.title.casefold()


def create_piles(songs, grouping, get_title):
    """[PileItem], one for each genre or decade. None by date, that is a list, nor when they would all be in the same
    one. get_title: of the name of a Section."""

    sections = arrange_items(songs, grouping) if grouping in {YEARS, GENRES} else []

    if len(sections) < 2:
        return []

    return [PileItem(get_title(section.name, section.items), grouping, section.name, tuple(section.items),
                     tuple(item.file_path for item in section.items)) for section in sections]


def _arrange_recent(items, today):
    """What came this week, this month and before. Older dates say little: a disk or a computer that was changed."""

    starts = [time.mktime(day.timetuple()) for day in (today - timedelta(today.weekday()), today.replace(day=1))]
    sections = {}

    for item in items:
        name = next((name for name, start in zip((THIS_WEEK, THIS_MONTH), starts) if item.added_at >= start), EARLIER)
        sections.setdefault(name, []).append(item)

    if len(sections) == 1:
        return [Section(None, items)]

    return [Section(name, found) for name, found in sections.items()]


def _arrange_played(items, get_played, is_flat):
    """What you listen to these months, the most listened first; what you haven't put on for a while, the oldest first;
    and what you never have."""

    since = time.time() - LATELY_DAYS * 24 * 60 * 60
    sections = {LATELY: [], LONG_AGO: [], NEVER_PLAYED: []}
    played = {item.key: get_played(item) for item in items}

    for item in sorted(items, key=_by_artist):
        last_at = played[item.key].last_at
        sections[LATELY if last_at >= since else LONG_AGO if last_at else NEVER_PLAYED].append(item)

    # Songs by how many times. An album isn't listened to more for having more songs: by how long
    sections[LATELY].sort(key=lambda item: (
        -played[item.key].num_times if item.is_song else 0, -played[item.key].seconds))
    sections[LONG_AGO].sort(key=lambda item: played[item.key].last_at)

    if is_flat:
        return [Section(None, [item for found in sections.values() for item in found])]

    return [Section(name, found) for name, found in sections.items() if found]


def get_family_order(albums, artists):
    """The families of genres that the page goes by, first the one with more albums: the same order for the albums and
    for the artists, that would have another one. Empty, if there are too few."""

    families = []

    for items in (albums, artists):
        families += [family for family, _genres in group_genres(Counter(item.genre for item in items if item.genre))
                     if family is not None and family not in families]

    return families if len(families) >= MIN_FAMILIES else []


def arrange_families(items, order):
    """The sections by genres, with those alike together: with one for each genre, the page was mostly titles and gaps.
    In each one, first the genre with more, and its artists by name. Their names: the family, None for the genres that
    nobody knows, and "" for what has no genre."""

    genres = {}

    for item in sorted(items, key=_by_artist):
        genres.setdefault(item.genre or "", []).append(item)

    without_genre = genres.pop("", [])
    sections = [Section(family, [item for genre in names for item in genres[genre]])
                for family, names in group_genres({genre: len(found) for genre, found in genres.items()}, order)]

    return sections + ([Section("", without_genre)] if without_genre else [])


def arrange_items(items, grouping, is_flat=False, min_genre_items=MIN_GENRE_ITEMS, get_played=None):
    """The sections of the page, in order. By name there's only one, without a name: their letters only tell where you
    are (get_mark). is_flat: the results of a search, in the same order without sections. min_genre_items: with fewer, a
    genre goes with the others. get_played(item): its sdlistening.Played, to sort by what you listen to."""

    if grouping == PLAYED and get_played is not None:
        return _arrange_played(items, get_played, is_flat)

    if grouping == RECENT:
        items = sorted(items, key=lambda item: (-item.added_at, item.title.casefold()))
        return _arrange_recent(items, date.today()) if items and not is_flat else [Section(None, items)]

    if grouping == YEARS:
        items = sorted(items, key=_by_year)
    else:
        items = sorted(items, key=_by_artist)

    if is_flat or grouping == NAME:
        return [Section(None, items)]

    sections = {}

    if grouping == YEARS:
        # By decades: year by year there would be more gaps than covers
        for item in items:
            sections.setdefault(item.year // 10 * 10 if item.year else None, []).append(item)

        return [Section(name, found) for name, found in sections.items()]

    counts = Counter(item.genre for item in items)
    small = {genre for genre, count in counts.items() if count < min_genre_items or not genre}

    if len(small) == 1 and "" not in small:
        small = set()  # one small genre keeps its name

    for genre, _count in sorted(counts.items(), key=lambda found: (-found[1], found[0].casefold())):
        if genre not in small:
            sections[genre] = []

    # Those of a small genre side by side, under its name; at the end, those without any
    items = sorted(
        items, key=lambda item: (not item.genre, fold(item.genre)[0]) if item.genre in small else (False, ""))

    for item in items:
        sections.setdefault(None if item.genre in small else item.genre, []).append(item)

    return [Section(name, found) for name, found in sections.items()]
