# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.gtkgui.widgets.sdlinebreaks import tie_words


class LineBreaksTest(TestCase):

    def test_short_word_that_opens_a_sentence(self):

        self.assertEqual(
            tie_words("Desa els teus grups i les notes sobre usuaris. La música no hi entra perquè és massa gran"),
            "Desa els teus grups i les notes sobre usuaris. La\u00a0música no hi entra perquè és "
            "massa\u00a0gran")
        self.assertEqual(
            tie_words("Quan s'acabi, el programa t'avisarà. Si no vols esperar, tanca aquesta finestra ara"),
            "Quan s'acabi, el programa t'avisarà. Si\u00a0no\u00a0vols esperar, tanca aquesta "
            "finestra\u00a0ara")

    def test_only_spaces_change(self):

        text = "One sentence that is quite long. It has another one! And <b>bold</b> words. A last one…"
        self.assertEqual(tie_words(text).replace("\u00a0", " "), text)
        self.assertEqual(tie_words(tie_words(text)), tie_words(text))

    def test_short_texts_stay(self):
        self.assertEqual(tie_words("Fet. La còpia hi és"), "Fet. La còpia hi és")
