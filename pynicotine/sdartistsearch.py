# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Photos of an artist of your collection, only when you ask for them. Who the artist is comes from MusicBrainz: many
share a name, so it's the one who made an album or a song you have, or the only one called that. With their id, the
photos come from Wikimedia Commons (those of Wikipedia, with a free licence) and from TheAudioDB (made by fans).

The first ones are the most known: the picture of TheAudioDB, the one of Wikidata, and then those that more pages of
Wikipedia and its sister sites use. Logos are left out: they can't be read in a small circle.

MusicBrainz also knows their pages in other sites, whose pictures can't be taken by a program: they're only offered to
be opened in the browser, where you can copy one."""

import html
import json
import re

from collections import Counter
from typing import NamedTuple
from urllib.parse import quote
from urllib.parse import urlsplit

from pynicotine import sdartistplaces
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.sdcovers import FOUND
from pynicotine.sdcovers import MIN_SCORE
from pynicotine.sdcovers import NO_CONNECTION
from pynicotine.sdcovers import NOT_FOUND
from pynicotine.sdcovers import NoConnectionError
from pynicotine.sdcovers import RELEASE_ID_PATTERN
from pynicotine.sdcovers import escape_query
from pynicotine.sdcovers import is_cover_image
from pynicotine.sdcovers import simplify
from pynicotine.sdsafety import get_picture_size
from pynicotine.sdsafety import is_safe_cover

MUSICBRAINZ_URL = "https://musicbrainz.org/ws/2/%s/?query=%s&fmt=json&limit=25"
LINKS_URL = "https://musicbrainz.org/ws/2/artist/%s?inc=url-rels&fmt=json"
WIKIDATA_SEARCH_URL = ("https://www.wikidata.org/w/api.php?action=query&list=search&format=json&srlimit=1"
                       "&srsearch=haswbstatement:P434=%s")
WIKIDATA_URL = "https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&props=claims&ids=%s"
COMMONS_URL = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo|globalusage"
               "&iiprop=url|size|mime|extmetadata&iiextmetadatafilter=LicenseShortName|Artist&iiurlwidth=960"
               "&gulimit=500&guprop=namespace&%s")
AUDIODB_URL = "https://www.theaudiodb.com/api/v1/json/123/artist-mb.php?i=%s"  # 123 is the key they give to everyone
AUDIODB_FIELDS = ("strArtistThumb", "strArtistFanart", "strArtistFanart2", "strArtistFanart3", "strArtistFanart4")
IMAGE_HOSTS = (".wikimedia.org", ".theaudiodb.com")
PICTURE_PROPERTY, CATEGORY_PROPERTY = "P18", "P373"
PAGES = (("bandcamp.com", "Bandcamp"), ("instagram.com", "Instagram"), ("soundcloud.com", "SoundCloud"),
         ("youtube.com", "YouTube"), ("discogs.com", "Discogs"))
MAX_PAGES = 4
ENTITY_PATTERN = re.compile(r"^Q\d+$")
_TITLE_ADDITION = re.compile(r"(?:\s*(?:\([^()]*\)|\[[^\[\]]*\]))+\s*$")
MAX_TITLES = 5         # albums or songs that say who it is
MAX_PHOTOS = 8
MIN_SIDE = 300         # px; the circle is seen at 64, and the editor zooms in
MIN_MAIN_SIDE = 500    # when nobody chooses
MAX_SHAPE = 2.4        # a wider one is a banner
MAX_CREDIT = 60
MAX_BUSY_WAIT = 65     # seconds, their limits are for each minute
SHORT_BUSY_WAIT = 5    # when there are photos already


class ArtistPhoto(NamedTuple):
    image: bytes
    credit: str


class PhotoSearch(NamedTuple):
    status: str
    photos: tuple = ()
    pages: tuple = ()   # ((name of the site, address))


class _FoundPhoto(NamedTuple):
    url: str
    credit: str


def _load(data):

    try:
        answer = json.loads(data) if data else {}
    except ValueError:
        return {}

    return answer if isinstance(answer, dict) else {}


def _is_id(text):
    return isinstance(text, str) and RELEASE_ID_PATTERN.match(text) is not None


# Who it is #

def _get_plain_title(title):
    """Without what is added at the end: "Cross The Line (Special Edition)", "Coco [CD 1]". Never empty."""

    plain_title = _TITLE_ADDITION.sub("", title or "")
    return plain_title if simplify(plain_title) else title


def _find_by_titles(artist, kind, field, titles, fetch):
    """The id of the artist called this who made most of these albums ("release-group") or songs ("recording")."""

    titles = [_get_plain_title(title) for title in titles]
    names = " OR ".join(f'{field}:"{escape_query(title)}"' for title in list(dict.fromkeys(titles))[:MAX_TITLES])
    data = _load(fetch(MUSICBRAINZ_URL % (kind, quote(f'artist:"{escape_query(artist)}" AND ({names})'))))
    wanted = {simplify(title) for title in titles}
    counts = Counter()

    for item in data.get(f"{kind}s") or []:
        if simplify(_get_plain_title(item.get("title"))) not in wanted:
            continue

        for credit in item.get("artist-credit") or []:
            found = credit.get("artist") or {} if isinstance(credit, dict) else {}

            if _is_id(found.get("id")) and simplify(artist) in {
                    simplify(found.get("name")), simplify(credit.get("name"))}:
                counts[found["id"]] += 1

    best = counts.most_common(2)

    if not best or (len(best) > 1 and best[0][1] == best[1][1]):
        return None

    return best[0][0]


def find_artist_id(artist, albums, songs, fetch, is_strict=False):
    """The id in MusicBrainz, or None when it isn't there or it can't be told which one it is. is_strict: the name isn't
    enough, they made something you have."""

    if not simplify(artist):
        return None

    for kind, field, titles in (("release-group", "releasegroup", albums), ("recording", "recording", songs)):
        titles = [title for title in titles if simplify(title)]

        if titles and (artist_id := _find_by_titles(artist, kind, field, titles, fetch)) is not None:
            return artist_id

    if is_strict:
        return None

    data = _load(fetch(MUSICBRAINZ_URL % ("artist", quote(f'artist:"{escape_query(artist)}"'))))
    found = [item["id"] for item in data.get("artists") or []
             if _is_id(item.get("id")) and int(item.get("score", 0)) >= MIN_SCORE
             and simplify(item.get("name")) == simplify(artist)]

    return found[0] if len(found) == 1 else None


# Their pages #

def _is_in_site(host, site):
    return host == site or host.endswith("." + site)


def _find_pages(artist_id, fetch, on_details):
    """(the id in Wikidata or None, ((name of the site, address))). on_details: gets all that MusicBrainz says."""

    entity_id = None
    found = {}
    details = _load(fetch(LINKS_URL % artist_id))
    on_details(details)

    for relation in details.get("relations") or []:
        url = (relation.get("url") or {}).get("resource")

        if not isinstance(url, str) or relation.get("ended"):
            continue

        try:
            parts = urlsplit(url)
            host = parts.hostname or ""
        except ValueError:
            continue

        if relation.get("type") == "wikidata":
            name = parts.path.rsplit("/", maxsplit=1)[-1]
            entity_id = name if ENTITY_PATTERN.match(name) else entity_id
            continue

        for site, name in PAGES:
            if parts.scheme in {"http", "https"} and _is_in_site(host, site):
                found.setdefault(name, parts._replace(scheme="https").geturl())

    return entity_id, tuple((name, found[name]) for _site, name in PAGES if name in found)[:MAX_PAGES]


# Wikimedia Commons #

def _get_claims(entity, name):

    values = []

    for claim in (entity.get("claims") or {}).get(name) or []:
        value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")

        if isinstance(value, str) and claim.get("rank") != "deprecated":
            values.append((claim.get("rank") != "preferred", value))

    return [value for _is_last, value in sorted(values, key=lambda value: value[0])]


def _get_credit(info):

    details = info.get("extmetadata") or {}
    author, licence = (
        " ".join(html.unescape(re.sub(r"<[^>]*>", "", str((details.get(name) or {}).get("value") or ""))).split())
        for name in ("Artist", "LicenseShortName"))

    if len(author) > MAX_CREDIT:
        author = author[:MAX_CREDIT - 1].rstrip() + "…"

    return " · ".join(filter(None, (author, licence, "Wikimedia Commons")))


def _read_pages(data):
    """[(title, how many pages use it, _FoundPhoto)]"""

    pages = []

    for page in ((_load(data).get("query") or {}).get("pages") or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        width, height = info.get("width") or 0, info.get("height") or 0

        # A PNG or an SVG is a logo or a drawing
        if (info.get("mime") != "image/jpeg" or min(width, height) < MIN_SIDE
                or max(width, height) > MAX_SHAPE * min(width, height)):
            continue

        url = str(info.get("thumburl") or info.get("url") or "").split("?", maxsplit=1)[0]
        pages.append((page.get("title"), len(page.get("globalusage") or []), _FoundPhoto(url, _get_credit(info))))

    return pages


def _find_commons_photos(artist_id, entity_id, fetch, has_others=True):
    """entity_id: in Wikidata, or None if MusicBrainz doesn't know it. Returns ([the ones that Wikidata
    says are the artist], [others, the most used first])"""

    if entity_id is None:
        results = (_load(fetch(WIKIDATA_SEARCH_URL % artist_id)).get("query") or {}).get("search") or []
        entity_id = str(results[0].get("title")) if results else ""

    if not ENTITY_PATTERN.match(entity_id):
        return [], []

    entity = (_load(fetch(WIKIDATA_URL % entity_id)).get("entities") or {}).get(entity_id) or {}
    main_titles = [f"File:{name}" for name in _get_claims(entity, PICTURE_PROPERTY)][:MAX_PHOTOS]
    main, others = [], []

    if main_titles:
        found = {title: photo for title, _num, photo in _read_pages(
            fetch(COMMONS_URL % ("titles=" + quote("|".join(main_titles)))))}
        main = [found[title] for title in main_titles if title in found]

    for category in _get_claims(entity, CATEGORY_PROPERTY)[:1] if has_others else ():
        pages = _read_pages(fetch(COMMONS_URL % (
            "generator=categorymembers&gcmtype=file&gcmlimit=50&gcmtitle=" + quote(f"Category:{category}"))))

        # Without anyone using it, it may well be the audience from far away
        others = [photo for title, num_uses, photo in sorted(pages, key=lambda page: -page[1])
                  if num_uses and title not in main_titles]

    return main, others


# TheAudioDB #

def _find_audiodb_photos(artist_id, fetch, fields=AUDIODB_FIELDS):

    for artist in _load(fetch(AUDIODB_URL % artist_id)).get("artists") or []:
        if artist.get("strMusicBrainzID") == artist_id:
            return [_FoundPhoto(artist[field], "TheAudioDB") for field in fields if artist.get(field)]

    return []


# All together #

def _is_image_url(url):

    try:
        parts = urlsplit(url)
        return parts.scheme == "https" and (parts.hostname or "").endswith(IMAGE_HOSTS)

    except (AttributeError, TypeError, ValueError):
        return False


def _is_photo(image, min_side=MIN_SIDE):

    if not image or not is_cover_image(image) or not is_safe_cover(image):
        return False

    size = get_picture_size(image)
    return size is not None and min(size) >= min_side


def find_photos(artist, albums, songs, fetch_slowly, fetch, on_details=lambda _details: None):
    """([ArtistPhoto], the most known first; their pages in other sites; whether all the sites answered). fetch_slowly:
    for MusicBrainz. fetch(address, how long to wait if it's busy). Both raise NoConnectionError."""

    artist_id = find_artist_id(artist, albums, songs, fetch_slowly)

    if artist_id is None:
        return [], (), True

    is_complete = True

    def try_to(function, *args, default=None):

        nonlocal is_complete

        try:
            return function(*args)

        except NoConnectionError as error:
            # What the others have is still good
            log.add_debug("Artist photos: a site doesn't answer: %s", error)
            is_complete = False
            return default

    entity_id, pages = try_to(_find_pages, artist_id, fetch_slowly, on_details, default=(None, ()))
    fans = try_to(_find_audiodb_photos, artist_id, lambda url: fetch(url, MAX_BUSY_WAIT), default=[])
    max_wait = SHORT_BUSY_WAIT if fans else MAX_BUSY_WAIT
    main, others = try_to(
        _find_commons_photos, artist_id, entity_id, lambda url: fetch(url, max_wait), default=([], []))
    photos = []

    for found in dict.fromkeys((*fans[:1], *main, *fans[1:], *others)):
        if len(photos) >= MAX_PHOTOS:
            break

        if not _is_image_url(found.url):
            continue

        image = try_to(fetch, found.url, SHORT_BUSY_WAIT if photos else MAX_BUSY_WAIT)

        if _is_photo(image):
            photos.append(ArtistPhoto(image, found.credit))

    return photos, pages, is_complete


def find_main_photo(artist, albums, songs, fetch_slowly, fetch, on_details=lambda _details: None):
    """As find_photos, only the one that a site has as the picture of the artist, for when nobody chooses: large, and
    of someone who surely made what you have."""

    artist_id = find_artist_id(artist, albums, songs, fetch_slowly, is_strict=True)
    is_complete = True

    def fetch_shortly(url):
        return fetch(url, SHORT_BUSY_WAIT)

    if artist_id is None:
        return [], (), True

    try:
        # Also where they are from, which is in the same answer
        entity_id = _find_pages(artist_id, fetch_slowly, on_details)[0]
    except NoConnectionError:
        # Wikidata can also be asked by the id of MusicBrainz
        entity_id = None

    for find in (lambda: _find_audiodb_photos(artist_id, fetch_shortly, AUDIODB_FIELDS[:1]),
                 lambda: _find_commons_photos(artist_id, entity_id, fetch_shortly, has_others=False)[0][:1]):
        try:
            for found in find():
                image = fetch_shortly(found.url) if _is_image_url(found.url) else None

                if _is_photo(image, MIN_MAIN_SIDE):
                    return [ArtistPhoto(image, found.credit)], (), True

        except NoConnectionError as error:
            log.add_debug("Artist photos: a site doesn't answer: %s", error)
            is_complete = False

    return [], (), is_complete


class _NotWantedError(Exception):
    pass


def _search(find, artist, albums, songs, callback, is_wanted):

    def check():
        if not is_wanted():
            raise _NotWantedError

    def fetch(url, max_wait):

        check()

        try:
            return core.covers.fetch(url, max_wait, is_wanted)
        finally:
            check()

    def fetch_slowly(url):
        check()
        return core.covers.fetch_slowly(url)

    def save_place(details):
        events.invoke_main_thread(sdartistplaces.save, artist, details, _load, is_wanted)

    try:
        photos, pages, is_complete = find(artist, albums, songs, fetch_slowly, fetch, save_place)

    except _NotWantedError:
        return

    except Exception as error:  # pylint: disable=broad-except
        # Whatever it is, who asked is waiting for the answer
        log.add_debug("Artist photos: MusicBrainz doesn't answer: %s", error)
        photos, pages, is_complete = [], (), False

    # That there's none is only said when all of them have said so
    status = FOUND if photos else NOT_FOUND if is_complete else NO_CONNECTION
    events.invoke_main_thread(callback, PhotoSearch(status, tuple(photos), pages))


def search(artist, albums, songs, callback, is_wanted=lambda: True):
    """callback(PhotoSearch), in the main thread. albums and songs: titles of what you have by them. is_wanted(): asked
    before each request, in another thread. Once it isn't, nothing else is sent and there's no callback."""
    core.covers.add_job(_search, find_photos, artist, albums, songs, callback, is_wanted)


def search_main(artist, albums, songs, callback, is_wanted=lambda: True):
    """As search(), with one photo at most: the main one."""
    core.covers.add_job(_search, find_main_photo, artist, albums, songs, callback, is_wanted)
