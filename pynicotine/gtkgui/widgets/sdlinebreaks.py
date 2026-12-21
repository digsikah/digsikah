# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where the lines of a text that wraps don't break."""

import re

NO_BREAK_SPACE = "\u00a0"
WORD_JOINER = "\u2060"  # after a hyphen, the line doesn't break either

# The word that opens a sentence, with the space after it, and the next one too when both are short ("If you")
SENTENCE_START = re.compile(
    r"(?:(?<=[.!?:…] )|(?<=[.!?…][»”)] ))(?:[^\W\d_]{1,3} (?=[^\W\d_]{1,3} ))?[^\s<>]{1,16} (?=\S)")
LAST_WORD = re.compile(r" (?=[^\s<>]{1,16}$)")
# "baixar-te", "Klick-ID": the short piece after a hyphen isn't left at the start of a line. Not inside
# the address of a link (<a href="…">), which would stop working
SHORT_PIECE = re.compile(r"(?<=[^\W\d_])-(?=[^\W\d_]{1,3}\b)(?![^<>]*>)")
LAST_HYPHEN = re.compile("-(?=[^\\s<>\u2060-]{1,16}$)")

# In a shorter text, such as a title in a narrow tile, tied words could be wider than the label
MIN_LENGTH = 40


def tie_words(text):
    """No line ends with the word that has just opened a sentence, nor does the last one hold a word alone."""

    if len(text) < MIN_LENGTH:
        return text

    text = SENTENCE_START.sub(
        lambda match: match.group().replace(" ", NO_BREAK_SPACE).replace("-", "-" + WORD_JOINER), text)
    text = SHORT_PIECE.sub("-" + WORD_JOINER, text)
    text = LAST_HYPHEN.sub("-" + WORD_JOINER, text)
    return LAST_WORD.sub(NO_BREAK_SPACE, text)


def tie_label_words(label):
    """The same for a label, now and each time its text changes. Returns the label."""

    def on_label_changed(*_args):

        text = label.get_label()
        tied_text = tie_words(text)

        if tied_text != text:
            label.set_label(tied_text)

    label.connect("notify::label", on_label_changed)
    on_label_changed()
    return label
