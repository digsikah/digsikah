# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""How much each shared folder takes, with everything inside it, for the lists of Shared Folders."""

import os

from pynicotine.core import core


class FolderSizes:
    """Size of any folder, from the last scan. The files are gone through once, and only the sizes of the folders asked
    for are read: with a huge collection, a list with a few folders doesn't have to add up all of it."""

    def __init__(self):

        self._folders = {}  # {folder: (its files, the folders directly inside)}
        self._sizes = {}

    def forget(self):
        """After a scan."""

        self._folders = {}
        self._sizes = {}

    def get(self, folder_path):
        """Only shared files count; a folder with nothing scanned has no size (None)."""

        if not self._folders:
            self._read_folders()

        folder_path = folder_path.rstrip("\\/")
        return self._add_up(folder_path) if folder_path in self._folders else None

    def _read_folders(self):

        if core.shares is None:
            return

        for destination in ("public_files", "buddy_files", "trusted_files"):
            for file_path in core.shares.share_dbs.get(destination) or ():
                folder_path = file_path.rpartition(os.sep)[0]

                if folder_path not in self._folders:
                    self._add_folder(folder_path)

                self._folders[folder_path][0].append(file_path)

    def _add_folder(self, folder_path):

        self._folders[folder_path] = ([], [])

        while folder_path:
            parent_path = folder_path.rpartition(os.sep)[0]
            is_known = parent_path in self._folders

            if not is_known:
                self._folders[parent_path] = ([], [])

            self._folders[parent_path][1].append(folder_path)

            if is_known:
                return

            folder_path = parent_path

    def _add_up(self, folder_path):

        if folder_path not in self._sizes:
            file_paths, inner_paths = self._folders[folder_path]
            self._sizes[folder_path] = (
                sum(self._get_file_size(file_path) for file_path in file_paths)
                + sum(self._add_up(inner_path) for inner_path in inner_paths))

        return self._sizes[folder_path]

    @staticmethod
    def _get_file_size(file_path):

        # A Database of the scan, not a dict: it has no items()
        for destination in ("public_files", "buddy_files", "trusted_files"):
            file = (core.shares.share_dbs.get(destination) or {}).get(file_path)

            if file is not None:
                return file[1] or 0

        return 0
