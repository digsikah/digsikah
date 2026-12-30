# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where an artist is from: only what's sure, asked once, and never a word of who it's for."""

import json

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine import sdartistplaces
from pynicotine.sdartistplaces import ArtistPlace
from pynicotine.sdartistplaces import find_area_places
from pynicotine.sdartistplaces import find_city_names
from pynicotine.sdartistplaces import get_area_id
from pynicotine.sdartistplaces import get_region_area_id
from pynicotine.sdartistplaces import read_place
from pynicotine.sdcovers import NoConnectionError

CITY_ID = "9ddf829c-48ee-4457-a80d-f7370f24f2ec"
BAND = {"name": "Tremenda Jauría", "type": "Group", "country": "ES", "begin-area": {"id": CITY_ID, "name": "Madrid"}}


def _claim(value, rank="normal"):
    return {"rank": rank, "mainsnak": {"datavalue": {"value": value}}}


def _id(number):
    return f"1a2b3c4d-0000-4000-8000-{number:012}"


def _area(number, *parents, **codes):
    return {"id": _id(number), **codes, "relation-list": [{"relations": [
        {"type": "part of", "direction": "backward", "area": {"id": _id(parent)}} for parent in parents]}]}


class ArtistPlacesTest(TestCase):

    def setUp(self):
        sdartistplaces._known_areas.clear()  # pylint: disable=protected-access

    def test_area_id(self):

        area = {"id": CITY_ID, "type": "City"}
        self.assertEqual(get_area_id({"area": area}), CITY_ID)

        for details in ({}, {"area": None}, {"area": area, "country": "FR"}, {"area": {**area, "type": "Country"}},
                        {"area": {**area, "id": "../x"}}):
            with self.subTest(details=details):
                self.assertIsNone(get_area_id(details))

    def test_area_countries(self):
        """Of a city, the country of what it's part of. All in one request for each level, and only once."""

        areas = [
            _area(1, 2), _area(2, 3), _area(3, **{"iso-3166-2-codes": ["US-NY"]}),   # Brooklyn
            _area(4, 5), _area(5, 6, **{"iso-3166-2-codes": ["FR-31"]}),
            _area(7, 8, 9), _area(8, **{"iso-3166-1-codes": ["ES"]}), _area(9, **{"iso-3166-1-codes": ["FR"]}),
            _area(10, 11), _area(11, **{"iso-3166-1-codes": ["SU"]}),   # a country that is no more
            _area(12, 13), _area(13, 12),   # each one part of the other
            _area(14)
        ]
        urls = []

        def fetch(url):
            urls.append(url)
            return {"areas": [area for area in areas if area["id"] in url]}

        def find(*numbers):
            places = find_area_places([_id(number) for number in numbers], fetch, lambda data: data)
            return {area_id: place.country for area_id, place in places.items() if place.country is not None}

        self.assertEqual(find(1, 4, 7, 10, 14, 15), {_id(1): "US", _id(4): "FR"})
        self.assertEqual(len(urls), 3)
        self.assertEqual(find(1, 7), {_id(1): "US"})
        self.assertEqual(len(urls), 3)
        self.assertEqual(find(12), {})
        self.assertEqual(find(), {})

        # Without an answer it isn't taken for unknown
        with self.assertRaises(NoConnectionError):
            find_area_places([_id(5)], Mock(side_effect=NoConnectionError), json.loads)

        self.assertEqual(find(5), {_id(5): "FR"})

    def test_area_regions(self):
        """Up to the country, that is only asked for when nothing under it says which one it is."""

        def under(area, country_number):
            area["relation-list"][0]["relations"][0]["area"] = {"id": _id(country_number), "type": "Country"}
            return area

        areas = [
            _area(1, 2), _area(2, 3, **{"iso-3166-2-codes": ["ES-B"]}),   # Cornellà
            under(_area(3, 9, **{"iso-3166-2-codes": ["ES-CT"]}), 9), _area(9, **{"iso-3166-1-codes": ["ES"]}),
            under(_area(4, 8), 8), _area(8, **{"iso-3166-1-codes": ["MC"]}),
            _area(5, 3, 6), under(_area(6, 9, **{"iso-3166-2-codes": ["ES-AR"]}), 9),   # in two regions at once
            under(_area(7, 9, **{"iso-3166-2-codes": ["ES-NC", "ES-NA", "x"]}), 9)
        ]
        urls = []

        def fetch(url):
            urls.append(url)
            return {"areas": [area for area in areas if area["id"] in url]}

        places = find_area_places([_id(number) for number in (1, 4, 5, 7)], fetch, lambda data: data)
        self.assertEqual(places, {
            _id(1): ("ES", ("ES-B", "ES-CT")), _id(4): ("MC", ()), _id(5): ("ES", ()),
            _id(7): ("ES", ("ES-NA", "ES-NC"))})
        self.assertEqual(len(urls), 2)
        self.assertFalse(any(_id(9) in url for url in urls))

    def test_region_area(self):

        area, city = {"id": _id(1), "type": "Subdivision"}, {"id": CITY_ID, "type": "City"}
        country = {"id": _id(2), "type": "Country"}

        for details, expected in (
            ({"area": area, "begin-area": city, "type": "Group"}, _id(1)),
            ({"area": country, "begin-area": city, "type": "Group"}, CITY_ID),
            ({"begin-area": city, "type": "Group"}, CITY_ID),
            ({"area": country, "begin-area": city, "type": "Person"}, None),   # only where they were born
            ({"area": area, "type": "Person"}, _id(1)),
            ({"area": country, "begin-area": country, "type": "Group"}, None),
            ({"area": {"id": "../x"}}, None), ({}, None)
        ):
            with self.subTest(details=details):
                self.assertEqual(get_region_area_id(details), expected)

    def test_read_place(self):

        for changes, expected in (
            ({}, ("ES", CITY_ID)),
            ({"type": "Person"}, ("ES", None)),  # only where they were born
            ({"begin-area": None}, ("ES", None)),
            ({"begin-area": {"id": CITY_ID, "iso-3166-1-codes": ["ES"]}}, ("ES", None)),
            # As it comes when many are asked for at once
            ({"begin-area": {"id": CITY_ID, "type": "Country"}}, ("ES", None)),
            ({"begin-area": {"id": "../x"}}, ("ES", None)),
            ({"country": None}, None), ({"country": "XW"}, None), ({"country": "Spain"}, None)
        ):
            with self.subTest(changes=changes):
                self.assertEqual(read_place({**BAND, **changes}), expected)

        self.assertIsNone(read_place({}))

    @staticmethod
    def get_names(country="ES", countries=None, search=None):

        city = {
            "labels": {"ca": {"value": "Madrid"}, "eu": {"value": "Madril"}, "fr": {"value": "x" * 90}},
            "claims": {"P17": countries or [_claim({"id": "Q29"})]}
        }
        answers = (
            ("haswbstatement", {"query": {"search": [{"title": "Q2807"}] if search is None else search}}),
            ("ids=Q2807", {"entities": {"Q2807": city}}),
            ("ids=Q29", {"entities": {"Q29": {"claims": {"P297": [_claim("ES")]}}}})
        )

        def fetch(url):
            return next((answer for part, answer in answers if part in url), None)

        return find_city_names(CITY_ID, country, fetch, lambda data: data or {})

    def test_city_names(self):

        self.assertEqual(self.get_names(), {"ca": "Madrid", "eu": "Madril"})
        self.assertEqual(self.get_names(countries=[
            _claim({"id": "Q1"}), _claim({"id": "Q2"}, "deprecated"), _claim({"id": "Q29"}, "preferred")
        ]), {"ca": "Madrid", "eu": "Madril"})

        # The band is said to be from another country, two countries, and nothing found
        self.assertEqual(self.get_names(country="DE"), {})
        self.assertEqual(self.get_names(countries=[_claim({"id": "Q1"}), _claim({"id": "Q29"})]), {})
        self.assertEqual(self.get_names(search=[]), {})

    def save(self, fetch, is_wanted=lambda: True, has_names=False):

        database = Mock()
        database.has_city_names.return_value = has_names

        with patch.object(sdartistplaces, "core") as core, patch.object(sdartistplaces, "events") as events:
            core.souldigger.db = database
            core.covers.add_job = events.invoke_main_thread = lambda function, *args: function(*args)
            core.covers.fetch = fetch
            sdartistplaces.save("Tremenda Jauría", BAND, lambda data: json.loads(data or "{}"), is_wanted)

        return database

    def test_save(self):

        fetch = Mock(return_value=b"{}")
        database = self.save(fetch)
        database.set_artist_place.assert_called_once_with("tremenda jauria", "ES", CITY_ID, None)
        database.set_city_names.assert_called_once_with(CITY_ID, "ES", {})
        self.assertFalse(any("auria" in str(call).lower() for call in fetch.call_args_list))

        # A city that is known, and once you've closed it: nothing is sent
        fetch.reset_mock()
        self.save(fetch, has_names=True)
        self.save(fetch, is_wanted=lambda: False).set_artist_place.assert_called_once()
        fetch.assert_not_called()

        # Busy: it isn't taken for a city without a name
        self.save(Mock(side_effect=NoConnectionError)).set_city_names.assert_not_called()

    def test_one_city_of_many_artists(self):
        """They come all at once, and the city is asked for only once."""

        jobs = []

        with patch.object(sdartistplaces, "core") as core, patch.object(sdartistplaces, "events") as events:
            core.souldigger.db.has_city_names.return_value = False
            core.covers.add_job = lambda *job: jobs.append(job)
            core.covers.fetch = Mock(side_effect=NoConnectionError)
            events.invoke_main_thread = lambda function, *args: function(*args)

            for artist in ("Boikot", "Ska-P", "Def Con Dos"):
                sdartistplaces.save(artist, BAND, json.loads, lambda: True)

            self.assertEqual(len(jobs), 1)

            # There was no connection: with the next artist it's tried again
            function, *args = jobs.pop()
            function(*args)
            sdartistplaces.save("Porretas", BAND, json.loads, lambda: True)
            self.assertEqual(len(jobs), 1)

            # Nobody wanted it any more
            function, *args = jobs.pop()
            function(*args[:-1], lambda: False)
            sdartistplaces.save("Reincidentes", BAND, json.loads, lambda: True)
            self.assertEqual(len(jobs), 1)
            function, *args = jobs.pop()
            function(*args)

    def test_places_in_the_language(self):

        with patch.object(sdartistplaces, "core") as core, patch.object(sdartistplaces, "get_chosen", list):
            core.souldigger.db.get_artist_places.return_value = {
                "a": ("GB", {"ca": "Londres", "en": "London"}, None), "b": ("ES", {}, None)}
            core.souldigger.db.get_artist_territories.return_value = {}

            for language, city in (("ca", "Londres"), ("en", "London"), ("pl", "")):
                with patch.object(sdartistplaces, "get_language", return_value=language):
                    self.assertEqual(sdartistplaces.get_places(), {
                        "a": ArtistPlace("GB", city), "b": ArtistPlace("ES")})

    def test_territories(self):
        """Yours for an artist goes before what you chose for all of them, and that before the country."""

        config = Mock(sections={"souldigger": {"artist_territories": ["PPCC"]}})

        with patch.object(sdartistplaces, "core") as core, patch("pynicotine.sdterritories.config", config):
            core.souldigger.db.get_artist_places.return_value = {
                "a": ("ES", {}, ("ES-B", "ES-CT")), "b": ("ES", {}, None), "c": ("ES", {}, ("ES-GA",)),
                "d": ("ES", {}, ("ES-CT",)), "e": ("ES", {}, ())}
            core.souldigger.db.get_artist_territories.return_value = {"b": "EH", "d": "ES-CT", "e": "XX-1"}
            self.assertEqual({artist: place.territory for artist, place in sdartistplaces.get_places().items()},
                             {"a": "PPCC", "b": "EH", "c": None, "d": "ES-CT", "e": None})
