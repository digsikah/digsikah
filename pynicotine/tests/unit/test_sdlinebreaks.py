# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.gtkgui.widgets.sdlinebreaks import tie_path
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_title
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

    def test_number_after_a_short_word(self):

        text = tie_words("Welcome To The Jungle, Vol. 4: The Ultimate Jungle Cakes Drum & Bass Compilation")
        self.assertTrue(text.startswith("Welcome To The Jungle, Vol.\u00a04: "))

    def test_only_spaces_change(self):

        text = "One sentence that is quite long. It has another one! And <b>bold</b> words. A last one…"
        self.assertEqual(tie_words(text).replace("\u00a0", " "), text)
        self.assertEqual(tie_words(tie_words(text)), tie_words(text))

    def test_short_texts_stay(self):
        self.assertEqual(tie_words("Fet. La còpia hi és"), "Fet. La còpia hi és")

    def test_last_words_stay_together(self):

        text = "Als resultats, posa una marca al que ja comparteixes, i una altra si el de l'altre és millor"
        tied_text = tie_words(text, 18)
        self.assertTrue(tied_text.endswith(" de\u00a0l'altre\u00a0és\u00a0millor"))
        self.assertEqual(tie_words(tied_text, 18), tied_text)

    def test_last_words_leave_links_and_long_words_alone(self):

        text = "The settings of the network are explained in <a href='x'>the help</a> too"
        self.assertEqual(tie_words(text, 40), tie_words(text))
        text = "Die Einstellungen stehen unter Benachrichtigungseinstellungen jetzt"
        self.assertEqual(tie_words(text, 18), tie_words(text))

    def test_folder_names_of_a_path_stay_whole(self):

        self.assertEqual(
            tie_path("C:\\Music\\[1998] The Party Album!"),
            "C:\\\u200bMusic\\\u200b[1998]\u00a0The\u00a0Party\u00a0Album!")
        # Longer than a line: between words, with the last two together
        name = "The Complete Recordings of a Very Long Orchestra Name Volume 12"
        self.assertEqual(tie_path(f"Music/{name}"), f"Music/\u200b{name[:-3]}\u00a012")

    def test_title(self):
        """What it ends with between brackets goes whole to the second line, that never holds a word alone."""

        self.assertEqual(tie_title("The Mojo Radio Gang (Radio Version)"), "The Mojo Radio Gang (Radio\u00a0Version)")
        self.assertEqual(tie_title("Interior (feat. Pili Pampín) (Remix)"), "Interior (feat. Pili Pampín)\u00a0(Remix)")
        self.assertEqual(tie_title("Song (with someone whose name is long)"),
                         "Song (with someone whose name is\u00a0long)")
        self.assertEqual(tie_title("(Two words)"), "(Two\u00a0words)")
        self.assertEqual(tie_title("One"), "One")
