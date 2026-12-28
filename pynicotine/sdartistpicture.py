# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The picture you choose for an artist of your collection. Digsikah keeps a small copy, only on this computer: nobody
else sees it, and the file you chose is never touched. Of one found on the internet, who made it is kept too."""

import hashlib
import os

from pynicotine.config import config
from pynicotine.logfacility import log
from pynicotine.sdfind import fold
from pynicotine.utils import encode_path

FOLDER_NAME = "artist-pictures"
EXTENSIONS = ("jpg", "png")
CREDIT_EXTENSION = "txt"
MAX_CREDIT_SIZE = 1000
FOUND_PATH = ""  # as the file you chose, for a picture found on the internet
SKIPPED_NAME = "skipped.txt"


class ArtistPicture:
    """With what the picture editor needs, as sdprofilepicture for the one of your profile."""

    def __init__(self, artist, credit=""):
        """credit: of the picture found on the internet that is about to be saved."""

        self.credit = credit
        # Any name can be a file name this way, with its case and its accents or without them
        name = fold(artist)[0]
        self.file_name = self._get_file_name(name)

        if "'" in name and self.get_source_path() is None:
            self._bring_old_copy(self._get_file_name(name.replace("'", "’")))

    @staticmethod
    def _get_file_name(name):
        return hashlib.sha256(name.encode("utf-8", "replace")).hexdigest()[:32]

    def _bring_old_copy(self, old_file_name):
        """Before, the typographic apostrophe made another file name."""

        for extension in (*EXTENSIONS, CREDIT_EXTENSION):
            path = self.get_saved_path(extension)

            try:
                os.replace(encode_path(os.path.join(os.path.dirname(path), f"{old_file_name}.{extension}")),
                           encode_path(path))
            except OSError:
                pass  # as nearly always, there isn't any

    def get_saved_path(self, extension):
        return os.path.join(config.data_folder_path, FOLDER_NAME, f"{self.file_name}.{extension}")

    def get_source_path(self):
        """The copy, or None if you haven't chosen any."""
        return next((path for path in map(self.get_saved_path, EXTENSIONS) if os.path.isfile(path)), None)

    def get_credit(self):
        """Who made it and its licence, or "" for a picture of yours."""

        try:
            with open(encode_path(self.get_saved_path(CREDIT_EXTENSION)), encoding="utf-8") as file_handle:
                return file_handle.read(MAX_CREDIT_SIZE).strip()

        except (OSError, ValueError):
            return ""

    @staticmethod
    def get_last_crop(source_path):
        """The copy is already cropped. In a tall photo from the internet, the face is at the top."""
        return (1.0, 0.5, 0.0) if source_path == FOUND_PATH else None

    def set_picture(self, saved_path, source_path, _crop=None):

        self._remove_copies(keep=saved_path)

        if source_path == FOUND_PATH:
            self._save_credit()

        elif source_path not in map(self.get_saved_path, EXTENSIONS):
            # Another one. The one there was, moved or zoomed, is still of who made it
            self._remove(self.get_saved_path(CREDIT_EXTENSION))

    def remove_picture(self):
        self._remove_copies()
        self._remove(self.get_saved_path(CREDIT_EXTENSION))

    def _save_credit(self):

        try:
            with open(encode_path(self.get_saved_path(CREDIT_EXTENSION)), "w", encoding="utf-8") as file_handle:
                file_handle.write(self.credit)

        except OSError as error:
            log.add_debug("Cannot save who made a picture: %s", error)

    @staticmethod
    def _remove(path):

        try:
            os.remove(encode_path(path))
        except OSError:
            pass

    def _remove_copies(self, keep=None):

        for extension in EXTENSIONS:
            path = self.get_saved_path(extension)

            if path != keep:
                self._remove(path)


# Going through many artists: those you skipped come at the end the next time #

def _get_skipped_path():
    return encode_path(os.path.join(config.data_folder_path, FOLDER_NAME, SKIPPED_NAME))


def get_skipped():
    """The file_name of each one."""

    try:
        with open(_get_skipped_path(), encoding="utf-8") as file_handle:
            return set(file_handle.read().split())

    except (OSError, ValueError):
        return set()


def add_skipped(artist):

    file_name = ArtistPicture(artist).file_name

    if file_name in get_skipped():
        return

    try:
        os.makedirs(encode_path(os.path.join(config.data_folder_path, FOLDER_NAME)), exist_ok=True)

        with open(_get_skipped_path(), "a", encoding="utf-8") as file_handle:
            file_handle.write(f"{file_name}\n")

    except OSError as error:
        log.add_debug("Cannot save which artist was skipped: %s", error)
