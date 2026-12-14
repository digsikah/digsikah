# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""«Where I live» (D-659): the cities you can pick, searched while you type. The list comes with the program
(GeoNames, the 34,000 cities with more than 15,000 inhabitants, CC BY 4.0), so nobody is asked anything over the
network. Each city has its name as GeoNames writes it, the country code, the inhabitants and a few other ways of
writing it («BCN», «Barcelone»), so those find it too."""

import os
import unicodedata

_CITIES = None
_PATH = os.path.join(os.path.dirname(__file__), "external", "data", "cities.tsv")


def normalize(text):
    """Without capitals or accents: «València» and «valencia» are the same."""

    text = unicodedata.normalize("NFKD", str(text).casefold())
    return " ".join("".join(char for char in text if not unicodedata.combining(char)).split())


def _load():

    global _CITIES  # pylint: disable=global-statement

    if _CITIES is not None:
        return _CITIES

    cities = []

    try:
        with open(_PATH, encoding="utf-8") as file_handle:
            for line in file_handle:
                parts = line.rstrip("\n").split("\t")

                if len(parts) < 3:
                    continue

                name, country_code, population = parts[0], parts[1], parts[2]
                aliases = parts[3].split("|") if len(parts) > 3 and parts[3] else []
                keys = [normalize(name)] + [normalize(alias) for alias in aliases]
                cities.append((name, country_code, int(population or 0), keys))

    except OSError:
        pass

    _CITIES = cities  # already sorted by inhabitants, the biggest first
    return _CITIES


def search(text, limit=8):
    """The cities whose name (or another way of writing it) starts with what you typed, the biggest first; then
    the ones where a word of it starts so («york» finds New York)."""

    query = normalize(text)

    if not query:
        return []

    first = []
    second = []

    for name, country_code, population, keys in _load():
        if any(key.startswith(query) for key in keys):
            first.append((name, country_code, population))

            if len(first) >= limit:
                break

        elif len(second) < limit and len(query) >= 3 and any(f" {query}" in key for key in keys):
            second.append((name, country_code, population))

    return (first + second)[:limit]


def find(name, country_code=None):
    """The city with exactly this name (and country, if you know it), or None."""

    key = normalize(name)

    for city_name, city_country, population, _keys in _load():
        if normalize(city_name) == key and (not country_code or country_code == city_country):
            return city_name, city_country, population

    return None
