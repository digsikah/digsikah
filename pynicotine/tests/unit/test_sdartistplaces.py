# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where an artist is from: only what's sure, asked once, and never a word of who it's for."""

import json

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine import sdartistplaces
from pynicotine.sdartistplaces import ArtistPlace
from pynicotine.sdartistplaces import find_city_names
from pynicotine.sdartistplaces import read_place
from pynicotine.sdcovers import NoConnectionError

CITY_ID = "9ddf829c-48ee-4457-a80d-f7370f24f2ec"
BAND = {"name": "Tremenda Jauría", "type": "Group", "country": "ES", "begin-area": {"id": CITY_ID, "name": "Madrid"}}


def _claim(value, rank="normal"):
    return {"rank": rank, "mainsnak": {"datavalue": {"value": value}}}


class ArtistPlacesTest(TestCase):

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
