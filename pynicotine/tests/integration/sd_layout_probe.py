# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Souldigger, visits every section and writes, as JSON, where the big boxes of each one start and
end (D-373). Run by test_sd_layout.py; also useful by hand: python3 sd_layout_probe.py out.json [args]."""

import json
import os
import sys


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk  # pylint: disable=import-outside-toplevel
    import pynicotine.gtkgui.mainwindow as mainwindow  # pylint: disable=import-outside-toplevel

    box_classes = {"sd-card", "sd-empty-card", "sd-home-page", "sd-segmented", "sd-chat-sidebar"}
    row_types = (Gtk.Button, Gtk.Entry, Gtk.MenuButton, Gtk.ColumnView, Gtk.DropDown)
    results = {}

    def bounds(widget, root):
        is_ok, rect = widget.compute_bounds(root)
        return (rect.get_x(), rect.get_y(), rect.get_x() + rect.get_width(),
                rect.get_y() + rect.get_height()) if is_ok else None

    def walk(widget, inside_header=False):
        child = widget.get_first_child()

        while child is not None:
            if child.get_mapped():
                yield child
                yield from walk(child)

            child = child.get_next_sibling()

    def measure(window):
        edges = []

        for widget in walk(window.notebook.widget):
            if not (box_classes & set(widget.get_css_classes()) or isinstance(widget, row_types)):
                continue

            rect = bounds(widget, window.widget)

            # Not the arrows of a row of tabs and other tiny bits
            if rect and rect[2] - rect[0] > 20 and rect[3] - rect[1] > 20:
                edges.append(rect)

        notebook = bounds(window.notebook.widget, window.widget)
        return {
            "window": [window.widget.get_width(), window.widget.get_height()],
            "notebook": notebook,
            "left": min(edge[0] for edge in edges), "right": max(edge[2] for edge in edges),
            "top": min(edge[1] for edge in edges), "bottom": max(edge[3] for edge in edges)
        }

    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        pages = [("transfers", self.downloads_page), ("uploads", self.uploads_page),
                 ("chat", self.private_page), ("rooms", self.chatrooms_page), ("search", self.search_page),
                 ("users", self.userlist_page), ("browse", self.userbrowse_page),
                 ("myshares", self.myshares_ui.page)]
        state = {"index": 0}

        def step():
            index = state["index"]

            if index > 0:
                results[pages[index - 1][0]] = measure(self)

            if index >= len(pages):
                with open(output_path, "w", encoding="utf-8") as file_handle:
                    json.dump(results, file_handle)
                os._exit(0)  # pylint: disable=protected-access

            self.change_main_page(pages[index][1])
            state["index"] += 1
            return True

        GLib.timeout_add(1200, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
