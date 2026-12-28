# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What someone's list of folders adds up to. Some people share more than a million files: this is worked out in a
thread, so nothing here can touch the widgets."""

from collections import Counter

from pynicotine.sdgc import let_others_go
from pynicotine.shares import LOCKED_FOLDER_SUFFIX
from pynicotine.utils import natural_sort_key


def get_parent_path(folder_path):
    """None for a folder at the top."""

    parent_path, separator, _name = folder_path.rpartition("\\")
    return parent_path if separator else None


def link_folders(folder_paths):
    """(folders at the top, {folder: the folders right inside it}), with the folders in between too, in the order of the
    tree."""

    roots = []
    children = {}
    known = set(folder_paths)

    for folder_path in folder_paths:
        let_others_go()

        while True:
            parent_path = get_parent_path(folder_path)

            if parent_path is None:
                roots.append(folder_path)
                break

            children.setdefault(parent_path, []).append(folder_path)

            if parent_path in known:
                break

            known.add(parent_path)
            folder_path = parent_path

    for siblings in (roots, *children.values()):
        siblings.sort(key=lambda path: natural_sort_key(path.rpartition("\\")[2] or "\\"))

    return roots, children


class FolderIndex:
    """info: {folder path: [files, size, length, Counter of formats, whether some are locked]}, counting what's inside.
    roots and children: the tree. locked: the folders with a lock in the tree.

    Paths as in the tree: a locked folder that also has unlocked files is one."""

    __slots__ = ("info", "roots", "children", "locked", "_formats")

    def __init__(self, public_folders, private_folders):

        self.info = {}
        self.locked = set()
        self._formats = {}  # extension as written: "FLAC"

        for folder_path, files in public_folders:
            self._add_files(folder_path, files, is_private=False)

        public_paths = set(self.info)
        self.roots, self.children = link_folders(tuple(self.info))
        public_paths.update(self.children)

        for folder_path, files in private_folders:
            if folder_path.endswith(LOCKED_FOLDER_SUFFIX) and folder_path[:-len(LOCKED_FOLDER_SUFFIX)] in public_paths:
                folder_path = folder_path[:-len(LOCKED_FOLDER_SUFFIX)]
                self.locked.add(folder_path)

            self._add_files(folder_path, files, is_private=True)

        if private_folders:
            self.roots, self.children = link_folders(tuple(self.info))

        self._add_up()
        self.locked.update(folder_path for folder_path in self.info if folder_path not in public_paths)

    def _add_files(self, folder_path, files, is_private):

        let_others_go()
        size = length = 0
        entry = self.info.get(folder_path)

        if entry is None:
            entry = self.info[folder_path] = [0, 0, 0, Counter(), False]

        formats = entry[3]
        known_formats = self._formats

        for file_data in files:
            size += file_data.size
            attributes = file_data.attributes

            if attributes and attributes.length:
                length += attributes.length

            _name, dot, extension = file_data.path.rpartition(".")

            if dot and len(extension) <= 5:
                file_format = known_formats.get(extension)

                if file_format is None:
                    file_format = known_formats[extension] = extension.upper()

                formats[file_format] = formats.get(file_format, 0) + 1

        entry[0] += len(files)
        entry[1] += size
        entry[2] += length
        entry[4] = entry[4] or is_private

    def _add_up(self):
        """Each folder to the one it's in, from the innermost ones out."""

        info = self.info

        for parent_path in self.children:
            if parent_path not in info:
                info[parent_path] = [0, 0, 0, Counter(), False]

        for folder_path in sorted(info, key=lambda path: path.count("\\"), reverse=True):
            parent_path = get_parent_path(folder_path)

            if parent_path is None:
                continue

            num_files, size, length, formats, is_locked = info[folder_path]
            parent = info[parent_path]
            parent[0] += num_files
            parent[1] += size
            parent[2] += length
            parent[4] = parent[4] or is_locked
            parent_formats = parent[3]

            for file_format, count in formats.items():
                parent_formats[file_format] = parent_formats.get(file_format, 0) + count

    def get_tree_path(self, folder_path):
        """Where a folder of the list is in the tree."""

        if folder_path not in self.info and folder_path.endswith(LOCKED_FOLDER_SUFFIX):
            return folder_path[:-len(LOCKED_FOLDER_SUFFIX)]

        return folder_path
