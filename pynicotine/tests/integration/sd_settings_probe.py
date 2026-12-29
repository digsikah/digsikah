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
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import GObject  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine import sdaudio  # pylint: disable=import-outside-toplevel
    from pynicotine import sdwaveform  # pylint: disable=import-outside-toplevel
    from pynicotine.config import config  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import sdsettings  # pylint: disable=import-outside-toplevel

    results = {}
    # Their options are only there on Windows
    sdaudio.is_available = sdaudio.has_equalizer = sdwaveform.is_available = lambda: True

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

        if not isinstance(box, Gtk.Box) or box.get_orientation() != Gtk.Orientation.HORIZONTAL:
            return None  # A block of its own, as the patterns of the names

        control, chevron = last_widgets(box)
        _start, card_end = get_ends(card, root)
        result = {"space": None, "texts": []}

        if control is not None:
            # The width of each text, and the space from it to the control
            for label in get_card_texts(box):
                text_start, text_end = get_ends(label, root)
                result["texts"].append((text_end - text_start, get_ends(control, root)[0] - text_end))

        if chevron is not None:
            # Its drawing, 16 px in the middle of the button
            result["space"] = card_end - (sum(get_ends(chevron, root)) // 2 + 8)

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
        """The options that depend on another one, each in a card of its own that comes and goes."""

        # A ˅ beside a switch would take it out of line with the others
        switch_keys = [row.key for _section_id, row in settings.all_rows if row.kind == "switch"
                       and any(widget.has_css_class("sd-settings-expander")
                               for widget in children(row.found_widget.get_first_child()))]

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
            counts.append(settings._count_cards(advanced))  # pylint: disable=protected-access
            settings.on_open_found("chat", field)

        sdsettings.show_found = original
        player_rows = [row for section_id, row in settings.all_rows if section_id == "player"]
        player = []

        for is_active in (True, False):
            player_rows[0].widget.set_active(is_active)
            player.append([row.title for row in player_rows
                           if row.revealer is None or row.revealer.get_reveal_child()])

        ask.widget.set_active(False)
        asks = config.sections["ui"]["exitdialog"]
        ask.widget.set_active(True)

        return {"switches_with_chevron": switch_keys, "states": states, "asks": bool(asks),
                "found": [lit[0] is field.parent_card, lit[1] is field.found_widget], "counts": counts,
                "player": player}

    def check_values(application):
        """What restoring a section, a port or a text that's still being typed leave saved and applied."""

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets import dialogs  # pylint: disable=import-outside-toplevel

        settings = application.sd_settings
        rows = {row.key or row.title: row for _section_id, row in settings.all_rows}
        notifications = config.sections["notifications"]
        reconnections = []
        answers = {}

        class Dialog:
            """Keeps its callback, or its message, instead of opening"""

            def __init__(self, title="", message="", callback=None, **_kwargs):
                answers[title] = (message, callback)

            def present(self):
                pass

        def get_uncovered(section_rows):
            return [row.title for row in section_rows
                    if row.kind in {"switch", "choice", "number", "folder", "order", "time"}
                    and row.get_default() is None]

        def restore(section_id):
            title, section_rows = next((title, rows) for identifier, title, _icon, rows in settings.sections
                                       if identifier == section_id)
            settings.on_restore_section(None, section_rows, title)
            answers.pop("Restore this section")[1](None, "ok", None)

        original_option, original_message = dialogs.OptionDialog, dialogs.MessageDialog
        dialogs.OptionDialog = dialogs.MessageDialog = Dialog
        result = {"uncovered": [title for section_id, _title, _icon, section_rows in settings.sections
                                if section_id not in {"about", "privacy"} for title in get_uncovered(section_rows)]}

        for row in rows.values():
            if row.apply is sdsettings._reconnect:  # pylint: disable=protected-access
                row.apply = lambda: reconnections.append(1)

        # Each section goes back to the start, and nothing is applied when it already was
        config.sections["ui"]["sd_accent"] = "cirera"
        config.sections["ui"]["sd_theme"] = "light"
        notifications["notification_popup_private_message"] = False
        settings.update_values()
        result["elsewhere"] = [value for value, button in rows["sd_accent"].swatches.items() if button.get_active()]
        # Light or dark from the command palette, with the page open
        theme = next(row for row in rows.values()
                     if row.setter == sdsettings._set_theme)  # pylint: disable=protected-access
        application.window.sd_chrome.on_toggle_theme()
        result["theme"] = [theme.values[theme.widget.get_selected()], config.sections["ui"]["sd_theme"]]
        restore("appearance")
        restore("notifications")
        restore("connection")
        result["restored"] = [config.sections["ui"]["sd_accent"], config.sections["ui"]["sd_theme"],
                              notifications["notification_popup_private_message"],
                              [value for value, button in rows["sd_accent"].swatches.items() if button.get_active()]]
        result["reconnections"] = [len(reconnections)]

        # The port is applied once, after the last click
        port = next(row for row in rows.values() if row.kind == "number")

        for _index in range(5):
            port.widget.spin(Gtk.SpinType.STEP_FORWARD, 1)

        result["reconnections"].append(len(reconnections))
        settings._save_typed()  # pylint: disable=protected-access
        result["reconnections"].append(len(reconnections))
        result["port"] = config.sections["server"]["portrange"][0] - config.defaults["server"]["portrange"][0]

        # A text you were still typing is saved when Digsikah quits
        rows["autoreply"].widget.set_text("Back soon")
        rows["interface"].widget.set_text("eth0")
        settings._save_typed_before_quit()  # pylint: disable=protected-access
        result["typed"] = [config.sections["server"]["autoreply"], config.sections["server"]["interface"],
                           len(reconnections)]

        # One answer for "Check now", also when it's the daily check that brings it, and none when you didn't ask
        num_answers = []
        core.privacy.updates.check = lambda force=False: None

        for is_asked in (False, True, True):
            answers.clear()

            for _index in range(3 if is_asked else 0):
                settings.on_check_updates()

            for _index in range(2):
                events.emit("souldigger-new-version", None, None, False)
                num_answers.append(answers.pop("Updates", None) is not None)

        result["updates"] = num_answers
        restore("connection")
        dialogs.OptionDialog, dialogs.MessageDialog = original_option, original_message
        return result

    def check_tab_order(settings):
        """The list with the order of the tabs, moved with the keyboard."""

        row = next(row for _section_id, row in settings.all_rows if row.kind == "order")

        def get_buttons(widget):
            return [child for child in children(widget) if isinstance(child, (Gtk.Button, Gtk.MenuButton))] + [
                button for child in children(widget) for button in get_buttons(child)]

        def press(index, keyval, state):
            controllers = row.widget.get_row_at_index(index).observe_controllers()
            keys = next(controller for controller in controllers if isinstance(controller, Gtk.EventControllerKey)
                        and GObject.signal_has_handler_pending(
                            controller, GObject.signal_lookup("key-pressed", Gtk.EventControllerKey), 0, False))
            is_used = keys.emit("key-pressed", keyval, 0, state)
            return [is_used, list(row.get_value())]

        alt = Gdk.ModifierType.ALT_MASK
        result = {"buttons": len(get_buttons(row.widget)), "start": list(row.get_value()),
                  "steps": [press(0, Gdk.KEY_Down, alt), press(1, Gdk.KEY_Up, alt), press(0, Gdk.KEY_Up, alt),
                            press(0, Gdk.KEY_Down, Gdk.ModifierType(0))]}
        return result

    def get_card_icons(widget):
        if widget.has_css_class("sd-settings-row-icon"):
            return [widget.get_icon_name()]

        return [icon for child in children(widget) for icon in get_card_icons(child)]

    def measure(page, root):
        column = page.get_child().get_child()  # the viewport's child
        margins = column.child.get_margin_start() + column.child.get_margin_end()
        page_start, page_end = get_ends(page, root)
        result = {"cards": [], "spaces": [], "icons": [], "texts": [],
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
                    results["tab_order"] = check_tab_order(application.sd_settings)
                    results["values"] = check_values(application)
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
