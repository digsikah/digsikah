# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where the artists of your collection are from, for their page and for the fun facts of Statistics. It comes in the
answer of MusicBrainz when their photo is searched for. If you let Digsikah add pictures on its own, those that
already had one are asked about too, once. When only the city or the region is known, MusicBrainz is asked which
country and regions it's in, once each time that Digsikah is open. For a band that began in a city, Wikidata is asked
how that city is called in each language, without saying who it's for."""

import re

from typing import NamedTuple
from urllib.parse import quote

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.sdcovers import NoConnectionError
from pynicotine.sdcovers import RELEASE_ID_PATTERN
from pynicotine.sddb import try_to_save
from pynicotine.sdplacenames import get_short_name
from pynicotine.sdterritories import find_chosen
from pynicotine.sdterritories import get_chosen
from pynicotine.sdterritories import is_territory
from pynicotine.sdfind import fold_text
from pynicotine.utils import get_language

NAME_LANGUAGES = ("ca", "es", "fr", "de", "it", "eu", "en")
CITY_SEARCH_URL = ("https://www.wikidata.org/w/api.php?action=query&list=search&format=json&srlimit=1"
                   "&srsearch=haswbstatement:P982=%s")
CITY_URL = ("https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&props=labels|claims&languages="
            + "|".join(NAME_LANGUAGES) + "&ids=%s")
COUNTRY_URL = "https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&props=claims&ids=%s"
COUNTRY_PROPERTY, COUNTRY_CODE_PROPERTY = "P17", "P297"
AREAS_URL = "https://musicbrainz.org/ws/2/area/?query=%s&fmt=json&limit=100"
MAX_AREA_LEVELS = 6   # a district, its city, the county, the province, the region and the country
MAX_AREAS = 50        # asked about at once
COUNTRY_PATTERN = re.compile(r"^[A-Z]{2}$")
REGION_PATTERN = re.compile(r"^[A-Z]{2}-[A-Z0-9]{1,3}$")
ENTITY_PATTERN = re.compile(r"^Q\d+$")
NOT_COUNTRIES = frozenset(("XE", "XW", "XC", "XG", "SU", "YU"))  # Europe, the world and the ones that are no more
BAND_TYPES = frozenset(("Group", "Orchestra", "Choir"))
MAX_CITY_NAME = 40
MAX_BUSY_WAIT = 5
_asked_cities = set()   # those that are being searched for, only in the main thread
_known_areas = {}       # {id of a city or region: AreaPlace}, until Digsikah closes


class ArtistPlace(NamedTuple):

    country: str
    city: str = ""   # in the language of the program
    regions: "tuple[str, ...] | None" = None   # from the smallest to the largest; None: not asked yet
    own_territory: "str | None" = None         # what you say of this artist
    territory: "str | None" = None             # shown instead of the country: yours, or one you chose for all of them


class AreaPlace(NamedTuple):

    country: "str | None" = None   # when it's known, and is only one
    regions: tuple = ()            # what it's in, from the smallest to the largest: "ES-B", "ES-CT"


def _is_id(text):
    return isinstance(text, str) and RELEASE_ID_PATTERN.match(text) is not None


def _is_country(code):
    return isinstance(code, str) and COUNTRY_PATTERN.match(code) is not None and code not in NOT_COUNTRIES


def get_area_id(details):
    """The city or region of an artist whose country MusicBrainz doesn't say, or None."""

    area = details.get("area")

    if details.get("country") or not isinstance(area, dict) or area.get("type") == "Country":
        return None

    area_id = area.get("id")
    return area_id if _is_id(area_id) else None


def _is_region(area):
    """A city or a region, and not a whole country."""
    return isinstance(area, dict) and area.get("type") != "Country" and not area.get("iso-3166-1-codes")


def get_region_area_id(details):
    """The city or region that tells which region of its country an artist is from, or None. Of a person, not the one
    where they were born."""

    area = details.get("area")

    if not _is_region(area) and details.get("type") in BAND_TYPES:
        area = details.get("begin-area")

    return area["id"] if _is_region(area) and _is_id(area.get("id")) else None


def _read_area_countries(area):
    """Of its codes: "FR", or "FR-31" for a part of it."""

    codes = area.get("iso-3166-1-codes") or [str(code)[:2] for code in area.get("iso-3166-2-codes") or []]
    return {code for code in codes if _is_country(code)}


def _read_area(area):
    """(its countries, its codes as a region, {what it's part of: whether it's a country})"""

    parents = {
        parent["id"]: parent.get("type") == "Country"
        for group in area.get("relation-list") or [] for relation in group.get("relations") or []
        if relation.get("type") == "part of" and relation.get("direction") == "backward" and not relation.get("ended")
        and isinstance(parent := relation.get("area") or {}, dict) and _is_id(parent.get("id"))}
    regions = sorted(code for code in area.get("iso-3166-2-codes") or []
                     if isinstance(code, str) and REGION_PATTERN.match(code))

    return _read_area_countries(area), regions, parents


def _get_area_place(countries, regions):

    country = next(iter(countries)) if len(countries) == 1 else None
    regions = tuple(region for region in dict.fromkeys(regions) if region[:2] == country)

    # In two regions at once, such as a mountain range: which one isn't said
    return AreaPlace(country, regions if sum(map(is_territory, regions)) <= 1 else ())


def find_area_places(area_ids, fetch, load):
    """{id: AreaPlace} of some cities and regions. They're all asked for at once, one level at a time: what they're part
    of, up to the country. Raises NoConnectionError."""

    areas = {}   # {id: what _read_area() says}
    levels = {area_id: {area_id} for area_id in area_ids if area_id not in _known_areas}
    countries = {area_id: set() for area_id in levels}
    regions = {area_id: [] for area_id in levels}

    for _number in range(MAX_AREA_LEVELS):
        wanted = sorted({area_id for level in levels.values() for area_id in level} - set(areas))[:MAX_AREAS]

        if wanted:
            data = load(fetch(AREAS_URL % quote(f"aid:({' OR '.join(wanted)})")))
            areas.update({area_id: (set(), [], {}) for area_id in wanted})
            areas.update({area["id"]: _read_area(area) for area in data.get("areas") or [] if area.get("id") in areas})

        for area_id, level in list(levels.items()):
            if not level <= set(areas):
                # Too many at once: in the next request
                continue

            found = [areas[asked_id] for asked_id in sorted(level)]

            if not countries[area_id]:
                countries[area_id] = {country for codes, _regions, _parents in found for country in codes}

            regions[area_id] += [region for _codes, codes, _parents in found for region in codes]

            # The country itself says nothing new, once it's known
            parents = {parent_id for _codes, _regions, parent_ids in found
                       for parent_id, is_country in parent_ids.items()
                       if not (is_country and countries[area_id])}

            if parents:
                levels[area_id] = parents
            else:
                del levels[area_id]

        if not levels:
            break

    # Also those with too many levels, with what is known of them
    _known_areas.update({
        area_id: _get_area_place(countries[area_id], regions[area_id]) for area_id in countries})
    return {area_id: _known_areas[area_id] for area_id in area_ids}


def read_place(details):
    """(country, id of the city or None) of the answer of MusicBrainz about an artist, or None when it doesn't say the
    country. Of a person, the city would only be the one where they were born."""

    country = details.get("country")

    if not _is_country(country):
        return None

    area = details.get("begin-area")

    if details.get("type") not in BAND_TYPES or not isinstance(area, dict) or (
            area.get("iso-3166-1-codes") or area.get("type") == "Country"):
        return country, None

    city_id = area.get("id")
    return country, city_id if _is_id(city_id) else None


def _get_values(entity, name):
    """What Wikidata says now: the preferred ones when there are."""

    claims = [claim for claim in (entity.get("claims") or {}).get(name) or [] if claim.get("rank") != "deprecated"]
    claims = [claim for claim in claims if claim.get("rank") == "preferred"] or claims
    return [((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value") for claim in claims]


def find_city_names(city_id, country, fetch, load):
    """{language: name}, empty when it isn't known or it's now in another country. Raises NoConnectionError."""

    def get_entity(url, entity_id):
        return (load(fetch(url % entity_id)).get("entities") or {}).get(entity_id) or {}

    results = (load(fetch(CITY_SEARCH_URL % city_id)).get("query") or {}).get("search") or []
    entity_id = str(results[0].get("title")) if results else ""

    if not ENTITY_PATTERN.match(entity_id):
        return {}

    city = get_entity(CITY_URL, entity_id)
    country_ids = [str(value.get("id")) for value in _get_values(city, COUNTRY_PROPERTY) if isinstance(value, dict)]

    if len(country_ids) != 1 or not ENTITY_PATTERN.match(country_ids[0]):
        return {}

    if country not in _get_values(get_entity(COUNTRY_URL, country_ids[0]), COUNTRY_CODE_PROPERTY):
        return {}

    names = {}

    for language in NAME_LANGUAGES:
        name = ((city.get("labels") or {}).get(language) or {}).get("value")

        if isinstance(name, str) and 0 < len(name.strip()) <= MAX_CITY_NAME:
            names[language] = " ".join(name.split())

    return names


def _get_database():

    if core.souldigger is None or core.souldigger.db is None or not core.souldigger.db.is_open:
        return None

    return core.souldigger.db


def is_available():
    """There's where to save it."""
    return _get_database() is not None


def save(artist, details, load, is_wanted, regions=None):  # pylint: disable=too-many-positional-arguments
    """In the main thread. details: the answer of MusicBrainz. load(data): the JSON of an answer. regions: of
    AreaPlace, or None when they aren't known yet. The name of the city comes later, after the photos that are waiting,
    and only once for each city."""

    database = _get_database()
    place = read_place(details)

    if database is None or place is None:
        return

    country, city_id = place

    if regions is not None:
        # The city where a band began can be in another country now
        regions = tuple(region for region in regions if region[:2] == country)

    is_saved = try_to_save(database.set_artist_place, fold_text(artist), country, city_id, regions)
    city = (city_id, country)

    if (is_saved and city_id is not None and city not in _asked_cities
            and not database.has_city_names(city_id, country)):
        _asked_cities.add(city)
        core.covers.add_job(_search_city, city_id, country, load, is_wanted)


def _search_city(city_id, country, load, is_wanted):

    names = None

    try:
        if is_wanted():
            names = find_city_names(
                city_id, country, lambda url: core.covers.fetch(url, MAX_BUSY_WAIT, is_wanted), load)

    except NoConnectionError as error:
        log.add_debug("Cannot find how a city is called: %s", error)

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Odd answer about a city: %s", error)

    events.invoke_main_thread(_save_city, city_id, country, names)


def _save_city(city_id, country, names):
    """names: None when it isn't known because nobody answered."""

    _asked_cities.discard((city_id, country))
    database = _get_database()

    if database is not None and names is not None:
        try_to_save(database.set_city_names, city_id, country, names)


def get_places():
    """{artist, from fold_text(): ArtistPlace}, only of the ones that are known."""

    database = _get_database()

    if database is None:
        return {}

    language = get_language()
    chosen = get_chosen()
    own_territories = database.get_artist_territories()
    places = {}

    for artist, (country, names, regions) in database.get_artist_places().items():
        own_territory = own_territories.get(artist)

        if own_territory is not None and not is_territory(own_territory):
            own_territory = None

        places[artist] = ArtistPlace(
            country, get_short_name(names, language, country), regions, own_territory,
            own_territory or find_chosen(regions or (), chosen))

    return places


def get_own_territories():
    """Those that you've said of some artist."""

    database = _get_database()
    codes = database.get_artist_territories().values() if database is not None else ()
    return [code for code in dict.fromkeys(codes) if is_territory(code)]


def set_own_territory(artist, code):
    """What you say of an artist. code: a territory, or None for what is known of them."""

    database = _get_database()
    return database is not None and try_to_save(database.set_artist_territory, fold_text(artist), code)
