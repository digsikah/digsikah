# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
from unittest import TestCase
from unittest.mock import patch

from pynicotine.i18n import elide_before_name


class ElideBeforeNameTest(TestCase):
    """Catalan elides the preposition before a vowel: d'anna, not de anna. Only in Catalan."""

    def test_catalan(self):

        with patch.dict(os.environ, {"LANGUAGE": "ca"}):
            self.assertEqual(elide_before_name("de anna", "anna"), "d'anna")
            self.assertEqual(elide_before_name("Res de nou de Èric", "Èric"), "Res de nou d'Èric")
            self.assertEqual(elide_before_name("Mira les carpetes de hugo", "hugo"), "Mira les carpetes d'hugo")
            self.assertEqual(elide_before_name("de Ivan", "Ivan"), "d'Ivan")
            self.assertEqual(elide_before_name("de pol", "pol"), "de pol")
            self.assertEqual(elide_before_name("de Iago", "Iago"), "de Iago")
            self.assertEqual(elide_before_name("de hiena", "hiena"), "de hiena")
            self.assertEqual(elide_before_name("de 3anna", "3anna"), "de 3anna")
            self.assertEqual(elide_before_name("de _anna", "_anna"), "de _anna")
            self.assertEqual(elide_before_name("per a anna", "anna"), "per a anna")
            self.assertEqual(elide_before_name("de a.b", "a.b"), "d'a.b")

    def test_text_with_other_names(self):
        """The name of a folder is written as it is."""

        with patch.dict(os.environ, {"LANGUAGE": "ca"}):
            text = elide_before_name("Cançons de %(folder)s, de %(user)s", "anna", "%(user)s")

        self.assertEqual(text % {"folder": "Discos de anna", "user": "anna"}, "Cançons de Discos de anna, d'anna")

    def test_other_languages(self):

        with patch.dict(os.environ, {"LANGUAGE": "es_ES"}):
            self.assertEqual(elide_before_name("de anna", "anna"), "de anna")
