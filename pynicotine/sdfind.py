# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Finding things of the program itself by what you type: options of Settings, paragraphs of Help, commands.

A word typed matches the START of a word, without case or accents: "gui" finds "Guide" but not "language". The titles
and the keywords count; the longer text only when there's nothing else, or after them (always_text)."""

import re
import unicodedata

# The Catalan "·" is part of the word: "col·lecció" is one word
_WORD = re.compile(r"[^\W_]+(?:·[^\W_]+)*")
SNIPPET_LENGTH = 160

# Tags and what phones write have the typographic apostrophe and dashes, and a keyboard the plain ones
_SAME_SIGNS = str.maketrans({**dict.fromkeys("’‘ʼ´", "'"), **dict.fromkeys("‐‑‒–—", "-")})

# "cerca", "cerques"; "força", "forces"; "botiga", "botigues"; "platja", "platges"; and "barca", "barche" in Italian
_PLURAL_ENDS = {"c": ("ques", "ces", "che"), "g": ("gues", "ghe"), "j": ("ges",)}

TITLE, KEYWORD, TEXT = range(3)


def fold(text):
    """The text without case or accents and with plain apostrophes and dashes, and the position in the original of each
    of its characters."""

    if text.isascii():
        # As most names: there is nothing to take apart
        return text.lower(), range(len(text))

    folded = []
    positions = []

    for index, char in enumerate(text.translate(_SAME_SIGNS)):
        for part in unicodedata.normalize("NFKD", char.casefold()):
            if not unicodedata.combining(part):
                folded.append(part)
                positions.append(index)

    return "".join(folded), positions


class _FoldedChars(dict):
    """For str.translate(): what each character becomes, found out the first time."""

    def __missing__(self, code):
        self[code] = folded = fold(chr(code))[0]
        return folded


_FOLDED_CHARS = _FoldedChars()


def fold_text(text):
    """The text of fold(), when the positions aren't needed: much quicker, for hundreds of thousands of names."""
    return text.lower() if text.isascii() else text.translate(_FOLDED_CHARS)


def strip_accents(text):
    """The text without accents and with plain apostrophes and dashes, with its case. Quick with what has none, as most
    file names."""

    if text.isascii():
        return text

    return "".join(char for char in unicodedata.normalize("NFD", text.translate(_SAME_SIGNS))
                   if not unicodedata.combining(char))


def strip_latin_accents(text):
    """The text as someone would write it without accents: "Björk" is "Bjork". Only the letters of the Latin alphabet:
    in others, such as "й" or "が", what NFD takes off makes another letter. The rest of the text stays as it is."""

    if text.isascii():
        return text

    return "".join(
        base if (base := unicodedata.normalize("NFD", char)[0]).isascii() and base.isalpha() else char
        for char in unicodedata.normalize("NFC", text)
    )


def get_words(text):
    return _WORD.findall(fold(text)[0])


def _get_match_length(part, word):
    """How much of the word is what was typed, 0 if nothing. In Catalan and Italian the plural of a word in "a" changes
    its end, so it doesn't start with the singular: "carpeta" finds "carpetes", and "cartella", "cartelle"."""

    if word.startswith(part):
        return len(part)

    if len(part) < 4 or part[-1] != "a" or not word.startswith(part[:-2]):
        return 0

    stem = part[:-1]
    plurals = {f"{stem}es", f"{stem}e"}

    if stem[-1] in _PLURAL_ENDS:
        plurals.update(stem[:-1] + end for end in _PLURAL_ENDS[stem[-1]])

    return len(word) if word in plurals else 0


def has_words(typed, words):
    """Every word typed starts one of the words."""
    return all(any(_get_match_length(part, word) for word in words) for part in typed)


def get_marks(text, typed):
    """[(start, end)] of what was typed, in the original text."""

    folded, positions = fold(text)
    marks = []

    for match in _WORD.finditer(folded):
        lengths = [_get_match_length(part, match.group()) for part in typed]

        if any(lengths):
            start = match.start()
            marks.append((positions[start], positions[start + max(lengths) - 1] + 1))

    return marks


def get_snippet(text, typed):
    """The part of a long text around the first match, cut between words."""

    if len(text) <= SNIPPET_LENGTH:
        return text

    marks = get_marks(text, typed)
    start = max(0, marks[0][0] - SNIPPET_LENGTH // 3) if marks else 0

    if start:
        start = text.find(" ", start) + 1

    end = start + SNIPPET_LENGTH

    if end < len(text):
        end = max(text.rfind(" ", start, end), marks[0][1] if marks else 0)

    return ("… " if start else "") + text[start:end].rstrip(" ,;:.") + ("…" if end < len(text) else "")


class FindIndex:
    """The words of every entry, split once. An entry is any object with title, keywords and text."""

    def __init__(self, entries, always_text=False):

        self.always_text = always_text
        self.entries = [(entry, get_words(entry.title), get_words(entry.keywords), get_words(entry.text))
                        for entry in entries]

    def find(self, query):
        """[(rank, entry)], the titles first, in the order of the entries."""

        typed = get_words(query)

        if not typed:
            return []

        found = []

        for entry, title, keywords, _text in self.entries:
            if has_words(typed, title):
                found.append((TITLE, entry))

            elif has_words(typed, title + keywords):
                found.append((KEYWORD, entry))

        if self.always_text or not found:
            shown = {id(entry) for _rank, entry in found}
            found += [(TEXT, entry) for entry, title, keywords, text in self.entries
                      if id(entry) not in shown and has_words(typed, title + keywords + text)]

        return sorted(found, key=lambda item: item[0])
