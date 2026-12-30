# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your tastes from what you share: which artist each folder is, and which artists go to your Likes by themselves.
Without GTK, so it can be tested on its own; the reading of the tags is in gtkgui/sdprofile.get_own_top_artists
and the chips in gtkgui/sddiscover."""

import itertools
import re

from pynicotine.sdcollection import DISC_FOLDER_PATTERN
from pynicotine.sdgc import let_others_go

# Shared folder (real path): the artist that the tags of one of its songs say, or None. "" is a compilation
FOLDER_ARTISTS = {}

# Not an artist: compilations ("V.A", "Various Artists"...) and numbered folders such as "2. TROPICAL BASS", which
# otherwise top The Artists I Share Most
NOT_ARTIST_PATTERN = re.compile(
    r"^(v\W*a\W*|vv\W*aa\W*|various(\s+artists?)?|varios(\s+artistas)?|diversos(\s+artistes)?|"
    r"compilations?|soundtracks?|ost|unknown(\s+artist)?|desconegut)$", re.IGNORECASE)
# Folder names that are a genre or a kind of folder, not an artist ("jazz", "electronic")
NOT_ARTIST_WORDS = frozenset((
    "acid jazz", "albums", "alternative", "ambient", "audio", "bass", "bass music", "blues", "breakbeat", "breaks",
    "chill", "chillout", "classical", "classic rock", "country", "dance", "disco", "dnb", "downloads", "downtempo",
    "drum and bass", "drum & bass", "drum'n'bass", "drum n bass", "dub", "dubstep", "easy listening", "electro",
    "electro swing", "electroswing", "electronic", "electronica", "eurodance", "experimental", "flac", "folk",
    "funk", "garage", "gospel", "grunge", "hard rock", "hardcore", "hip hop", "hip-hop", "house", "idm", "indie",
    "industrial", "jazz", "jungle", "latin", "lounge", "lossless", "metal", "misc", "mp3", "music", "musica",
    "música", "new wave", "noise", "nu jazz", "pop", "post-punk", "post-rock", "progressive", "psych",
    "psychedelic", "punk", "r&b", "rap", "reggae", "rock", "salsa", "singles", "ska", "soul", "soundtrack",
    "techno", "trance", "trip hop", "trip-hop", "world", "world music",
    "acid house", "acid techno", "acid trance", "afro trap", "bachata", "big beat", "cumbia", "deep house",
    "flamenco", "gabber", "goa trance", "grime", "happy hardcore", "hardstyle", "italo disco", "italodance",
    "latin rap", "melodic techno", "merengue", "minimal techno", "progressive house", "progressive trance",
    "psytrance", "ragga jungle", "raggajungle", "reggaeton", "reggaetón", "soul jazz", "speed garage", "synthwave",
    "tech house", "uk garage",
    # Kinds of folder (a folder with loose songs beside artists isn't an artist because of them)
    "unsorted", "sorted", "others", "other", "otros", "altres", "random", "mixes", "mixtapes", "live", "covers",
    "remixes", "bootlegs", "edits", "new", "nou", "nuevo", "per ordenar", "sin ordenar", "sense ordenar", "temp",
    "inbox", "incoming", "to sort", "varios", "diversos", "best of", "favorites", "favourites", "preferits",
    "favoritos", "playlist", "playlists", "radio", "podcasts", "samples", "tracks",
    "single tracks", "singletracks", "loose tracks", "unsorted tracks", "tv",
    # Where Soulseek programs and others leave what's downloaded
    "complete", "completed", "incomplete", "downloaded", "finished", "shared", "soulseek", "soulseek downloads", "slsk",
    "torrents"
))
NUMBERED_FOLDER_PATTERN = re.compile(r"^\s*\d+\s*[.)\-_]\s*")
# "[2020] VA", "(2018) V.A.", "2016 - Various": a year or a number in front doesn't make it an artist
LEADING_YEAR_PATTERN = re.compile(r"^\s*(?:[\[(]\s*\d+\s*[\])]|\d{4}\s*[-–.]?)\s*")
# "-- SALSA --", "== NEW ==": a label that sorts first, not a name
LABEL_PATTERN = re.compile(r"^\s*[-=*~#+_]{2}.*[-=*~#+_]{2}\s*+$")
COMPILATION_WORD_PATTERN = re.compile(r"(?:^|[\s\[\]()_.-])(?:v\.?\s?a\.?|various|varios|diversos)(?:$|[\s\[\]()_.-])",
                                      re.IGNORECASE)
# "V.A", "VA", "Various Artists", "9. V.A.": a folder where the compilations are kept. "Varios" and "Diversos" alone can
# be anything
COMPILATIONS_FOLDER_PATTERN = re.compile(
    r"^[\W_]*(?:v[\W_]*a|various(?:[\W_]+artists?)?|(?:varios|diversos)[\W_]+artist[ae]s|artistes?[\W_]+divers|"
    r"artisti[\W_]+vari|verschiedene[\W_]+(?:künstler|interpreten)|hainbat[\W_]+artista|compilations?|"
    r"recopilatori(?:s|os?)?|compilaciones)[\W_]*$", re.IGNORECASE)
# "MP3 Muziek", "My FLACs": where someone keeps their files
FORMAT_WORD_PATTERN = re.compile(r"(?:^|[\W_])(?:mp3s?|flacs?|m4a|wavs?|lossless|kbps)(?:$|[\W_])", re.IGNORECASE)
# "[2011] Cross The Line", "(1997) Aquarium", "2013 - Zeitgeist": an album folder, so the folder above is the artist
YEAR_ALBUM_PATTERN = re.compile(r"^\s*(?:[\[(]\s*(?:19|20)\d{2}\s*[\])]|(?:19|20)\d{2}\s*[-–.]\s)")
# "Asymmetry (2013)", "ASCEND (db17ce16-…, 2019)", "Death Certificate (Complete Edition)": a record too, whatever it has
# inside ("Bonus", "Live"), so never the name of an artist
ALBUM_TAG_PATTERN = re.compile(
    r"[\[({]\s*(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b[^)\]}]*|(?:19|20)\d{2}|album|"
    r"[^)\]}]*\b(?:edition|remaster(?:ed)?|reissue|deluxe|expanded|anniversary))\s*[\])}]", re.IGNORECASE)
# "Some_Artist-The_Album-(CAT01)-WEB_FLAC-2020-GROUP": how release groups name a record, without a space. Sometimes the
# group isn't there, and then only where it came from says it's one of theirs: "artist-the-album-web-2020"
RELEASE_YEAR_PATTERN = re.compile(r"-(?:19|20)\d{2}(?P<group>-[^\s-]+)?$")
RELEASE_SOURCE_PATTERN = re.compile(
    r"^(?:\d*cd[a-z]{0,2}|web|\d*vinyl|\d*lp|dvd[a-z]?|cable|dab|sat|tape|flac)(?:_flac)?$", re.IGNORECASE)
# "Artist\Album" without a year: the folder above counts as the artist only if it doesn't hold many albums
# (a genre folder holds many artists; an artist rarely has this many albums shared)
MAX_ALBUMS_PER_ARTIST = 15


def _split_release_name(name):
    """The parts before the year of "Some_Artist-The_Album-WEB-2020-GROUP", and whether one says where it came from:
    (["Some_Artist", "The_Album"], True). ([], False) for any other name."""

    match = RELEASE_YEAR_PATTERN.search(name)

    if match is None or " " in name:
        return [], False

    parts = name[:match.start()].split("-")
    num_parts = next((index for index, part in enumerate(parts) if RELEASE_SOURCE_PATTERN.match(part)), len(parts))
    has_source = 0 < num_parts < len(parts)

    if num_parts < 2 or not parts[0] or not (has_source or match["group"]):
        return [], False

    return parts[:num_parts], has_source


def is_artist_name(name):
    """False for compilations, numbered folders, genres and empty names."""

    name = (name or "").strip()

    if not name or NUMBERED_FOLDER_PATTERN.match(name):
        return False

    if LABEL_PATTERN.match(name) or (name.startswith("[") and name.endswith("]")):
        # "[VA]", "[breaks-lounge-trip-hop-nu jazz]": a label for the folder, not an artist
        return False

    if _split_release_name(name)[0]:
        return False

    name = LEADING_YEAR_PATTERN.sub("", name).strip()

    if " ".join(name.lower().replace("_", " ").split()) in NOT_ARTIST_WORDS or FORMAT_WORD_PATTERN.search(name):
        return False

    return bool(name) and not NOT_ARTIST_PATTERN.match(name) and not COMPILATION_WORD_PATTERN.search(name)


def is_compilations_name(name):
    """"V.A", "Various Artists", "9. V.A.", "[2020] VA": a folder for the music of many, so of no artist."""

    name = LEADING_YEAR_PATTERN.sub("", NUMBERED_FOLDER_PATTERN.sub("", name))
    return bool(COMPILATIONS_FOLDER_PATTERN.match(name))


def is_album_name(name):
    """"[2011] Cross The Line", "Asymmetry (2013)" or "CD 01": the name of a record, not of its artist."""
    return bool(YEAR_ALBUM_PATTERN.match(name) or ALBUM_TAG_PATTERN.search(name) or DISC_FOLDER_PATTERN.match(name)
                or _split_release_name(name)[0])


def artist_from_folder_name(folder_name):
    """"Artist - Album" or "Some_Artist-The_Album-WEB-2020-GROUP" → the artist, or None: a folder name alone isn't
    taken as an artist."""

    parts, has_source = _split_release_name(folder_name)

    if any("_" in part for part in parts) or (len(parts) == 2 and has_source):
        # In "ghostemane-anti-icon-web-2020" the dashes are spaces too: nobody knows where the artist ends
        artist = parts[0].replace("_", " ").strip()
        return artist if is_artist_name(artist) else None

    if " - " not in folder_name:
        return None

    artist = LEADING_YEAR_PATTERN.sub("", folder_name.partition(" - ")[0]).strip()
    return artist if is_artist_name(artist) else None


def _clean(path):
    return path.replace("\\", "/").rstrip("/")


def _parent(path):
    return path.rpartition("/")[0]


def _name(path):
    return path.rpartition("/")[2]


def guess_folder_artists(music_folders, share_roots):
    """For folders whose files have no artist tags, the artist from the names of the folders: "Artist - Album",
    "Artist\\[2011] Album", "Artist\\Album" (an artist folder with a few albums), "Artist" with loose songs (with
    its "[year] Album" folders inside, or beside other artists), and "Artist\\Album\\CD1". Never a shared folder
    itself or a folder above it ("BASS", "Music"), nor a genre or a numbered folder ("1. DRUM'N'BASS"). Returns
    {folder: artist or None}, with the folders as they were given."""

    roots = {_clean(root).casefold() for root in share_roots if root}
    folders = {folder: _clean(folder) for folder in music_folders}

    def is_inside_a_share(path):
        """Strictly below a shared folder: the shared folder is only a name you gave to a group of music."""

        lowered = path.casefold()
        return any(lowered.startswith(root + "/") for root in roots)

    def album_folder(path):

        let_others_go()

        # "The Wall\CD1" and "[2013] Asymmetry\Bonus": part of the record above
        while is_inside_a_share(_parent(path)) and (
                DISC_FOLDER_PATTERN.match(_name(path)) or is_album_name(_name(_parent(path)))):
            path = _parent(path)

        return path

    album_folders = {folder: album_folder(path) for folder, path in folders.items()}
    albums_in = {}  # each folder (lower case): the folders inside it that lead to music

    for path in set(album_folders.values()):
        let_others_go()

        while is_inside_a_share(path):
            parent = _parent(path)
            albums_in.setdefault(parent.casefold(), set()).add(path)
            path = parent

    def has_year_albums(path):
        return any(YEAR_ALBUM_PATTERN.match(_name(child)) for child in albums_in.get(path.casefold(), ()))

    # How many folders inside each one have albums of their own. Counted once: a list can have thousands side by side
    num_nested = {parent: sum(1 for child in children if child.casefold() in albums_in)
                  for parent, children in albums_in.items()}
    found = {}

    for folder, path in album_folders.items():
        let_others_go()
        name = _name(path)
        own_name = _name(folders[folder])
        artist = artist_from_folder_name(name)

        if artist is None and not is_album_name(own_name.partition(" - ")[0]):
            # "CD 01\Karnivool - Themata"
            artist = artist_from_folder_name(own_name)

        if artist is None:
            parent = _parent(path)
            parent_name = _name(parent)

            num_siblings = len(albums_in.get(parent.casefold(), ()))
            num_with_albums = num_nested.get(parent.casefold(), 0)

            if is_inside_a_share(parent) and is_artist_name(parent_name) and (
                    YEAR_ALBUM_PATTERN.match(name)
                    or (num_siblings <= MAX_ALBUMS_PER_ARTIST and not num_with_albums)):
                # "[2011] Album" is an album, so the folder above is its artist. Without a year, only if the
                # folders beside it are albums, not artists with albums of their own (then it's a genre)
                artist = parent_name

            elif (is_inside_a_share(path) and is_artist_name(name) and not is_album_name(name)
                  and (has_year_albums(path)
                       or num_with_albums > (1 if path.casefold() in albums_in else 0))):
                # "Kormac" with loose songs and "[2016] Doorways" inside, or "Bru-C" with loose songs beside
                # "Chase & Status\[2011] No More Idols": the folder is an artist
                artist = name

        found[folder] = LEADING_YEAR_PATTERN.sub("", artist).strip() if artist else None

    return found


def guess_library_artists(folder_paths):
    """The artist of each folder in someone else's list, with the rules of your own folders: {folder: artist or
    None}. The first name of each path is the folder they share, "@@id\\Music\\…" or "Music\\…"."""

    folder_paths = list(folder_paths)
    roots = set()

    for folder_path in folder_paths:
        parts = folder_path.split("\\")
        roots.add("\\".join(parts[:2 if parts[0].startswith("@@") else 1]))

    return guess_folder_artists(folder_paths, roots)


def mix_by_artist(ranked, artists, max_per_artist=None, keep=()):
    """The people of Discover, best first, without rows and rows of the same artist: among people with the same score,
    one of each artist in turn. ranked: [(username, score)], best first; artists: {username: the artist their row
    names}, nothing for the others; max_per_artist: how many of each artist, or None for everyone; keep: usernames that
    stay however many there are."""

    mixed = []
    num_shown = {}

    for _score, same_score in itertools.groupby(ranked, key=lambda item: item[1]):
        turns = {}

        for item in same_score:
            turns.setdefault(artists.get(item[0]), []).append(item)

        for turn in itertools.zip_longest(*turns.values()):
            for item in turn:
                if item is None:
                    continue

                artist = artists.get(item[0])
                num_shown[artist] = num_shown.get(artist, 0) + 1

                if (artist is None or max_per_artist is None or num_shown[artist] <= max_per_artist
                        or item[0] in keep):
                    mixed.append(item)

    return mixed


def like_key(name):
    """How a like is kept: the server only knows it in lower case."""
    return " ".join(name.split()).lower()


def plan_auto_likes(top_artists, likes, auto, removed):
    """Your Likes follow the artists you share most, by themselves. The ones you add by hand stay; the ones you
    remove don't come back; the ones that came by themselves go away when they stop being among the artists you
    share most. Returns (artists to add, keys to remove, new auto keys, new removed keys)."""

    likes = set(likes)
    auto = list(auto)
    removed = list(removed)
    top = {}

    for artist in top_artists:
        top.setdefault(like_key(artist), artist)

    to_remove = []

    for key in list(auto):
        if key not in likes:
            # Removed somewhere else (your profile, the old "Interests"): it doesn't come back by itself
            auto.remove(key)

            if key not in removed:
                removed.append(key)

        elif key not in top:
            auto.remove(key)
            to_remove.append(key)

    to_add = []

    for key, artist in top.items():
        if key in removed or key in likes:
            continue

        to_add.append(artist)
        auto.append(key)

    return to_add, to_remove, auto, removed


# The artists Discover looks for in the background: each time, a few artists from your whole collection, rarer ones
# first; your public likes don't change. Always the first 10 likes in the same order would give the same artists every
# day, and every row would say "Shares Parov Stelar".
SEARCHED_ARTISTS = 10   # artists searched each time Discover looks for people
RECENT_ROUNDS = 5       # artists searched in the last rounds wait their turn
EMPTY_WEIGHT = 0.15  # Nobody answered last time: tried again now and then, rarely


def artist_weight(key, hits):
    """How likely an artist is picked: fewer people sharing it says more about you. Never searched yet = as likely as
    the rarest; nobody answered = rarely."""

    found = hits.get(key)

    if found is None:
        return 1.0

    if found <= 0:
        return EMPTY_WEIGHT

    return min(1.0, (10.0 / found) ** 0.5)


def pick_searched_artists(own_artists, likes, hits, recent, rng, count=SEARCHED_ARTISTS, removed=()):
    """Which artists Discover searches this time. own_artists: names from your collection; likes: your likes (the ones
    you added by hand are searched too); hits: key: people who answered the last time it was searched; recent: keys
    searched in the last rounds, newest last; removed: keys you don't want to find people by. Returns names."""

    candidates = {}
    removed = set(removed)

    for name in list(likes) + list(own_artists):
        key = like_key(name)

        if key and key not in candidates and key not in removed:
            candidates[key] = name

    recent = [key for key in recent if key in candidates]
    fresh = [key for key in candidates if key not in recent]

    if len(fresh) < count:
        # Small collections: the ones searched longest ago come back before searching fewer than asked
        fresh += recent[:count - len(fresh)]

    picked = []

    while fresh and len(picked) < count:
        weights = [artist_weight(key, hits) for key in fresh]
        key = rng.choices(fresh, weights=weights)[0]
        fresh.remove(key)
        picked.append(candidates[key])

    return picked


def remember_searched(recent, picked, rounds=RECENT_ROUNDS, count=SEARCHED_ARTISTS):
    """The keys searched in the last rounds, newest last."""

    recent = [key for key in recent if key not in {like_key(name) for name in picked}]
    recent += [like_key(name) for name in picked]
    return recent[-(rounds * count):]
