# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Ideas for wishes: your searches that found nothing, or only locked files (noted a minute after you search). What
you can download now isn't one. No GTK here."""

import time

from pynicotine.config import config

NOT_FOUND = "not_found"
LOCKED = "locked"

MAX_SEARCHES = 10        # searches remembered
MAX_AGE = 60 * 86400     # older ideas aren't shown


def _settings():
    return config.sections["souldigger"]


def _key(text):
    # Without the " - " between artist and record, so "Talk Talk - Spirit of Eden" is the wish
    # "Talk Talk Spirit of Eden"
    return " ".join(word for word in text.lower().split() if word != "-")


def note_search(term, reason, now=None):
    """Called a minute after a search to Everyone. reason: NOT_FOUND, LOCKED, or None if it found something you can
    download, and then it's no longer an idea."""

    term = " ".join(str(term).split())

    if not term:
        return

    searches = [item for item in _settings()["wish_ideas_searches"] if _key(item[0]) != _key(term)]

    if reason is not None:
        searches.insert(0, [term, reason, int(now or time.time())])

    _settings()["wish_ideas_searches"] = searches[:MAX_SEARCHES]


def get_ideas(wishes, now=None):
    """{search in lower case: NOT_FOUND or LOCKED}, without the ones that are wishes already."""

    now = int(now or time.time())
    taken = {_key(row["query"]) for row in wishes}
    ideas = {}

    for term, reason, timestamp in _settings()["wish_ideas_searches"]:
        if reason == 0:
            # Older versions kept the number of results
            reason = NOT_FOUND

        if reason in {NOT_FOUND, LOCKED} and now - timestamp <= MAX_AGE and _key(term) not in taken:
            ideas[term.lower()] = reason

    return ideas
