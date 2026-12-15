# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Opens every section of Settings and writes, as JSON, where the controls of each card end, group by group
(D-683). Run by test_sd_settings_align.py."""

import json
import os
import sys
import traceback


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {}

    def children(widget):
        child = widget.get_first_child()

        while child is not None:
            yield child
            child = child.get_next_sibling()

    def row_box(card):
        child = card.get_first_child()
        return child.get_child() if child is not None and child.has_css_class("sd-settings-link") else child

    def control_end(card, root):
        # Where the last thing of the card's row ends, without the ˅/› column: the switch, the button…
        box = row_box(card)
        widgets = [child for child in children(box) if child.get_visible()] if box is not None else []

        # The ˅ of an expander, the › of a link or the empty slot that keeps their column
        is_link = card.get_first_child() is not None and card.get_first_child().has_css_class("sd-settings-link")

        if widgets and (widgets[-1].has_css_class("sd-settings-trailing")
                        or widgets[-1].has_css_class("sd-settings-expander")
                        or (is_link and isinstance(widgets[-1], Gtk.Image))):
            widgets = widgets[:-1]

        if len(widgets) < 2:  # only the texts
            return None

        is_ok, rect = widgets[-1].compute_bounds(root)
        return round(rect.get_x() + rect.get_width()) if is_ok else None

    def measure(settings, root):
        groups = [[]]

        def visit(widget):
            for child in children(widget):
                if child.has_css_class("sd-group-title") or child.has_css_class("sd-advanced-title"):
                    groups.append([])
                elif child.has_css_class("sd-settings-card"):
                    end = control_end(child, root)

                    if end is not None:
                        groups[-1].append(end)
                else:
                    visit(child)

        visit(settings)
        return [group for group in groups if group]

    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        application = self.application
        state = {"index": -1, "sections": []}

        def step():
            try:
                settings = application.sd_settings
                index = state["index"]

                if index == -1:
                    application.on_preferences()
                    state["sections"] = [section[0] for section in application.sd_settings.sections]
                else:
                    section_id = state["sections"][index - 1] if index > 0 else None

                    if section_id is not None:
                        results[section_id] = measure(settings.section_boxes[section_id], self.widget)

                    if index >= len(state["sections"]):
                        with open(output_path, "w", encoding="utf-8") as file_handle:
                            json.dump(results, file_handle)
                        os._exit(0)  # pylint: disable=protected-access

                    settings.show_section(state["sections"][index])

            except Exception:  # pylint: disable=broad-except
                results["error"] = traceback.format_exc()

                with open(output_path, "w", encoding="utf-8") as file_handle:
                    json.dump(results, file_handle)
                os._exit(1)  # pylint: disable=protected-access

            state["index"] += 1
            return True

        GLib.timeout_add(800, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
