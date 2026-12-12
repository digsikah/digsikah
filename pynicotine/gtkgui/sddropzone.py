# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Drag a folder from File Explorer onto My shares to share it (D-089, D-428), as in the W-Comparticions
mockup: while you hold it over the page, a dashed frame says «Drop it to share it», with the folder, how
many files it has and how much it takes."""

import os
import time

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import human_size
from pynicotine.utils import humanize

COUNT_TIME_LIMIT = 0.25  # seconds: a huge folder isn't counted, so the drag never gets stuck


def count_folder(folder_path, time_limit=COUNT_TIME_LIMIT):
    """(files, bytes) in a folder and its subfolders, or None if it takes too long."""

    start_time = time.monotonic()
    num_files = total_size = 0
    pending = [folder_path]

    while pending:
        if time.monotonic() - start_time > time_limit:
            return None

        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(entry.path)

                    elif entry.is_file(follow_symlinks=False):
                        num_files += 1
                        total_size += entry.stat(follow_symlinks=False).st_size

        except OSError:
            continue

    return num_files, total_size


def get_folder_paths(file_list):

    if file_list is None:
        return []

    paths = (file.get_path() for file in file_list.get_files())
    return [path for path in paths if path and os.path.isdir(path)]


class FolderDropZone:

    def __init__(self, child, on_folders_dropped):

        self.on_folders_dropped = on_folders_dropped
        self.widget = Gtk.Overlay(child=child, hexpand=True, vexpand=True)

        self.zone = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, visible=False, can_target=False,
                            halign=Gtk.Align.FILL, valign=Gtk.Align.FILL)
        add_css_class(self.zone, "sd-drop-zone")

        # Over the page's boxes, not over its margins
        self.zone.set_margin_start(child.get_margin_start())
        self.zone.set_margin_end(child.get_margin_end())
        self.zone.set_margin_top(child.get_margin_top())
        self.zone.set_margin_bottom(child.get_margin_bottom())

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, vexpand=True,
                        halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        icon = Gtk.Image(icon_name="sd-folder-add-symbolic", pixel_size=40)
        add_css_class(icon, "sd-drop-zone-icon")
        title = Gtk.Label(label=_("Drop it to share it"), justify=Gtk.Justification.CENTER)
        add_css_class(title, "sd-drop-zone-title")
        self.folder_label = Gtk.Label(justify=Gtk.Justification.CENTER, wrap=True, max_width_chars=60)
        add_css_class(self.folder_label, "sd-drop-zone-folder")
        note = Gtk.Label(
            label=_("It will be added as one more shared folder. Then you can put locks on it, like the others."),
            justify=Gtk.Justification.CENTER, wrap=True, max_width_chars=52)
        add_css_class(note, "sd-drop-zone-note")

        for widget in (icon, title, self.folder_label, note):
            inner.append(widget)

        self.zone.append(inner)
        self.widget.add_overlay(self.zone)

        self.drop_target = Gtk.DropTarget(actions=Gdk.DragAction.COPY, preload=True)
        self.drop_target.set_gtypes([Gdk.FileList])
        self.drop_target.connect("enter", self.on_enter)
        self.drop_target.connect("leave", self.on_leave)
        self.drop_target.connect("drop", self.on_drop)
        self.drop_target.connect("notify::value", self.on_value)
        self.widget.add_controller(self.drop_target)

    def _describe(self, folder_paths):

        if not folder_paths:
            return _("Only folders can be shared")

        if len(folder_paths) > 1:
            return _("%s folders") % humanize(len(folder_paths))

        folder_path = folder_paths[0]
        counted = count_folder(folder_path)

        if counted is None:
            return folder_path

        num_files, total_size = counted
        return _("%(folder)s · %(files)s files · %(size)s") % {
            "folder": folder_path, "files": humanize(num_files), "size": human_size(total_size)
        }

    def on_enter(self, *_args):

        self.folder_label.set_text("")
        self.zone.set_visible(True)
        return Gdk.DragAction.COPY

    def on_value(self, drop_target, *_args):

        if self.zone.get_visible():
            self.folder_label.set_text(self._describe(get_folder_paths(drop_target.get_value())))

    def on_leave(self, *_args):
        self.zone.set_visible(False)

    def on_drop(self, _drop_target, value, *_args):

        self.zone.set_visible(False)
        folder_paths = get_folder_paths(value)

        if not folder_paths:
            return False

        self.on_folders_dropped(folder_paths)
        return True
