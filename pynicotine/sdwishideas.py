# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-632: ideas for wishes the program already knows, shown next to the wishlist. No GTK here.

Two sources: your searches that found nothing or almost nothing (noted a minute after you search), and the
folders you started downloading and that never finished."""

import re
import time

from pynicotine.config import config

MAX_RESULTS = 2          # a search with this many results or fewer is an idea
MAX_SEARCHES = 10        # searches remembered
MAX_AGE = 60 * 86400     # older ideas aren't shown
MAX_IDEAS = 6

_YEAR = re.compile(r"[\(\[]\s*\d{4}\s*[\)\]]")


def _settings():
    return config.sections["souldigger"]


def _key(text):
    # Without the « - » between artist and record, so «Talk Talk - Spirit of Eden» is the wish
    # «Talk Talk Spirit of Eden»
    return " ".join(word for word in text.lower().split() if word != "-")


def note_search(term, num_results, now=None):
    """Called a minute after a search to Everyone: if it found (almost) nothing, it's an idea."""

    term = " ".join(str(term).split())

    if not term or num_results > MAX_RESULTS:
        return

    now = int(now or time.time())
    searches = [item for item in _settings()["wish_ideas_searches"] if _key(item[0]) != _key(term)]
    searches.insert(0, [term, int(num_results), now])
    _settings()["wish_ideas_searches"] = searches[:MAX_SEARCHES]


def dismiss(term):
    dismissed = _settings()["wish_ideas_dismissed"]

    if _key(term) not in dismissed:
        dismissed.append(_key(term))


def folder_query(virtual_path):
    """«@@m\\Miles Davis\\Kind of Blue (1959)\\01 - So What.flac» → «Miles Davis - Kind of Blue»."""

    parts = [part for part in virtual_path.replace("/", "\\").split("\\") if part]

    if len(parts) < 2:
        return ""

    folder = parts[-2]

    if re.fullmatch(r"(?i)(cd|disc|disk)\s*\d+", folder) and len(parts) >= 3:
        parts = parts[:-1]
        folder = parts[-2]

    words = [_YEAR.sub("", folder).strip(" -_")]

    # The artist from the folder above, unless it's the share itself (@@…) or already in the name. With « - »
    # between them, so the window of the wish knows which is the artist and which the record
    if len(parts) >= 3 and not parts[-3].startswith("@@") and _key(parts[-3]) not in _key(folder):
        words.insert(0, parts[-3] + " -")

    return " ".join(" ".join(words).split())


def get_ideas(database, wishes, now=None):
    """[(kind, query, detail, timestamp)], kind «search» or «download», newest first."""

    now = int(now or time.time())
    taken = {_key(row["query"]) for row in wishes} | set(_settings()["wish_ideas_dismissed"])
    ideas = []

    for term, num_results, timestamp in _settings()["wish_ideas_searches"]:
        if now - timestamp <= MAX_AGE and _key(term) not in taken:
            ideas.append(("search", term, num_results, timestamp))
            taken.add(_key(term))

    if database is not None and database.is_open:
        connection = database._check_open()  # pylint: disable=protected-access
        done = set()
        unfinished = {}

        for row in connection.execute(
                "SELECT virtual_path, result, username, finished_at FROM transfer_history "
                "WHERE direction = 'down' AND finished_at > ? ORDER BY finished_at DESC", (now - MAX_AGE,)):
            query = folder_query(row["virtual_path"])

            if not query:
                continue

            if row["result"] == "done":
                done.add(_key(query))

            elif row["result"] in {"failed", "cancelled"} and _key(query) not in unfinished:
                unfinished[_key(query)] = (query, row["username"], row["finished_at"])

        for key, (query, username, timestamp) in unfinished.items():
            if key not in done and key not in taken:
                ideas.append(("download", query, username, timestamp))
                taken.add(key)

    ideas.sort(key=lambda idea: -idea[3])
    return ideas[:MAX_IDEAS]
