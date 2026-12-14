# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The health of your collection (D-555): folder names that say nothing about the music in them. Without GTK,
so it can be tested on its own; the counting is in gtkgui/sdprofile.get_collection_health."""

import os
import re

# D-555: folder names that say nothing about the music in them
GENERIC_FOLDER_NAMES = frozenset((
    "new folder", "untitled folder", "untitled", "unknown", "unknown album", "unknown artist", "nova carpeta",
    "sense títol", "desconegut", "nueva carpeta", "sin título", "sin titulo", "desconocido", "nouveau dossier",
    "sans titre", "neuer ordner", "unbenannt", "nuova cartella", "senza titolo", "karpeta berria", "album",
    "music", "música", "musica", "musique", "musik", "mp3", "flac", "audio", "misc", "temp", "tmp", "download",
    "downloads", "descargas", "baixades", "folder", "carpeta", "new", "copy", "track", "tracks"
))
# «New folder (2)», «Nova carpeta - còpia», «01», «2019-05-12», «___»: no words at all, or a copy of a generic name
GENERIC_COPY_PATTERN = re.compile(r"^(.*?)\s*(?:\(\d+\)|[-–]?\s*(?:copy|còpia|copia|kopie|copie)(?:\s*\(\d+\))?)$",
                                  re.IGNORECASE)
NO_WORDS_PATTERN = re.compile(r"^[\W\d_]*$")
# «CD1», «Disc 2», «Disk 1 - Live»: the name that counts is the album folder above
DISC_FOLDER_PATTERN = re.compile(r"^\s*(?:cd|disc|disk|dvd|vinyl|side|cara)\s*[\da-d]\b", re.IGNORECASE)


def is_confusing_folder_name(name):
    """True for «New folder», «Untitled (2)», «01» or «___»: nobody can tell what's inside (D-555)."""

    name = (name or "").strip()

    if NO_WORDS_PATTERN.match(name):
        return True

    match = GENERIC_COPY_PATTERN.match(name)

    if match is not None:
        name = match.group(1).strip()

    return name.lower() in GENERIC_FOLDER_NAMES


def album_folder_name(folder_path):
    """The name that says what the album is: for «…\\Album\\CD1», «Album»."""

    name = os.path.basename(folder_path.rstrip("\\/"))

    if DISC_FOLDER_PATTERN.match(name):
        parent_name = os.path.basename(os.path.dirname(folder_path.rstrip("\\/")))
        return parent_name or name

    return name
