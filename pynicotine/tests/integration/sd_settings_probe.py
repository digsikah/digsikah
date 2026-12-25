# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Opens every section of Settings and writes, as JSON, the place of its cards and the space after what ends each one
(a control, the ˅ or the ›). Run by test_sd_settings_align.py."""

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
    from pynicotine.config import config  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import sdsettings  # pylint: disable=import-outside-toplevel

    results = {}

    def children(widget):
        child = widget.get_first_child()

        while child is not None:
            yield child
            child = child.get_next_sibling()

    def row_box(card):
        child = card.get_first_child()
        return child.get_child() if child is not None and child.has_css_class("sd-settings-link") else child

    def get_ends(widget, root):
        is_ok, rect = widget.compute_bounds(root)
        return (round(rect.get_x()), round(rect.get_x() + rect.get_width())) if is_ok else None

    def last_widgets(box):
        # The ˅ if there is one, and the control before it. A row that only has texts has neither
        widgets = [child for child in children(box) if child.get_visible()]
        chevron = None

        if widgets and widgets[-1].has_css_class("sd-settings-expander"):
            chevron = widgets.pop()

        control = widgets[-1] if len(widgets) > 1 and not widgets[-1].get_hexpand() else None
        return control, chevron

    def get_card_texts(widget):
        if widget.has_css_class("sd-card-text"):
            return [widget] if widget.get_visible() else []

        return [label for child in children(widget) for label in get_card_texts(child)]

    def measure_card(card, root):
        box = row_box(card)

        if not isinstance(box, Gtk.Box):
            return None

        control, chevron = last_widgets(box)
        _start, card_end = get_ends(card, root)
        result = {"space": None, "options": [], "texts": []}

        if control is not None and box.get_orientation() == Gtk.Orientation.HORIZONTAL:
            # The width of each text, and the space from it to the control
            for label in get_card_texts(box):
                text_start, text_end = get_ends(label, root)
                result["texts"].append((text_end - text_start, get_ends(control, root)[0] - text_end))

        if chevron is not None:
            # Its drawing, 16 px in the middle of the button
            result["space"] = card_end - (sum(get_ends(chevron, root)) // 2 + 8)
            # The order of the tabs has only the ˅: nothing over it to line up with
            control_end = get_ends(control, root)[1] if control is not None else None

            for option in children(card.sd_expander_children) if control is not None else ():
                option_control, _chevron = last_widgets(option.get_last_child())

                if option_control is not None:
                    result["options"].append(control_end - get_ends(option_control, root)[1])

        elif control is not None:
            result["space"] = card_end - get_ends(control, root)[1]

        return result

    def open_expanders(widget):
        # What is folded has no place yet
        for child in children(widget):
            if child.has_css_class("sd-settings-expander"):
                child.set_active(True)
            else:
                if isinstance(child, Gtk.Revealer):
                    child.set_reveal_child(True)  # the card of an option that only shows while it applies

                open_expanders(child)

    def check_own_cards(settings):
        """The options that depend on another one: folded under a ˅ or in a card of their own that comes and goes."""

        folded = {}

        for _section_id, row in settings.all_rows:
            if hasattr(row, "expander"):
                folded[row.expander] = folded.get(row.expander, 0) + 1

        words = next(row for _section_id, row in settings.all_rows if row.key == "censorwords")
        field = next(row for section_id, row in settings.all_rows if section_id == "chat" and row.revealer is not None)
        ask = next(row for _section_id, row in settings.all_rows if row.key == "exitdialog")
        advanced = next(rows for section_id, _title, _icon, rows in settings.sections if section_id == "chat")
        advanced = advanced[advanced.index(sdsettings.ADVANCED) + 1:]
        states = []
        counts = []
        lit = []
        original = sdsettings.show_found
        sdsettings.show_found = lambda _scrolled, widget, *_args: lit.append(widget)

        for is_active in (False, True, False):
            words.widget.set_active(is_active)
            states.append(field.revealer.get_reveal_child())
            counts.append(settings._count_cards(  # pylint: disable=protected-access
                advanced, settings._get_own_card_rows(advanced)))  # pylint: disable=protected-access
            settings.on_open_found("chat", field)

        sdsettings.show_found = original
        ask.widget.set_active(False)
        asks = config.sections["ui"]["exitdialog"]
        ask.widget.set_active(True)

        return {"folded": list(folded.values()), "states": states, "asks": bool(asks),
                "found": [lit[0] is field.parent_card, lit[1] is field.found_widget], "counts": counts}

    def get_card_icons(widget):
        if widget.has_css_class("sd-settings-row-icon"):
            return [widget.get_icon_name()]

        return [icon for child in children(widget) for icon in get_card_icons(child)]

    def measure(page, root):
        column = page.get_child().get_child()  # the viewport's child
        margins = column.child.get_margin_start() + column.child.get_margin_end()
        page_start, page_end = get_ends(page, root)
        result = {"cards": [], "spaces": [], "options": [], "icons": [], "texts": [],
                  "wide": column._get_maximum(1700) - margins,  # pylint: disable=protected-access
                  "narrow": column._get_maximum(700) - margins}  # pylint: disable=protected-access

        def visit(widget):
            for child in children(widget):
                if child.has_css_class("sd-settings-card"):
                    card_start, card_end = get_ends(child, root)
                    result["cards"].append((card_start - page_start, card_end - card_start, page_end - card_end))
                    measured = measure_card(child, root)
                    result["icons"] += get_card_icons(child)

                    if measured is not None:
                        result["texts"] += measured["texts"]

                    if measured is not None and measured["space"] is not None:
                        result["spaces"].append(measured["space"])
                        result["options"] += measured["options"]
                else:
                    visit(child)

        visit(page)
        return result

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
                    results["own_cards"] = check_own_cards(application.sd_settings)
                else:
                    section_id = state["sections"][index - 1] if index > 0 else None

                    if section_id is not None:
                        results[section_id] = measure(settings.section_boxes[section_id], self.widget)

                    if index >= len(state["sections"]):
                        with open(output_path, "w", encoding="utf-8") as file_handle:
                            json.dump(results, file_handle)
                        os._exit(0)  # pylint: disable=protected-access

                    settings.show_section(state["sections"][index])
                    open_expanders(settings.section_boxes[state["sections"][index]])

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
