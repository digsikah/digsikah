# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Which past searches are recent: the last ones you made and don't have open, however long ago, without the attempts
at the same search. No GTK here."""

from pynicotine.sdfind import fold

MAX_RECENT = 8
MIN_SHARED_WORDS = 3  # "eminem" and "eminem stan" are two searches, not two attempts


def get_words(term):
    """The words of a search, without case, accents or symbols, which don't go out to the network either."""

    folded, _positions = fold(str(term))
    return "".join(char if char.isalnum() else " " for char in folded).split()


def is_same_search(term, other_term):
    return (get_words(term) or [term]) == (get_words(other_term) or [other_term])


def is_other_attempt(term, other_term):
    """The same words with one more or one less, as when a search finds nothing and you try again."""

    words, other_words = sorted((get_words(term), get_words(other_term)), key=len)

    if len(words) < MIN_SHARED_WORDS or len(other_words) != len(words) + 1:
        return False

    return any(other_words[:index] + other_words[index + 1:] == words for index in range(len(other_words)))


def get_recent_searches(history, open_terms=(), limit=MAX_RECENT):
    """history: the newest first. open_terms: the searches that have a tab, which are already in sight."""

    recent = []
    previous = None

    for term in history:
        term = str(term)

        # Attempts come one after the other; the last one made stays
        is_attempt = previous is not None and is_other_attempt(term, previous)
        previous = term

        if is_attempt or any(is_same_search(term, other) for other in (*open_terms, *recent)):
            continue

        recent.append(term)

        if len(recent) >= limit:
            break

    return recent
