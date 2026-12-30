# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.sdplacenames import get_short_name
from pynicotine.sdplacenames import start_with_capital
from pynicotine.sdterritories import get_territories

BARCELONA = {
    "ca": "província de Barcelona", "es": "provincia de Barcelona", "fr": "province de Barcelone",
    "de": "Provinz Barcelona", "it": "provincia di Barcellona", "eu": "Bartzelonako probintzia",
    "en": "Barcelona Province"}


class PlaceNamesTest(TestCase):

    def test_every_language(self):

        for language, expected in (
            ("ca", "Barcelona"), ("es", "Barcelona"), ("fr", "Barcelone"), ("de", "Barcelona"), ("it", "Barcellona"),
            ("eu", "Bartzelona"), ("en", "Barcelona")
        ):
            with self.subTest(language=language):
                self.assertEqual(get_short_name(BARCELONA, language, "ES"), expected)

        self.assertEqual(get_short_name({"en": "Paris"}, "ca", "FR"), "")

    def test_kinds(self):

        for language, name, expected in (
            ("ca", "comtat d'Antrim", "Antrim"), ("ca", "província de la Corunya", "la Corunya"),
            ("ca", "governació del Caire", "el Caire"), ("ca", "província de L'Aquila", "L'Aquila"),
            ("es", "Condado de Cork", "Cork"), ("fr", "département de la Loire", "Loire"),
            ("fr", "Province de La Rioja", "La Rioja"), ("it", "contea di Dublino", "Dublino"),
            ("en", "County Cork", "Cork"), ("en", "Province of Valencia", "Valencia"),
            ("en", "London Borough of Camden", "Camden"), ("eu", "Dublingo konderria", "Dublin"),
            ("eu", "Morona Santiago probintzia", "Morona Santiago"), ("de", "Gopalganj (Distrikt)", "Gopalganj")
        ):
            with self.subTest(name=name):
                self.assertEqual(get_short_name({language: name}, language, "XX"), expected)

    def test_basque_names_with_an_e(self):

        self.assertEqual(get_short_name({"eu": "Corkeko konderria", "en": "County Cork"}, "eu", "IE"), "Cork")
        self.assertEqual(get_short_name({"eu": "Edirneko probintzia", "en": "Edirne Province"}, "eu", "TR"), "Edirne")

    def test_they_stay(self):
        """A city, or one that wouldn't be a name without it."""

        for language, name in (
            ("ca", "Barcelona"), ("ca", "l'Hospitalet de Llobregat"), ("ca", "Ciutat de Mèxic"),
            ("ca", "província del Nord"), ("ca", "districte de Colúmbia"), ("ca", "província Central"),
            ("en", "Mexico City"), ("en", "Northern Province"), ("en", "State of Mexico"), ("en", "Northern Ireland"),
            ("fr", "région des Lacs"), ("eu", "Iparraldeko eskualdea"), ("de", "Region Hannover (Nord)")
        ):
            with self.subTest(name=name):
                self.assertIn(get_short_name({language: name}, language, "XX"), {name, "Hannover"})

    def test_county_of_the_united_states(self):
        """"Orange" would be another place."""

        names = {"ca": "comtat d'Orange", "en": "Orange County"}
        self.assertEqual(get_short_name(names, "ca", "US"), "Orange County")

    def test_capital(self):

        for name, expected in (("el Vendrell", "El Vendrell"), ("eThekwini", "eThekwini"), ("Å", "Å"), ("", "")):
            self.assertEqual(start_with_capital(name), expected)

    def test_territories(self):
        """The list of regions says them the same way, unless two of a state would be called the same."""

        names = get_territories("ca")
        self.assertEqual(names["ES-MC"], "Múrcia")
        self.assertEqual(names["TR-19"], "Çorum")
        self.assertEqual((names["AR-B"], names["AR-C"]), ("Província de Buenos Aires", "Buenos Aires"))
