# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The legal notices.

The GPL (sections 0 and 5d) asks a program with windows to show "Appropriate Legal Notices": the copyright, that
there is no warranty, that it can be shared under the GPL, and how to read the license. Settings › About shows
them, with the licenses of the work of other people that travels with Digsikah. The texts of the licenses are read
from disk, so they can be read without Internet: from the "licenses" folder next to Digsikah.exe (setup.py puts
them there), or from the repository when running from the source code."""

import os
import sys

import pynicotine

LICENSE_URL = "https://www.gnu.org/licenses/gpl-3.0.html"
THIRD_PARTY_NOTICES_FILE = "THIRD-PARTY-NOTICES.txt"
SOURCE_CODE_FILE = "SOURCE-CODE.txt"  # written by build-aux/windows/third_party_notices.py
LICENSE_NAMES = {
    "GPL-3.0-or-later": "GPL 3.0+", "MIT": "MIT", "CC-BY-4.0": "CC BY 4.0", "CC-BY-SA-4.0": "CC BY-SA 4.0",
    "ISC": "ISC"
}

# The license files, by SPDX identifier: their name in the "licenses" folder of the Windows version
# and in the repository (COPYING for the GPL, the rest in LICENSES/)
LICENSE_FILES = {
    "GPL-3.0-or-later": ("COPYING.txt", "COPYING"),
    "MIT": ("MIT.txt", os.path.join("LICENSES", "MIT.txt")),
    "CC-BY-4.0": ("CC-BY-4.0.txt", os.path.join("LICENSES", "CC-BY-4.0.txt")),
    "CC-BY-SA-4.0": ("CC-BY-SA-4.0.txt", os.path.join("LICENSES", "CC-BY-SA-4.0.txt")),
    "ISC": ("ISC.txt", os.path.join("LICENSES", "ISC.txt"))
}


def get_copyright_lines():
    """The copyright of Digsikah and of the projects it comes from, as pynicotine/__init__.py says it."""
    return pynicotine.__copyright__.splitlines()


def get_third_party():
    """What other people made and Digsikah carries inside: (name, what it's for, license, copyright, URL)."""

    return [
        ("Fluent UI System Icons", _("Icons"), "MIT", "© 2020 Microsoft Corporation",
         "https://github.com/microsoft/fluentui-system-icons"),
        ("FlagKit", _("Country flags"), "MIT", "© 2016 Bowtie AB", "https://github.com/madebybowtie/FlagKit"),
        # The Windows emoji font has no country flags. The flags are Twemoji art (CC BY 4.0); the font that holds them,
        # by TalkJS, is MIT, and we renamed it and gave each flag an outline (no change in the art)
        ("Twemoji Country Flags", _("Country flags in emojis"), "CC-BY-4.0",
         "© Twitter, Inc and other contributors (art), © 2022 TalkJS (font)",
         "https://github.com/talkjs/country-flag-emoji-polyfill"),
        ("tinytag", _("Reads the tags of audio files"), "MIT",
         "© 2014–2026 Tom Wallroth, Mat (mathiascode) et al.", "https://github.com/tinytag/tinytag"),
        # GPL 2 or later, so in Digsikah it goes under the same version 3 as the rest
        ("mutagen", _("Puts covers inside audio files"), "GPL-3.0-or-later",
         "© 2005–2026 Joe Wreschnig, Michael Urman, Christoph Reiter et al.", "https://github.com/quodlibet/mutagen"),
        # The borders are Natural Earth's (public domain); world-atlas is who gives them ready to use
        ("world-atlas", _("World map in Statistics"), "ISC", "© 2013–2019 Michael Bostock",
         "https://github.com/topojson/world-atlas"),
        # CC BY-SA 4.0 §3: creator, copyright, license, link, and that it was adapted. IP2Location asks for the sentence
        # "... uses the IP2Location LITE database for IP geolocation"
        ("IP2Location LITE",
         _("Digsikah uses the IP2Location LITE database for IP geolocation: the country of each user. "
           "Adapted to another format"),
         "CC-BY-SA-4.0", "© 2001–2025 Hexasoft Development Sdn. Bhd.", "https://lite.ip2location.com")
    ]


def _license_folders():

    folders = []

    if getattr(sys, "frozen", False):
        folders.append(os.path.join(os.path.dirname(sys.executable), "licenses"))

    # Running from the source code: the root of the repository
    folders.append(os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
    return folders


def get_license_path(license_id):
    """The text of a license on disk, or None if it isn't there."""

    if license_id not in LICENSE_FILES:
        return None

    frozen_name, source_name = LICENSE_FILES[license_id]

    for folder_path in _license_folders():
        for file_name in (frozen_name, source_name):
            file_path = os.path.join(folder_path, file_name)

            if os.path.isfile(file_path):
                return file_path

    return None


def read_license(license_id):
    """The text of a license, or None if it can't be read (the window then offers the web page)."""

    file_path = get_license_path(license_id)

    if file_path is None:
        return None

    try:
        with open(file_path, encoding="utf-8") as file_handle:
            return file_handle.read()

    except OSError:
        return None


def get_third_party_notices_path():
    """THIRD-PARTY-NOTICES.txt: the libraries of the Windows version (GTK, Python...) with their versions, licenses
    and where their source code is. The build makes it; it doesn't exist in the source code."""

    for folder_path in _license_folders()[:-1]:
        file_path = os.path.join(folder_path, THIRD_PARTY_NOTICES_FILE)

        if os.path.isfile(file_path):
            return file_path

    return None


def get_source_url(default_url):
    """GPL section 6: where the source code of this very version is. The Windows build knows its commit and
    leaves it in licenses/SOURCE-CODE.txt; without it (from the source code, or an older build), the
    repository's page."""

    for folder_path in _license_folders()[:-1]:
        try:
            with open(os.path.join(folder_path, SOURCE_CODE_FILE), encoding="utf-8") as file_handle:
                url = file_handle.readline().strip()

        except OSError:
            continue

        if url.startswith(default_url.rstrip("/") + "/"):
            return url

    return default_url
