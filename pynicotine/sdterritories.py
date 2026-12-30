# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The regions that you want to see instead of the state that an artist is from: Catalonia, Scotland, Quebec… Digsikah
never decides which of them is a nation: the list has all the regions of ISO 3166-2, none is chosen until you do it, and
nothing is guessed from where you connect from. Two sets of regions are also there, because they are in more than one:
the Catalan Countries and Euskal Herria."""

import os

from collections import Counter

import pynicotine

from pynicotine.config import config
from pynicotine.utils import get_language

# What is in them, as MusicBrainz tells it: the part of Euskal Herria in France isn't a region of its own there
SETS = {
    "PPCC": ("ES-CT", "ES-VC", "ES-IB", "FR-66"),
    "EH": ("ES-PV", "ES-NC")
}
SET_STATES = {"PPCC": ("ES", "FR"), "EH": ("ES", "FR")}

_names = {}   # {language: {code: name}}


def get_territories(language=None):
    """{code: name} of all of them, in the language of the program. Read once."""

    language = language or get_language()

    if language in _names:
        return _names[language]

    file_path = os.path.join(os.path.dirname(os.path.realpath(pynicotine.__file__)), "external", "data",
                             "territories.csv")
    names = {}

    with open(file_path, encoding="utf-8") as file_handle:
        languages = next(file_handle).rsplit(" ", maxsplit=1)[-1].strip().split(";")
        column = languages.index(language) if language in languages else 0

        for line in file_handle:
            if not line.startswith("#"):
                code, *texts = line.rstrip("\n").split(";")
                names[code] = texts[column] or texts[0]

    _names[language] = names
    return names


def is_territory(code):
    return code in get_territories()


def get_territory_name(code):
    return get_territories().get(code, code)


def get_state(code):
    """"ES" of "ES-CT", or None of a set, which can be in more than one."""
    return None if code in SETS else code.partition("-")[0]


def is_in_state(code, state):
    return state in SET_STATES.get(code, (get_state(code),))


def get_repeated_names():
    """Those of more than one region ("Central"), where the state has to be said too."""
    return {name for name, count in Counter(get_territories().values()).items() if count > 1}


# What you choose for all the artists #

def get_chosen():
    """The territories that take the place of the state, in the order you chose them."""

    codes = config.sections["souldigger"]["artist_territories"]
    return [code for code in dict.fromkeys(codes) if is_territory(code)] if isinstance(codes, list) else []


def set_chosen(codes):

    codes = list(codes)

    if codes != get_chosen():
        config.sections["souldigger"]["artist_territories"] = codes
        config.write_configuration()


def add_choice(codes, code):
    """A set takes the place of its regions, so that all of it says the same. A region that you choose after its set is
    an exception to it."""

    return [other for other in codes if other != code and other not in SETS.get(code, ())] + [code]


def remove_choices(codes, regions):
    """So that an artist of these regions says the state again."""
    return [code for code in codes if code not in regions and not set(SETS.get(code, ())) & set(regions)]


def find_chosen(regions, chosen):
    """The territory shown for an artist of these regions, from the smallest to the largest, or None for the state. A
    region comes before its set."""

    for region in regions:
        if region in chosen:
            return region

    return next((code for code in chosen if set(SETS.get(code, ())) & set(regions)), None)


def get_main_region(regions):
    """The one with a name in the list: of a town of Barcelona, Catalonia and not its province."""
    return next((region for region in regions if is_territory(region)), None)


def get_region_options(regions):
    """What an artist of these regions can say instead of the state."""

    main_region = get_main_region(regions)
    sets = [code for code, members in SETS.items() if set(members) & set(regions)]
    return ([main_region] if main_region is not None else []) + sets
