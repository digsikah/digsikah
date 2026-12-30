# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The picture you choose for an artist of your collection. Digsikah keeps a small copy, only on this computer: nobody
else sees it, and the file you chose is never touched. Of one found on the internet, who made it is kept too."""

import hashlib
import os

from pynicotine.config import config
from pynicotine.logfacility import log
from pynicotine.sdartistnames import get_other_names
from pynicotine.sdfind import fold
from pynicotine.utils import encode_path

FOLDER_NAME = "artist-pictures"
EXTENSIONS = ("jpg", "png")
CREDIT_EXTENSION = "txt"
MAX_CREDIT_SIZE = 1000
FOUND_PATH = ""  # as the file you chose, for a picture found on the internet
# Artists that something is remembered of, by the file_name of each one
SKIPPED = "skipped.txt"    # you saw their photos and wanted none
SEARCHED = "searched-2.txt"  # searched for without you: no need to ask again until who they are is told better
LEFT_OUT = "left-out.txt"  # of the genres you didn't choose: only searched for if you ask
PLACED = "placed-3.txt"    # asked where it's from, known or not: no need to ask again until it's told better
UNSEEN = "unseen.txt"      # it has a picture that you didn't choose, and you haven't said yet that it's fine
MARKED = "to-change.txt"   # and of those, the ones you said that aren't


class ArtistPicture:
    """With what the picture editor needs, as sdprofilepicture for the one of your profile."""

    def __init__(self, artist, credit="", is_automatic=False):
        """credit: of the picture found on the internet that is about to be saved. is_automatic: nobody chose it."""

        self.credit = credit
        self.is_automatic = is_automatic
        # Any name can be a file name this way, with its case and its accents or without them
        name = fold(artist)[0]
        self.file_name = self._get_file_name(name)

        if "'" in name and self.get_source_path() is None:
            self._bring_old_copy(self._get_file_name(name.replace("'", "’")))

        self._bring_other_name_copy(artist)

    @staticmethod
    def _get_file_name(name):
        return hashlib.sha256(name.encode("utf-8", "replace")).hexdigest()[:32]

    def _bring_other_name_copy(self, artist):
        """The one chosen for "Damian “Jr. Gong” Marley", now that he is shown as "Damian Marley"."""

        other_file_names = [self._get_file_name(name) for name in get_other_names(artist)]

        if not other_file_names or self.get_source_path() is not None or self.file_name in read_list(SKIPPED):
            return

        for file_name in other_file_names:
            self._bring_old_copy(file_name)

            if self.get_source_path() is not None:
                if file_name in read_list(UNSEEN):
                    remove_from_list(UNSEEN, file_name)
                    add_to_list(UNSEEN, self.file_name)

                return

    def _bring_old_copy(self, old_file_name):
        """What was saved under another name: before, the typographic apostrophe made another one."""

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

        if self.is_automatic:
            add_to_list(UNSEEN, self.file_name)
        else:
            self.set_seen()

        if source_path == FOUND_PATH:
            self._save_credit()

        elif source_path not in map(self.get_saved_path, EXTENSIONS):
            # Another one. The one there was, moved or zoomed, is still of who made it
            self._remove(self.get_saved_path(CREDIT_EXTENSION))

    def remove_picture(self):

        self._remove_copies()
        self._remove(self.get_saved_path(CREDIT_EXTENSION))
        self.set_seen()
        # The same one would come back
        add_to_list(SKIPPED, self.file_name)

    def set_seen(self):
        """The one it has, or none, is what you want."""

        remove_from_list(UNSEEN, self.file_name)
        remove_from_list(MARKED, self.file_name)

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


# What is remembered of many artists #

def _get_list_path(name):
    return encode_path(os.path.join(config.data_folder_path, FOLDER_NAME, name))


def read_list(name):
    """The file_name of each one."""

    try:
        with open(_get_list_path(name), encoding="utf-8") as file_handle:
            return set(file_handle.read().split())

    except (OSError, ValueError):
        return set()


def _write_list(name, file_names, mode):

    try:
        os.makedirs(encode_path(os.path.join(config.data_folder_path, FOLDER_NAME)), exist_ok=True)

        with open(_get_list_path(name), mode, encoding="utf-8") as file_handle:
            file_handle.writelines(f"{file_name}\n" for file_name in file_names)

    except OSError as error:
        log.add_debug("Cannot save %s: %s", (name, error))


def add_to_list(name, file_name):
    if file_name not in read_list(name):
        _write_list(name, [file_name], "a")


def remove_from_list(name, file_name):

    file_names = read_list(name)

    if file_name in file_names:
        _write_list(name, sorted(file_names - {file_name}), "w")


def set_list(name, file_names):
    _write_list(name, sorted(file_names), "w")


def clear_list(name):
    set_list(name, ())
