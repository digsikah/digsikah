# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The regions shown instead of the state: none until you choose it."""

from unittest import TestCase

from pynicotine.config import config
from pynicotine.sdterritories import SETS
from pynicotine.sdterritories import add_choice
from pynicotine.sdterritories import find_chosen
from pynicotine.sdterritories import get_main_region
from pynicotine.sdterritories import get_region_options
from pynicotine.sdterritories import get_territories
from pynicotine.sdterritories import is_in_state
from pynicotine.sdterritories import remove_choices

BARCELONA, VALENCIA = ("ES-B", "ES-CT"), ("ES-V", "ES-VC")


class TerritoriesTest(TestCase):

    def test_names(self):

        names = get_territories("ca")
        self.assertEqual(
            [names[code] for code in ("ES-CT", "ES-VC", "ES-PV", "ES-GA", "GB-SCT", "CA-QC", "FR-20R", "PPCC", "EH")],
            ["Catalunya", "País Valencià", "Euskadi", "Galícia", "Escòcia", "Quebec", "Còrsega", "Països Catalans",
             "Euskal Herria"])
        self.assertGreater(len(names), 3000)
        self.assertEqual(get_territories("pl"), get_territories("en"))

        for language in ("ca", "es", "fr", "de", "it", "eu", "en"):
            for code, name in get_territories(language).items():
                self.assertTrue(name and name == name.strip() and "²" not in name, (language, code, name))

    def test_none_at_first(self):

        self.assertEqual(config.defaults["souldigger"]["artist_territories"] if config.defaults else [], [])
        self.assertIsNone(find_chosen(BARCELONA, []))

    def test_chosen(self):

        self.assertEqual(find_chosen(BARCELONA, ["ES-CT"]), "ES-CT")
        self.assertIsNone(find_chosen(VALENCIA, ["ES-CT"]))
        self.assertEqual(find_chosen(VALENCIA, ["PPCC"]), "PPCC")
        self.assertIsNone(find_chosen((), ["PPCC"]))

        # A set takes the place of its regions. One of them, chosen later, is only for its artists
        chosen = add_choice(["ES-CT", "EH"], "PPCC")
        self.assertEqual(chosen, ["EH", "PPCC"])
        chosen = add_choice(chosen, "ES-CT")
        self.assertEqual((find_chosen(BARCELONA, chosen), find_chosen(VALENCIA, chosen)), ("ES-CT", "PPCC"))
        self.assertEqual(remove_choices(chosen, BARCELONA), ["EH"])

    def test_options(self):

        self.assertEqual(get_main_region(BARCELONA), "ES-CT")
        self.assertEqual(get_region_options(BARCELONA), ["ES-CT", "PPCC"])
        self.assertEqual(get_region_options(("ES-NA", "ES-NC")), ["ES-NC", "EH"])
        self.assertEqual(get_region_options(("GB-SCT",)), ["GB-SCT"])
        self.assertEqual(get_region_options(()), [])
        self.assertTrue(is_in_state("PPCC", "FR") and is_in_state("ES-CT", "ES") and not is_in_state("ES-CT", "FR"))
        self.assertTrue(all(code in get_territories() for code in SETS))
