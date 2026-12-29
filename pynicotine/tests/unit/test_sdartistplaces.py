# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where an artist is from: only what's sure, asked once, and never a word of who it's for."""

import json

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine import sdartistplaces
from pynicotine.sdartistplaces import ArtistPlace
from pynicotine.sdartistplaces import find_area_countries
from pynicotine.sdartistplaces import find_city_names
from pynicotine.sdartistplaces import get_area_id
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
        sdartistplaces._area_countries.clear()  # pylint: disable=protected-access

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
            return find_area_countries([_id(number) for number in numbers], fetch, lambda data: data)

        self.assertEqual(find(1, 4, 7, 10, 14, 15), {_id(1): "US", _id(4): "FR"})
        self.assertEqual(len(urls), 3)
        self.assertEqual(find(1, 7), {_id(1): "US"})
        self.assertEqual(len(urls), 3)
        self.assertEqual(find(12), {})
        self.assertEqual(find(), {})

        # Without an answer it isn't taken for unknown
        with self.assertRaises(NoConnectionError):
            find_area_countries([_id(5)], Mock(side_effect=NoConnectionError), json.loads)

        self.assertEqual(find(5), {_id(5): "FR"})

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
        database.set_artist_place.assert_called_once_with("tremenda jauria", "ES", CITY_ID)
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

        with patch.object(sdartistplaces, "core") as core:
            core.souldigger.db.get_artist_places.return_value = {
                "a": ("GB", {"ca": "Londres", "en": "London"}), "b": ("ES", {})}

            for language, city in (("ca", "Londres"), ("en", "London"), ("pl", "")):
                with patch.object(sdartistplaces, "get_language", return_value=language):
                    self.assertEqual(sdartistplaces.get_places(), {
                        "a": ArtistPlace("GB", city), "b": ArtistPlace("ES")})
