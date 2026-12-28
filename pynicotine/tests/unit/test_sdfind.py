# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from types import SimpleNamespace
from unittest import TestCase

from pynicotine import sdfind


def _entry(title, text="", keywords=""):
    return SimpleNamespace(title=title, text=text, keywords=keywords)


class FindTest(TestCase):
    """The search of Settings, Help and the command palette."""

    ENTRIES = (
        _entry("Color d'èmfasi", "Perquè el text sempre es pugui llegir"),
        _entry("Tema", "Clar, fosc o com Windows", "nit, negre"),
        _entry("Ajuda i dreceres de teclat", "Totes les dreceres", "guia, manual"),
        _entry("Col·lecció", "La música que tens")
    )

    def _find(self, query, always_text=False):
        index = sdfind.FindIndex(self.ENTRIES, always_text)
        return [entry.title for _rank, entry in index.find(query)]

    def test_only_the_start_of_words(self):
        self.assertEqual(self._find("gui"), ["Ajuda i dreceres de teclat"])
        self.assertEqual(self._find("ugui"), [])

    def test_case_accents_and_punctuation(self):
        self.assertEqual(self._find("EMFASI"), ["Color d'èmfasi"])
        self.assertEqual(self._find("col·lec"), ["Col·lecció"])
        self.assertEqual(self._find("leccio"), [])
        self.assertEqual(self._find("?!"), [])

    def test_apostrophes_and_dashes(self):

        for text in ("don’t – won´t", "Don't - WON'T"):
            self.assertEqual(sdfind.fold(text)[0], "don't - won't")
            self.assertEqual(sdfind.strip_accents(text).lower(), "don't - won't")

    def test_quick_text_is_the_same(self):

        for text in ("Björk — Début", "L·l à é ñ ß İstanbul", "ＡＢＣ ﬁ 가각 ガ", "Plain ASCII — Album",
                     "Ελλάς \u0301x", "Don’t – ´x´", ""):
            self.assertEqual(sdfind.fold_text(text), sdfind.fold(text)[0])

    def test_text_only_when_nothing_else_matches(self):
        self.assertEqual(self._find("te"), ["Tema", "Ajuda i dreceres de teclat"])
        self.assertEqual(self._find("te", always_text=True),
                         ["Tema", "Ajuda i dreceres de teclat", "Color d'èmfasi", "Col·lecció"])
        self.assertEqual(self._find("fosc"), ["Tema"])

    def test_every_word_has_to_match(self):
        self.assertEqual(self._find("tema nit"), ["Tema"])
        self.assertEqual(self._find("tema guia"), [])

    def test_plurals_that_change_the_end(self):

        for typed, text in (("carpeta", "Carpetes compartides"), ("cerca", "Historial de cerques"),
                            ("cartella", "Cartelle condivise"), ("força", "Les forces")):
            self.assertTrue(sdfind.has_words(sdfind.get_words(typed), sdfind.get_words(text)))

        for typed, text in (("carpeta", "Carpintero"), ("data", "Date"), ("tema", "Temps")):
            self.assertEqual(sdfind.has_words(sdfind.get_words(typed), sdfind.get_words(text)), text == "Date")

        text = "Carpetes compartides"
        self.assertEqual([text[start:end] for start, end in sdfind.get_marks(text, ["carpeta"])], ["Carpetes"])

    def test_marks_and_snippet(self):

        text = "Color d'Èmfasi"
        self.assertEqual([text[start:end] for start, end in sdfind.get_marks(text, ["emf"])], ["Èmf"])

        long_text = "paraula " * 60 + "CGNAT " + "paraula " * 60
        snippet = sdfind.get_snippet(long_text, ["cgnat"])
        self.assertIn("CGNAT", snippet)
        self.assertLessEqual(len(snippet), sdfind.SNIPPET_LENGTH + 3)
        self.assertTrue(snippet.startswith("… ") and snippet.endswith("…"))
        self.assertEqual(sdfind.get_snippet("curt", ["cgnat"]), "curt")
