# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The picture you choose for an artist of your collection. Digsikah keeps a small copy, only on this computer: nobody
else sees it, and the file you chose is never touched."""

import hashlib
import os

from pynicotine.config import config
from pynicotine.sdfind import fold

FOLDER_NAME = "artist-pictures"
EXTENSIONS = ("jpg", "png")


class ArtistPicture:
    """With what the picture editor needs, as sdprofilepicture for the one of your profile."""

    def __init__(self, artist):
        # Any name can be a file name this way, with its case and its accents or without them
        self.file_name = hashlib.sha256(fold(artist)[0].encode("utf-8", "replace")).hexdigest()[:32]

    def get_saved_path(self, extension):
        return os.path.join(config.data_folder_path, FOLDER_NAME, f"{self.file_name}.{extension}")

    def get_source_path(self):
        """The copy, or None if you haven't chosen any."""
        return next((path for path in map(self.get_saved_path, EXTENSIONS) if os.path.isfile(path)), None)

    @staticmethod
    def get_last_crop(_source_path):
        """The copy is already cropped."""
        return None

    def set_picture(self, saved_path, _source_path, _crop=None):
        self._remove_copies(keep=saved_path)

    def remove_picture(self):
        self._remove_copies()

    def _remove_copies(self, keep=None):

        for extension in EXTENSIONS:
            path = self.get_saved_path(extension)

            if path != keep:
                try:
                    os.remove(path)
                except OSError:
                    pass
