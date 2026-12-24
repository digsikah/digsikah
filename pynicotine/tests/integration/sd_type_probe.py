# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, visits the sections, the menus that float (popovers), Settings, Help, the guided tour and a
dialog, and writes, as JSON, the size and weight that every text is really drawn with. Run by
test_sd_type_rendered.py. The CSS test (test_sd_type_ramp) can't see a text that takes no size from the CSS at
all, such as popovers at GTK's own 13.3 px."""

import json
import os
import sys


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from gi.repository import Pango  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {}

    def walk(widget):
        child = widget.get_first_child()

        while child is not None:
            if child.get_mapped():
                yield child
                yield from walk(child)

            child = child.get_next_sibling()

    def get_lines(widget):
        # Of a text that wraps, as it is broken now
        if not isinstance(widget, Gtk.Label) or not widget.get_wrap():
            return []

        layout = widget.get_layout()
        text = layout.get_text().encode("utf-8")
        lines = [layout.get_line_readonly(number) for number in range(layout.get_line_count())]
        return [text[line.start_index:line.start_index + line.length].decode("utf-8") for line in lines]

    def measure():
        texts = []

        for window in Gtk.Window.list_toplevels():
            if not window.get_visible():
                continue

            for widget in walk(window):
                if not isinstance(widget, (Gtk.Label, Gtk.Inscription)) or not (widget.get_text() or "").strip():
                    continue

                description = widget.get_pango_context().get_font_description()
                size = description.get_size() / Pango.SCALE

                if not description.get_size_is_absolute():
                    size = size * 96 / 72

                classes = set(widget.get_css_classes())
                ancestor = widget.get_parent()

                for _level in range(3):
                    if ancestor is None:
                        break

                    classes.update(ancestor.get_css_classes())
                    ancestor = ancestor.get_parent()

                texts.append({"text": widget.get_text()[:40], "px": round(size, 1),
                              "weight": int(description.get_weight()), "classes": sorted(classes),
                              "card_text": widget.has_css_class("sd-card-text"), "lines": get_lines(widget)})

        return texts

    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        application = self.application
        chrome = self.sd_chrome

        def close_others():
            for window in Gtk.Window.list_toplevels():
                if window is not self.widget and window.get_visible() and isinstance(window, Gtk.Window):
                    window.close()

        pages = [("transfers", lambda: self.change_main_page(self.downloads_page)),
                 ("chat", lambda: self.change_main_page(self.private_page)),
                 ("rooms", lambda: self.change_main_page(self.chatrooms_page)),
                 ("search", lambda: self.change_main_page(self.search_page)),
                 ("wishes", self.search.show_wishes),
                 ("users", lambda: self.change_main_page(self.userbrowse_page)),
                 ("discover", lambda: self.sd_users.view_buttons["discover"].set_active(True)),
                 ("myshares", lambda: self.change_main_page(self.myshares_ui.page)),
                 ("access", lambda: self.myshares.show_access(("person", "someone"))),
                 # The menus that float: they are drawn in a surface of their own
                 ("activity", chrome.bell.button.popup),
                 ("me-menu", lambda: (chrome.bell.button.popdown(), chrome.me_button.popup())),
                 ("settings", lambda: (chrome.me_button.popdown(), application.on_preferences())),
                 ("help", lambda: (application.sd_settings.hide() if hasattr(application.sd_settings, "hide")
                                   else None, application.show_help())),
                 ("tour", lambda: (close_others(), self.change_main_page(self.downloads_page),
                                   application.start_tour())),
                 ("dialog", lambda: (application.sd_tour.on_next() if application.sd_tour else None,
                                     close_others(), application.show_import()))]
        state = {"index": 0}

        def step():
            index = state["index"]

            if index > 0:
                results[pages[index - 1][0]] = measure()

            if index >= len(pages):
                with open(output_path, "w", encoding="utf-8") as file_handle:
                    json.dump(results, file_handle)
                os._exit(0)  # pylint: disable=protected-access

            try:
                pages[index][1]()
            except Exception as error:  # pylint: disable=broad-except
                results[pages[index][0] + "-error"] = str(error)

            state["index"] += 1
            return True

        GLib.timeout_add(1200, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
