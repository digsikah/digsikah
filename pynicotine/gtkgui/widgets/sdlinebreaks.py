# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where the lines of a text that wraps don't break."""

import re

NO_BREAK_SPACE = "\u00a0"
ZERO_WIDTH_SPACE = "\u200b"  # a line can break here
WORD_JOINER = "\u2060"  # after a hyphen, the line doesn't break either

# The word that opens a sentence, with the space after it, and the next one too when both are short ("If you")
SENTENCE_START = re.compile(
    r"(?:(?<=[.!?:…] )|(?<=[.!?…][»”)] ))(?:[^\W\d_]{1,3} (?=[^\W\d_]{1,3} ))?[^\s<>]{1,16} (?=\S)")
# "Vol. 4", "Pt. 2": the dot of a short word doesn't end a sentence before a number, and the two go together
SHORT_WORD_NUMBER = re.compile(r"(\b[^\W\d_]{1,4}\.) (?=\d)")
LAST_WORD = re.compile(r" (?=[^\s<>]{1,16}$)")
# "baixar-te", "Klick-ID": the short piece after a hyphen isn't left at the start of a line. Not inside
# the address of a link (<a href="…">), which would stop working
SHORT_PIECE = re.compile(r"(?<=[^\W\d_])-(?=[^\W\d_]{1,3}\b)(?![^<>]*>)")
LAST_HYPHEN = re.compile("-(?=[^\\s<>\u2060-]{1,16}$)")

# In a shorter text, such as a title in a narrow tile, tied words could be wider than the label
MIN_LENGTH = 40

# The name of a folder up to this long goes whole to the next line
MAX_WHOLE_NAME = 50
# What a title ends with between brackets
MAX_WHOLE_ENDING = 24


def tie_words(text, last_letters=0):
    """No line ends with the word that has just opened a sentence, nor does the last one hold a word alone. If it has to
    be longer, its last words stay together until they have that many letters."""

    if len(text) < MIN_LENGTH:
        return text

    text = SHORT_WORD_NUMBER.sub(r"\1" + NO_BREAK_SPACE, text)
    text = SENTENCE_START.sub(
        lambda match: match.group().replace(" ", NO_BREAK_SPACE).replace("-", "-" + WORD_JOINER), text)
    text = SHORT_PIECE.sub("-" + WORD_JOINER, text)
    text = LAST_HYPHEN.sub("-" + WORD_JOINER, text)
    text = LAST_WORD.sub(NO_BREAK_SPACE, text)

    while last_letters:
        space = text.rfind(" ")
        ending = text[space + 1:]

        if space < 0 or len(ending) >= last_letters or "<" in ending or ">" in ending:
            break

        longer_ending = text[text.rfind(" ", 0, space) + 1:]

        if len(longer_ending) > 2 * last_letters:
            # It would leave a hole in the line above
            break

        text = text[:space] + NO_BREAK_SPACE + ending

    return text


def tie_title(text):
    """The name of a song in two lines: what it ends with between brackets, such as “(Radio Version)”, goes whole to the
    second one, and that one never holds a word alone."""

    start = text.rfind(" (") + 1

    if start and text.endswith(")") and " " in text[start:] and len(text) - start <= MAX_WHOLE_ENDING:
        return text[:start] + text[start:].replace(" ", NO_BREAK_SPACE)

    return NO_BREAK_SPACE.join(text.rsplit(" ", 1))


def add_no_hyphens(label):
    """A word cut at the end of a line, such as a link or the name of a file, is cut as it is: the hyphen that Pango
    adds there reads as part of it. Returns the label."""

    from gi.repository import Pango  # pylint: disable=import-outside-toplevel

    attributes = Pango.AttrList()
    attributes.insert(Pango.attr_insert_hyphens_new(False))
    label.set_attributes(attributes)
    return label


def tie_path(path):
    """The lines of a path break after a separator, so the name of a folder stays whole. A name too long for that breaks
    between words, as a text does."""

    parts = re.split(r"(?<=[\\/])(?=[^\\/])", path)
    return ZERO_WIDTH_SPACE.join(
        part.replace(" ", NO_BREAK_SPACE) if len(part) < MAX_WHOLE_NAME else LAST_WORD.sub(NO_BREAK_SPACE, part)
        for part in parts)


def tie_label_words(label, last_letters=0):
    """The same for a label, now and each time its text changes. Returns the label.

    The text of a strip across the whole window (an InfoBar) needs only this: it takes the width there is, in one line
    if it fits. In lines of 60 letters (readable_text) it's a tall narrow column in an almost empty strip."""

    def on_label_changed(*_args):

        text = label.get_label()
        tied_text = tie_words(text, last_letters)

        if tied_text != text:
            label.set_label(tied_text)

    label.connect("notify::label", on_label_changed)
    on_label_changed()
    return label
