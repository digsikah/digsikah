# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Photos of an artist of your collection, only when you ask for them. Who the artist is comes from MusicBrainz: many
share a name, so it's the one who made an album or a song you have, or the only one called that. With their id, the
photos come from Wikimedia Commons (those of Wikipedia, with a free licence) and from TheAudioDB (made by fans).

The first one is the most known: the picture of TheAudioDB, or the one of Wikidata if it's a much newer portrait. The
newest one isn't always better: those of Wikipedia are often of a concert, from far away. Of the others, the newest
first, and then those that more pages of Wikipedia and its sister sites use. Logos are left out: they can't be read in
a small circle.

MusicBrainz also knows their pages in other sites, whose pictures can't be taken by a program: they're only offered to
be opened in the browser, where you can copy one."""

import html
import json
import re
import time

from collections import Counter
from typing import NamedTuple
from urllib.parse import quote
from urllib.parse import urlsplit

from pynicotine import sdartistplaces
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.sdcovers import FOUND
from pynicotine.sdcovers import NO_CONNECTION
from pynicotine.sdcovers import NOT_FOUND
from pynicotine.sdcovers import NoConnectionError
from pynicotine.sdcovers import RELEASE_ID_PATTERN
from pynicotine.sdcovers import escape_query
from pynicotine.sdcovers import is_cover_image
from pynicotine.sdcovers import simplify
from pynicotine.sdfind import fold
from pynicotine.sdsafety import get_picture_size
from pynicotine.sdsafety import is_safe_cover

MUSICBRAINZ_URL = "https://musicbrainz.org/ws/2/%s/?query=%s&fmt=json&limit=100"
LINKS_URL = "https://musicbrainz.org/ws/2/artist/%s?inc=url-rels&fmt=json"
WIKIDATA_SEARCH_URL = ("https://www.wikidata.org/w/api.php?action=query&list=search&format=json&srlimit=%i"
                       "&srsearch=haswbstatement:%s")
WIKIDATA_URL = "https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&props=claims&ids=%s"
COMMONS_URL = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo|globalusage"
               "&iiprop=url|size|mime|extmetadata&iiextmetadatafilter=LicenseShortName|Artist|DateTimeOriginal"
               "&iiurlwidth=1280&gulimit=500&guprop=namespace&%s")
MAX_ENTITIES = 50      # that Wikidata and Commons take in one request
AUDIODB_URL = "https://www.theaudiodb.com/api/v1/json/123/artist-mb.php?i=%s"  # 123 is the key they give to everyone
AUDIODB_SITE = "www.theaudiodb.com"
NUM_KEPT_REQUESTS = 2
AUDIODB_FIELDS = ("strArtistThumb", "strArtistFanart", "strArtistFanart2", "strArtistFanart3", "strArtistFanart4")
IMAGE_HOSTS = (".wikimedia.org", ".theaudiodb.com")
ID_PROPERTY, PICTURE_PROPERTY, CATEGORY_PROPERTY = "P434", "P18", "P373"
PAGES = (("bandcamp.com", "Bandcamp"), ("instagram.com", "Instagram"), ("soundcloud.com", "SoundCloud"),
         ("youtube.com", "YouTube"), ("discogs.com", "Discogs"))
MAX_PAGES = 4
ENTITY_PATTERN = re.compile(r"^Q\d+$")
_TITLE_ADDITION = re.compile(r"(?:\s*(?:\([^()]*\)|\[[^\[\]]*\]|\s[EL]P\b))+\s*$", re.IGNORECASE)
MAX_TITLES = 5         # albums or songs that say who it is
MAX_ANSWERS = 100      # what MusicBrainz gives at once
MAX_QUERY = 4000       # characters of an address
MIN_TAGS = 3           # of the genres of someone known, when several have the same name
NUM_TIMES_KNOWN = 3    # as many as the next one, at least
COMMON_WORDS = {"and", "music", "other", "the"}
PORTRAIT_SHAPE = 1.2
MUCH_NEWER = 4         # years
OLD_YEAR = 2013        # the last one when TheAudioDB didn't say when a picture was uploaded
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_UPLOAD_TIME = re.compile(r"(1[3-9]\d{8})\.\w+$")
_ARTICLE = re.compile(r"^the\s+(?=\S)", re.IGNORECASE)
_WORD = re.compile(r"\w+")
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
    year: int = 0              # when it was made, or uploaded, or 0
    is_portrait: bool = False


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
    """Without what is added at the end: "Cross The Line (Special Edition)", "Coco [CD 1]", "Shine EP". Never empty."""

    plain_title = _TITLE_ADDITION.sub("", title or "")
    return plain_title if simplify(plain_title) else title


def _get_titles_query(artist, field, titles):

    titles = list(dict.fromkeys(_get_plain_title(title) for title in titles))[:MAX_TITLES]
    names = " OR ".join(f'{field}:"{escape_query(title)}"' for title in titles)
    return f'(artist:"{escape_query(artist)}" AND ({names}))'


def _find_in_answer(artist, titles, items):
    """The id of the one called this who made most of these, or None."""

    wanted = {simplify(_get_plain_title(title)) for title in titles}
    counts = Counter()

    for item in items:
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


def _find_by_titles(kind, field, titles, fetch):
    """titles: {artist: albums ("release-group") or songs ("recording")}. Returns {artist: id} of those who are found.
    They're all asked for at once, because MusicBrainz takes one request per second."""

    titles = {artist: named for artist, all_titles in titles.items()
              if simplify(artist) and (named := [title for title in all_titles if simplify(title)])}
    groups = [list(titles)] if titles else []
    ids = {}

    while groups:
        group = groups.pop()
        half = len(group) // 2
        query = quote(" OR ".join(_get_titles_query(artist, field, titles[artist]) for artist in group))
        data = _load(fetch(MUSICBRAINZ_URL % (kind, query))) if not half or len(query) <= MAX_QUERY else {}

        if not data:
            # Too long, or one of them can't be asked for
            groups += [group[half:], group[:half]] if half else []
            continue

        items = data.get(f"{kind}s") or []
        found = {artist: artist_id for artist in group
                 if (artist_id := _find_in_answer(artist, titles[artist], items)) is not None}
        ids.update(found)

        if int(data.get("count") or 0) <= MAX_ANSWERS:
            continue

        # Someone with many songs may have left no room for the others
        if found:
            groups += [[artist for artist in group if artist not in found]] if len(found) < len(group) else []
        elif half:
            groups += [group[half:], group[:half]]

    return ids


def _get_name_key(name):
    """The same for "The Black Eyed Peas" and "Black Eyed Peas"."""

    words = str(name or "").split()
    return simplify(" ".join(words[1:]) if len(words) > 1 and words[0].casefold() == "the" else name)


def _get_words(texts):
    return {word for text in texts for word in _WORD.findall(fold(text or "")[0]) if word not in COMMON_WORDS}


def _pick_by_name(artist, items, genres):
    """The only one of these called this, or the one that is known much more than the others, if they make one of these
    genres (None: any will do). Who has the same name and isn't known at all could be yours."""

    key = _get_name_key(artist)
    found = []

    for item in items:
        names = (item.get("name"), *(alias.get("name") for alias in item.get("aliases") or []))

        if _is_id(item.get("id")) and key in map(_get_name_key, names):
            found.append((item["id"], [tag.get("name") for tag in item.get("tags") or []]))

    if len(found) == 1:
        return found[0][0]

    found.sort(key=lambda item: -len(item[1]))

    if not found or len(found[0][1]) < max(MIN_TAGS, NUM_TIMES_KNOWN * len(found[1][1])):
        return None

    artist_id, tags = found[0]
    return artist_id if genres is None or _get_words(tags) & _get_words(genres) else None


def _find_by_name(artists, fetch):
    """artists: {name: genres, or None}. Returns {name: id}. For those whose titles MusicBrainz doesn't have, or not
    written the same: a compilation, "Halfway Tree" and "Half Way Tree", or a remix by someone else."""

    groups = [list(artists)] if artists else []
    ids = {}

    while groups:
        group = groups.pop()
        half = len(group) // 2
        query = quote(" OR ".join(
            f'{field}:"{escape_query(name)}"' for artist in group
            for name in dict.fromkeys((artist, _ARTICLE.sub("", artist))) for field in ("artist", "alias")))
        data = _load(fetch(MUSICBRAINZ_URL % ("artist", query))) if not half or len(query) <= MAX_QUERY else {}

        if half and (not data or int(data.get("count") or 0) > MAX_ANSWERS):
            # Too long, or a common name leaves no room for the others
            groups += [group[half:], group[:half]]
            continue

        for artist in group:
            if (artist_id := _pick_by_name(artist, data.get("artists") or [], artists[artist])) is not None:
                ids[artist] = artist_id

    return ids


def find_artist_ids(artists, fetch):
    """{name: id in MusicBrainz} of those who surely made something you have, or else can hardly be anyone else.
    artists: [ArtistTitles]"""

    ids = _find_by_titles("release-group", "releasegroup", {artist.name: artist.albums for artist in artists}, fetch)
    ids.update(_find_by_titles(
        "recording", "recording", {artist.name: artist.songs for artist in artists if artist.name not in ids}, fetch))
    ids.update(_find_by_name(
        {artist.name: artist.genres for artist in artists if artist.name not in ids and simplify(artist.name)}, fetch))
    return ids


def find_artist_id(artist, albums, songs, fetch):
    """The id in MusicBrainz, or None when it isn't there or it can't be told which one it is."""

    if not simplify(artist):
        return None

    for kind, field, titles in (("release-group", "releasegroup", albums), ("recording", "recording", songs)):
        if (ids := _find_by_titles(kind, field, {artist: titles}, fetch)):
            return ids[artist]

    # You see who it is
    return _find_by_name({artist: None}, fetch).get(artist)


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


def _load_answer(data, name):
    """Wikimedia says that it's too busy as any other answer: it isn't that there's nothing."""

    answer = _load(data)

    if "error" in answer and name not in answer:
        raise NoConnectionError(f"wikimedia says {answer['error']}")

    return answer.get(name) or {}


def _get_year(text):
    """Of "2018-10-11", "11 October 2018" or what is written there, or 0."""

    years = _YEAR.findall(re.sub(r"<[^>]*>", "", str(text or "")))
    return int(years[0]) if years else 0


def _read_pages(data):
    """[(title, how many pages use it, _FoundPhoto)]"""

    pages = []

    for page in (_load_answer(data, "query").get("pages") or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        width, height = info.get("width") or 0, info.get("height") or 0

        # A PNG or an SVG is a logo or a drawing
        if (info.get("mime") != "image/jpeg" or min(width, height) < MIN_SIDE
                or max(width, height) > MAX_SHAPE * min(width, height)):
            continue

        url = str(info.get("thumburl") or info.get("url") or "").split("?", maxsplit=1)[0]
        date = ((info.get("extmetadata") or {}).get("DateTimeOriginal") or {}).get("value")
        pages.append((page.get("title"), len(page.get("globalusage") or []), _FoundPhoto(
            url, _get_credit(info), _get_year(date), height >= PORTRAIT_SHAPE * width)))

    return pages


def _find_entities(artist_ids, fetch):
    """The ids in Wikidata of the ones with these ids in MusicBrainz."""

    query = quote("|".join(f"{ID_PROPERTY}={artist_id}" for artist_id in artist_ids))
    results = _load_answer(fetch(WIKIDATA_SEARCH_URL % (len(artist_ids), query)), "query").get("search") or []
    return [title for result in results if ENTITY_PATTERN.match(title := str(result.get("title")))]


def _get_entities(entity_ids, fetch):
    return _load_answer(fetch(WIKIDATA_URL % quote("|".join(entity_ids))), "entities")


def _find_commons_photos(artist_id, entity_id, fetch):
    """entity_id: in Wikidata, or None if MusicBrainz doesn't know it. Returns ([the ones that Wikidata
    says are the artist], [others, the most used first])"""

    if entity_id is None:
        entity_id = next(iter(_find_entities([artist_id], fetch)), None)

    if entity_id is None:
        return [], []

    entity = _get_entities([entity_id], fetch).get(entity_id) or {}
    main_titles = [f"File:{name}" for name in _get_claims(entity, PICTURE_PROPERTY)][:MAX_PHOTOS]
    main, others = [], []

    if main_titles:
        found = {title: photo for title, _num, photo in _read_pages(
            fetch(COMMONS_URL % ("titles=" + quote("|".join(main_titles)))))}
        main = [found[title] for title in main_titles if title in found]

    for category in _get_claims(entity, CATEGORY_PROPERTY)[:1]:
        pages = _read_pages(fetch(COMMONS_URL % (
            "generator=categorymembers&gcmtype=file&gcmlimit=50&gcmtitle=" + quote(f"Category:{category}"))))

        # Without anyone using it, it may well be the audience from far away
        others = [photo for title, num_uses, photo in sorted(pages, key=lambda page: -page[1])
                  if num_uses and title not in main_titles]

    return main, others


# TheAudioDB #

def _get_upload_year(url):
    """Their files are called with the time when they were uploaded: xqqwty1533240164.jpg. 0 for the oldest ones."""

    found = _UPLOAD_TIME.search(url)
    return time.gmtime(int(found[1])).tm_year if found else 0


def _find_audiodb_photos(artist_id, fetch, fields=AUDIODB_FIELDS):

    for artist in _load(fetch(AUDIODB_URL % artist_id)).get("artists") or []:
        if artist.get("strMusicBrainzID") == artist_id:
            # Some of the old ones are still written with http
            urls = [re.sub("^http:", "https:", str(artist[field])) for field in fields if artist.get(field)]
            return [_FoundPhoto(url, "TheAudioDB", _get_upload_year(url)) for url in urls]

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


def _sort_photos(fans, main, others):
    """fans: those of TheAudioDB. main: those of Wikidata. Both, with the main one first."""

    first = [*fans[:1], *main[:1]]

    if len(first) == 2 and main[0].is_portrait and main[0].year >= (fans[0].year or OLD_YEAR) + MUCH_NEWER:
        first.reverse()

    rest = sorted((*fans[1:], *main[1:]), key=lambda photo: -photo.year)
    return list(dict.fromkeys((*first, *rest, *others)))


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

    for found in _sort_photos(fans, main, others):
        if len(photos) >= MAX_PHOTOS:
            break

        if not _is_image_url(found.url):
            continue

        image = try_to(fetch, found.url, SHORT_BUSY_WAIT if photos else MAX_BUSY_WAIT)

        if _is_photo(image):
            photos.append(ArtistPhoto(image, found.credit))

    return photos, pages, is_complete


# Only the one that a site has as the picture of the artist, for when nobody chooses #

def _get_main_photo(found, fetch):
    """An ArtistPhoto if it's a large one, or None."""

    image = fetch(found.url, SHORT_BUSY_WAIT) if _is_image_url(found.url) else None
    return ArtistPhoto(image, found.credit) if _is_photo(image, MIN_MAIN_SIDE) else None


def find_main_photo(artist_id, fetch):
    """The one of TheAudioDB, or None."""

    for found in _find_audiodb_photos(artist_id, lambda url: fetch(url, SHORT_BUSY_WAIT), AUDIODB_FIELDS[:1]):
        return _get_main_photo(found, fetch)

    return None


def find_main_links(artist_ids, fetch):
    """{id: _FoundPhoto} of Wikimedia Commons, for as many as MAX_ENTITIES in the same three requests: they're the ones
    that it complains about soonest."""

    def fetch_shortly(url):
        return fetch(url, SHORT_BUSY_WAIT)

    entity_ids = _find_entities(artist_ids, fetch_shortly)[:MAX_ENTITIES]
    titles = {}

    for entity in _get_entities(entity_ids, fetch_shortly).values() if entity_ids else ():
        for artist_id in _get_claims(entity, ID_PROPERTY):
            for name in _get_claims(entity, PICTURE_PROPERTY)[:1] if artist_id in artist_ids else ():
                titles.setdefault(artist_id, f"File:{name}")

    if not titles:
        return {}

    found = {title: photo for title, _num, photo in _read_pages(
        fetch_shortly(COMMONS_URL % ("titles=" + quote("|".join(dict.fromkeys(titles.values()))))))}
    return {artist_id: found[title] for artist_id, title in titles.items() if title in found}


class _NotWantedError(Exception):
    pass


def _create_fetchers(is_wanted, is_patient=False):
    """(fetch_slowly, fetch), which raise _NotWantedError. is_patient: what is asked for meanwhile goes first."""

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
        return core.covers.fetch_slowly(url, is_patient)

    return fetch_slowly, fetch


def _get_status(is_found, is_complete):
    """That there's none is only said when all of them have said so."""
    return FOUND if is_found else NOT_FOUND if is_complete else NO_CONNECTION


def _search(artist, albums, songs, callback, is_wanted):

    def save_place(details):

        if not _save_known(artist, details, is_wanted):
            # After the photos
            core.covers.add_job(_find_area, artist, details, is_wanted)

    try:
        photos, pages, is_complete = find_photos(artist, albums, songs, *_create_fetchers(is_wanted), save_place)

    except _NotWantedError:
        return

    except Exception as error:  # pylint: disable=broad-except
        # Whatever it is, who asked is waiting for the answer
        log.add_debug("Artist photos: MusicBrainz doesn't answer: %s", error)
        photos, pages, is_complete = [], (), False

    events.invoke_main_thread(callback, PhotoSearch(_get_status(photos, is_complete), tuple(photos), pages))


def _ask(find, callback, is_wanted):
    """callback(what find(fetch_slowly, fetch) returns, or NO_CONNECTION)"""

    try:
        answer = find(*_create_fetchers(is_wanted, is_patient=True))

    except _NotWantedError:
        return

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Artist photos: a site doesn't answer: %s", error)
        answer = NO_CONNECTION

    events.invoke_main_thread(callback, answer)


def _identify(artists, callback, is_wanted):

    ids = {}

    def find(fetch_slowly, _fetch):
        ids.update(find_artist_ids(artists, fetch_slowly))
        return ids

    _ask(find, callback, is_wanted)

    if ids:
        # After the photos that are waiting
        core.covers.add_job(_find_places, ids, is_wanted)


def _find_places(ids, is_wanted):
    """Where they are from, also for all of them at once."""

    fetch_slowly, _fetch = _create_fetchers(is_wanted, is_patient=True)

    try:
        _save_places(ids, fetch_slowly, is_wanted)

    except (_NotWantedError, NoConnectionError):
        pass


def _find_area(artist, details, is_wanted):

    fetch_slowly, _fetch = _create_fetchers(is_wanted, is_patient=True)

    try:
        _save_from_areas({artist: details}, fetch_slowly, is_wanted)

    except (_NotWantedError, NoConnectionError):
        pass


def _save_known(artist, details, is_wanted):
    """What MusicBrainz says of an artist. Whether that's all: if not, the region of their city is still to be asked
    for, and the country when it isn't there."""

    is_complete = sdartistplaces.get_region_area_id(details) is None and sdartistplaces.get_area_id(details) is None

    # It does nothing when the country isn't known
    events.invoke_main_thread(sdartistplaces.save, artist, details, _load, is_wanted, () if is_complete else None)
    return is_complete


def _save_from_areas(details, fetch_slowly, is_wanted):
    """details: {artist: what MusicBrainz says} of those whose city or region is known."""

    area_ids = {artist: (sdartistplaces.get_region_area_id(artist_details)
                         or sdartistplaces.get_area_id(artist_details))
                for artist, artist_details in details.items()}
    areas = sdartistplaces.find_area_places(list(dict.fromkeys(area_ids.values())), fetch_slowly, _load)

    for artist, area_id in area_ids.items():
        artist_details, area = details[artist], areas[area_id]

        if sdartistplaces.get_area_id(artist_details) is not None:
            artist_details = {**artist_details, "country": area.country}

        events.invoke_main_thread(sdartistplaces.save, artist, artist_details, _load, is_wanted, area.regions)


def _save_places(ids, fetch_slowly, is_wanted):

    data = _load(fetch_slowly(MUSICBRAINZ_URL % ("artist", quote(f"arid:({' OR '.join(ids.values())})"))))
    details = {item.get("id"): item for item in data.get("artists") or []}
    from_areas = {artist: details[artist_id] for artist, artist_id in ids.items()
                  if artist_id in details and not _save_known(artist, details[artist_id], is_wanted)}

    # Last: the countries are saved already if the connection is lost
    if from_areas:
        _save_from_areas(from_areas, fetch_slowly, is_wanted)


def search(artist, albums, songs, callback, is_wanted=lambda: True):
    """callback(PhotoSearch), in the main thread. albums and songs: titles of what you have by them. is_wanted(): asked
    before each request, in another thread. Once it isn't, nothing else is sent and there's no callback."""
    core.covers.add_job(_search, artist, albums, songs, callback, is_wanted)


# These are for when nobody chooses. Their callbacks, in the main thread, get NO_CONNECTION when a site is busy #

def identify(artists, callback, is_wanted):
    """callback({name: id} of those who surely made what you have). artists: [ArtistTitles], all in the same few
    requests."""
    core.covers.add_job(_identify, artists, callback, is_wanted)


def search_places(artists, callback, is_wanted):
    """Only where they are from, and it's saved. callback(True), also when it isn't known. artists: [ArtistTitles]"""

    def find(fetch_slowly, _fetch):

        if ids := find_artist_ids(artists, fetch_slowly):
            _save_places(ids, fetch_slowly, is_wanted)

        return True

    core.covers.add_job(_ask, find, callback, is_wanted)


def search_main(artist_id, callback, is_wanted):
    """callback(ArtistPhoto or None). Not more often than get_main_wait() says."""
    core.covers.add_job(_ask, lambda _fetch_slowly, fetch: find_main_photo(artist_id, fetch), callback, is_wanted)


def search_links(artist_ids, callback, is_wanted):
    """callback({id: link}), for those without a photo in search_main()."""
    core.covers.add_job(_ask, lambda _fetch_slowly, fetch: find_main_links(artist_ids, fetch), callback, is_wanted)


def open_link(link, callback, is_wanted):
    """callback(ArtistPhoto or None)"""
    core.covers.add_job(_ask, lambda _fetch_slowly, fetch: _get_main_photo(link, fetch), callback, is_wanted)


def get_main_wait():
    """Seconds until another main photo can be searched for. Some requests are left for when you search for one."""
    return core.covers.get_wait_time(AUDIODB_SITE, NUM_KEPT_REQUESTS)
