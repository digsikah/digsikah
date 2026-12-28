# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The text others read in your profile. Soulseek only sends a text and a picture, so My Rules and the sections go
after About Me, in plain text that any program shows. Each block says who sees it: everyone, the people you
follow, or nobody. The text is put together for each person who asks for it."""

import os
import re

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.utils import human_size
from pynicotine.utils import humanize
from pynicotine.utils import unescape

VISIBILITY = ("everyone", "following", "nobody")


def _is_followed(username):

    if not username:
        return False

    database = core.souldigger.db if core.souldigger is not None else None
    person = database.get_person(username) if database is not None else None

    if person is not None and person["following"]:
        return True

    return core.buddies is not None and username in core.buddies.users


def can_see(visibility, requesting_username, followed=None):
    """None as the person means "as you see it yourself": everything."""

    if requesting_username is None:
        return True

    if visibility == "nobody":
        return False

    if visibility == "following":
        return _is_followed(requesting_username) if followed is None else followed

    return True


def get_rules():
    return [rule.strip() for rule in config.sections["souldigger"]["profile_rules"] if rule.strip()]


def get_sections():
    """Each section is [title, text]."""

    return [(title.strip(), text.strip()) for title, text in config.sections["souldigger"]["profile_sections"]
            if title.strip() or text.strip()]


def join_sections(about, sections):
    """"About me" with the lines of "More about me" after it, as it's kept in the settings."""

    lines = "\n".join(f"{title}: {text}" if title and text else (title or text) for title, text in sections)
    # Lines with a title are read back as two columns when they're a paragraph of their own
    separator = "\n\n" if all(title and text for title, text in sections) else "\n"
    return repr(separator.join(part for part in (about, lines) if part))


def merge_sections():
    """"More about me" was apart from "About me": its lines go after it, once. Everyone reads "About me", so what only
    some could see isn't moved here. Returns whether something moved."""

    options = config.sections["souldigger"]
    sections = get_sections()

    if not sections or options["profile_sections_visible"] != "everyone":
        return False

    about = unescape(config.sections["userinfo"]["descr"] or "").strip()
    config.sections["userinfo"]["descr"] = join_sections(about, sections)
    options["profile_sections"] = []
    config.write_configuration()
    return True


def get_city():
    """Where you live, as you wrote it. Empty by default."""
    return " ".join(str(config.sections["souldigger"]["profile_city"] or "").split())


def get_collection_lines(collection=None):
    """What you chose to say of your collection, a line each. Empty when nothing public is shared."""

    from pynicotine.sdpubliccollection import get_public_collection  # pylint: disable=import-outside-toplevel
    from pynicotine.sdstats import format_percent  # pylint: disable=import-outside-toplevel

    options = config.sections["souldigger"]

    if not any(options[f"profile_collection_{part}"] for part in ("size", "genres", "artists")):
        return []

    collection = collection or get_public_collection()

    if collection is None:
        return []

    lines = []

    if options["profile_collection_size"]:
        texts = [ngettext("%(num)s file", "%(num)s files", collection.num_files) % {
            "num": humanize(collection.num_files)}]

        if collection.num_albums:
            texts.append(ngettext("%(num)s album", "%(num)s albums", collection.num_albums) % {
                "num": humanize(collection.num_albums)})

        lines.append(", ".join((*texts, human_size(collection.num_bytes))))

        if collection.formats:
            name, num_songs = collection.formats[0]
            lines.append(f"{format_percent(num_songs, collection.num_songs)} {name}")

    if options["profile_collection_genres"] and collection.genres:
        lines.append(_("Genres") + ": " + ", ".join(
            f"{name} ({format_percent(num_songs, collection.num_songs)})" for name, num_songs in collection.genres))

    if options["profile_collection_artists"] and collection.artists:
        lines.append(_("Artists") + ": " + ", ".join(collection.artists))

    return lines


# "Rock (38 %)", "Rock (38%)" or "Rock (% 38)": the other user's program writes it in its own language
GENRE_PATTERN = re.compile(r"(.+?) \((?:% ?)?<?(\d+)\s?%?\)(?:, |$)")
MAX_GENRE_LINE = 500  # characters; Digsikah writes three genres


def split_collection_lines(lines):
    """(lines, [(genre, percent)], lines after them), to show the genres as bars. The line of the genres is known by its
    percentages, in whatever language it is."""

    for index, line in enumerate(lines):
        _title, separator, text = line.partition(": ")
        genres = GENRE_PATTERN.findall(text) if separator and len(text) <= MAX_GENRE_LINE else []

        if genres and GENRE_PATTERN.sub("", text) == "":
            return lines[:index], [(name, min(100, int(percent))) for name, percent in genres], lines[index + 1:]

    return lines, [], []


MAX_WISHES = 10
MAX_RECOMMENDED = 5


def get_profile_wishes():
    """Looking for: your Wishes that are still open, the newest first."""

    database = core.souldigger.db if core.souldigger is not None else None

    if database is not None and database.is_open:
        queries = [row["query"] for row in database.get_wishes() if row["state"] in {"pending", "found"}]
    else:
        queries = list(config.sections["server"]["autosearch"])

    return [query.strip() for query in queries if query.strip()][:MAX_WISHES]


def get_shared_folder_roots():
    """The real paths of your shared folders."""

    roots = []

    for key in ("shared", "buddyshared"):
        for share in config.sections["transfers"].get(key, []):
            if isinstance(share, (list, tuple)) and len(share) >= 2 and share[1]:
                roots.append(share[1])

    return roots


def _normalize(path):
    return os.path.normcase(os.path.normpath(path))


def is_inside_shares(folder_path):

    folder_path = _normalize(folder_path)

    for root in get_shared_folder_roots():
        root = _normalize(root)

        if folder_path == root or folder_path.startswith(root.rstrip(os.sep) + os.sep):
            return True

    return False


def add_recommended(selected, folders=None):
    """Adds the folder chosen in the folder chooser to Albums I recommend. selected is the list the chooser gives.
    folders is the list to add it to: the one in the settings by default.
    Returns "added", "not_shared", "already" (already there or the list is full) or "nothing"."""

    if isinstance(selected, (str, bytes, os.PathLike)):
        selected = [selected]

    folder_path = next((path for path in (selected or []) if path), None)

    if folder_path is None:
        return "nothing"

    folder_path = os.path.normpath(os.fspath(folder_path))

    if not is_inside_shares(folder_path):
        return "not_shared"

    if folders is None:
        folders = config.sections["souldigger"]["profile_recommended"]

    if folder_path in folders or len(folders) >= MAX_RECOMMENDED:
        return "already"

    folders.append(folder_path)
    return "added"


_folder_artists = {"key": None, "found": {}}


def _get_folder_artist(folder_path):
    """The artist of a folder of yours: what its tags say, if they've been read, or the names of the folders beside
    the others you share. None if it isn't known."""

    from pynicotine.sdpubliccollection import FOLDER_ARTISTS  # pylint: disable=import-outside-toplevel
    from pynicotine.sdtastes import guess_folder_artists  # pylint: disable=import-outside-toplevel

    artist = FOLDER_ARTISTS.get(folder_path)

    if artist is not None:
        return artist or None  # "" is a compilation

    file_paths = getattr(core.shares, "file_path_index", None) if core.shares is not None else None
    roots = get_shared_folder_roots()
    key = (getattr(core.shares, "num_file_path_indexes", 0), id(file_paths), len(file_paths or ()), tuple(roots))

    if _folder_artists["key"] != key:
        _folder_artists.update(key=key, found={})

    if folder_path not in _folder_artists["found"]:
        # Those above and beside it tell an artist's folder from one with everything of a genre
        nearby = os.path.dirname(os.path.dirname(folder_path)).rstrip(os.sep) + os.sep
        folders = {os.path.dirname(path) for path in file_paths or () if path.startswith(nearby)}
        _folder_artists["found"][folder_path] = guess_folder_artists(folders | {folder_path}, roots)[folder_path]

    return _folder_artists["found"][folder_path]


def get_folder_title(folder_path):
    """What others read for a recommended folder: "Artist - Album" from "Artist/Album", or only its name when the
    artist is already in it or isn't known. A disc folder also says which album it's of: "Artist - Album - CD1"."""

    from pynicotine.sdtitles import DISC_FOLDER_PATTERN  # pylint: disable=import-outside-toplevel

    folder_path = os.path.normpath(folder_path)
    title = os.path.basename(folder_path)
    parent = os.path.basename(os.path.dirname(folder_path))

    if parent and DISC_FOLDER_PATTERN.match(title):
        title = f"{parent} - {title}"

    artist = _get_folder_artist(folder_path)
    return f"{artist} - {title}" if artist and artist.casefold() not in title.casefold() else title


def get_recommended(requesting_username=None):
    """Albums I recommend: [(real path, title)] of the folders you chose. Folders no longer shared don't show, and
    nobody reads the name of a folder they can't see."""

    database = core.souldigger.db if core.souldigger is not None else None
    folders = []

    for folder_path in config.sections["souldigger"]["profile_recommended"]:
        if not folder_path or not is_inside_shares(folder_path):
            continue

        if requesting_username is not None and database is not None and database.is_open:
            from pynicotine.sddb import Access  # pylint: disable=import-outside-toplevel

            if database.check_access(requesting_username, folder_path) in {Access.INVISIBLE, Access.BANNED}:
                continue

        folders.append((folder_path, get_folder_title(folder_path)))

    return folders[:MAX_RECOMMENDED]


def _list_block(title, items):
    return "\n".join([title + ":"] + [f"· {item}" for item in items])


def build_profile_text(requesting_username=None, followed=None):
    """"About Me", then the blocks this person may see: where you live, the rules, the albums you
    recommend, your collection, what you're looking for and the sections."""

    options = config.sections["souldigger"]
    blocks = []
    about = unescape(config.sections["userinfo"]["descr"] or "").strip()

    if about:
        blocks.append(about)

    city = get_city()

    if city and can_see(options["profile_city_visible"], requesting_username, followed):
        blocks.append(f"{_('Where I live')}: {city}")

    rules = get_rules()

    if rules and can_see(options["profile_rules_visible"], requesting_username, followed):
        blocks.append(_list_block(_("My rules"), rules))

    if can_see(options["profile_recommended_visible"], requesting_username, followed):
        recommended = [title for _path, title in get_recommended(requesting_username)]

        if recommended:
            blocks.append(_list_block(_("Albums I recommend"), recommended))

    if can_see(options["profile_collection_visible"], requesting_username, followed):
        collection_lines = get_collection_lines()

        if collection_lines:
            blocks.append(_list_block(_("My collection"), collection_lines))

    if can_see(options["profile_wishes_visible"], requesting_username, followed):
        wishes = get_profile_wishes()

        if wishes:
            blocks.append(_list_block(_("Looking for"), wishes))

    sections = get_sections()

    if sections and can_see(options["profile_sections_visible"], requesting_username, followed):
        blocks.append("\n".join(f"{title}: {text}" if title and text else (title or text)
                                for title, text in sections))

    if not blocks and options["profile_default_line"]:
        # An empty profile says which program you use, as slskd does. Only when there's nothing else
        return get_default_line()

    return "\n\n".join(blocks)


def get_default_line():
    """What others read when your profile is empty. No link until there's a public page."""
    return _("I use Digsikah, a client for the Soulseek network.")


# Reading someone else's text back #

# The blocks Digsikah writes, by kind, with the msgid of their title
BLOCK_TITLES = {
    "rules": "My rules",
    "recommended": "Albums I recommend",
    "wishes": "Looking for",
    "collection": "My collection",
    "city": "Where I live"
}
_titles_cache = {}


def _get_block_titles(kind):
    """The title in English, in our language and in every offered language: the person who wrote it may
    use Digsikah in another language."""

    titles = _titles_cache.get(kind)

    if titles is not None:
        return titles

    import gettext  # pylint: disable=import-outside-toplevel
    from pynicotine.i18n import LOCALE_PATH  # pylint: disable=import-outside-toplevel
    from pynicotine.i18n import OFFERED_LANGUAGES  # pylint: disable=import-outside-toplevel
    from pynicotine.i18n import TRANSLATION_DOMAIN  # pylint: disable=import-outside-toplevel

    msgid = BLOCK_TITLES[kind]
    titles = {msgid.lower(), _(msgid).lower()}

    for code, _name in OFFERED_LANGUAGES:
        translation = gettext.translation(TRANSLATION_DOMAIN, localedir=LOCALE_PATH, languages=[code], fallback=True)
        titles.add(translation.gettext(msgid).lower())

    _titles_cache[kind] = titles
    return titles


def split_profile_text(text):
    """Someone else's profile text, read back: ("the rest of the text", {kind: [items]}). Finds the blocks
    that Digsikah writes: a title and a "· item" per line ("rules", "recommended", "collection", "wishes"),
    "Where I live: …" ("city", one item) and the last "Title: text" lines ("sections", [(title, text)])."""

    found = {}
    rest = []

    for block in (text or "").replace("\r\n", "\n").split("\n\n"):
        lines = block.strip().split("\n")
        first = lines[0].strip()
        kind = None

        if len(lines) > 1 and first.endswith(":") and all(line.lstrip().startswith("·") for line in lines[1:]):
            title = first[:-1].strip().lower()
            kind = next((kind for kind in ("rules", "recommended", "collection", "wishes")
                         if kind not in found and title in _get_block_titles(kind)), None)

            if kind is not None:
                found[kind] = [line.lstrip()[1:].strip() for line in lines[1:] if line.lstrip()[1:].strip()]
                continue

        elif len(lines) == 1 and "city" not in found:
            title, separator, value = first.partition(":")

            if separator and value.strip() and title.strip().lower() in _get_block_titles("city"):
                found["city"] = [value.strip()]
                continue

        rest.append(block)

    # More about me: Digsikah writes it last, one "Title: text" per line. Only as the last block after something else,
    # so a whole profile of one paragraph ("Hi: I'm Pau") is never taken for it
    if len(rest) > 1 or (rest and found):
        sections = _read_sections(rest[-1])

        if sections:
            found["sections"] = sections
            rest.pop()

    return "\n\n".join(rest).strip(), found


MAX_SECTION_TITLE = 30


def _read_sections(block):

    sections = []

    for line in block.strip().split("\n"):
        title, separator, text = line.strip().partition(":")
        title = title.strip()
        text = text.strip()

        if (not separator or not title or not text or len(title) > MAX_SECTION_TITLE
                or text.startswith("//") or title.startswith("·")):
            # A link ("https://…") or a line without a title: it's ordinary text
            return []

        sections.append((title, text))

    return sections


def split_rules(text):
    """("the rest of the text", [rules]): the other blocks stay in the text."""

    rest = []
    rules = []

    for block in (text or "").replace("\r\n", "\n").split("\n\n"):
        _block_rest, found = split_profile_text(block)

        if not rules and "rules" in found:
            rules = found["rules"]
            continue

        rest.append(block)

    return "\n\n".join(rest).strip(), rules


# Has things you're looking for #

def _wish_words(query):

    include = []
    exclude = []

    for word in query.lower().split():
        if word.startswith("-") and len(word) > 1:
            exclude.append(word[1:])
        elif word not in {"-"}:
            include.append(word)

    return ([word for word in include if word.strip("*")], [word for word in exclude if word.strip("*")])


def _whole_word(word):
    """What finds a word of a wish: "gala" isn't in "galaxy", as in a Soulseek search. "*gala" is the end of a word."""

    start = "" if word.startswith("*") else r"(?<![^\W_])"
    end = "" if word.endswith("*") else r"(?![^\W_])"
    return re.compile(start + re.escape(word.strip("*")) + end)


def find_wish_matches(wishes, folders):
    """For each wish, the folders of someone's list where all its words are (as a Soulseek search, with
    "-word" to leave out). folders: {folder path: [file names]}. Returns [(wish, [folder paths])] in the
    order of the wishes, only those with something."""

    matches = []
    lowered = [(folder_path, folder_path.lower(), " ".join(files).lower()) for folder_path, files in folders.items()]

    for wish in wishes:
        include, exclude = _wish_words(wish)

        if not include:
            continue

        found = []
        plain = [word.strip("*") for word in include]  # quick, to look closely only at the few folders that have them
        include = [_whole_word(word) for word in include]
        exclude = [_whole_word(word) for word in exclude]

        for folder_path, folder_lower, files_lower in lowered:
            haystack = folder_lower + " " + files_lower

            if (all(word in haystack for word in plain) and all(word.search(haystack) for word in include)
                    and not any(word.search(haystack) for word in exclude)):
                found.append(folder_path)

        if found:
            matches.append((wish, sorted(found, key=str.lower)))

    return matches
