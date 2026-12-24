# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The records of someone in Discover: their names, and which folders are copies of the same one."""

from unittest import TestCase

from pynicotine.sdsources import group_copies
from pynicotine.sdsources import split_record_name
from pynicotine.sdtastes import guess_library_artists


class RecordNamesTest(TestCase):

    def test_name_and_year(self):

        for name, artist, expected in (
            ("2013 - Asymmetry", None, ("Asymmetry", "2013")),
            ("[2005] - Themata", None, ("Themata", "2005")),
            ("Karnivool - Asymmetry (2013)", "Karnivool", ("Asymmetry", "2013")),
            ("Pink Floyd - 1979 - The Wall", "Pink Floyd", ("The Wall", "1979")),
            ("ASCEND (db17ce16-aacf-4157-a551-b9e53b270cbc, 2019)", None, ("ASCEND", "2019")),
            ("Both Sides (777aecbd-a9d4-3751-babf-fafd590e16f8)", None, ("Both Sides", "")),
            ("Beloved Antichrist [2018] [Album]", None, ("Beloved Antichrist", "2018")),
            ("Death Certificate (Complete Edition)", None, ("Death Certificate (Complete Edition)", "")),
            ("1984", None, ("1984", "")),
            ("1989 (2014)", None, ("1989", "2014"))
        ):
            with self.subTest(name=name):
                self.assertEqual(split_record_name(name, artist), expected)

    def test_copies_of_a_record(self):

        found = group_copies([
            ("Asymmetry (2013)", "", None), ("Karnivool - Asymmetry (2013)", "", "Karnivool"),
            ("Asymmetry (2013) (AU) (CD) (FLAC) (KARN06DLX)", "", None), ("2013 - Asymmetry", "", None)])

        self.assertEqual(len({key for _artist, _title, _year, key in found}), 1)
        self.assertEqual({artist for artist, _title, _year, _key in found}, {"Karnivool"})

    def test_not_copies(self):

        found = group_copies([
            ("Greatest Hits", "", None), ("Greatest Hits", "", None),             # nobody knows whose
            ("Greatest Hits (1981)", "", "Queen"), ("Greatest Hits (1977)", "", "ABBA"),
            ("The Wall (1979)", "CD1", None), ("The Wall (1979)", "CD2", None),   # two discs of one record
            ("Dummy (1994)", "", None), ("Dummy (Live) (1994)", "", None)])
        keys = [key for _artist, _title, _year, key in found]

        self.assertEqual(keys[:2], [None, None])
        self.assertEqual(len(set(keys[2:])), 6)


class RecordIsNotAnArtistTest(TestCase):

    def test_record_with_folders_inside(self):

        found = guess_library_artists([
            "@@a\\Music\\Asymmetry (2013)\\CD 01",
            "@@a\\Music\\Themata (2005)\\Bonus",
            "@@a\\Music\\Death Certificate (Complete Edition)\\Extras",
            "@@a\\Music\\ASCEND (db17ce16-aacf-4157-a551-b9e53b270cbc, 2019)\\Songs",
            "@@a\\Music\\CD 01\\Loose"])
        self.assertEqual(set(found.values()), {None})

    def test_the_artist_is_above_the_record(self):

        found = guess_library_artists([
            "@@a\\Music\\Karnivool\\Asymmetry (2013)\\CD 01", "@@a\\Music\\Karnivool\\Themata (2005)\\Bonus",
            "@@a\\Music\\CD 01\\Karnivool - Themata"])
        self.assertEqual(set(found.values()), {"Karnivool"})
