# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah with a few past searches and types the beginning of one of them, in the search field and in the
others with suggestions. Writes, as JSON, what each field holds, what its list offers and what was searched. Run by
test_sd_suggestions.py; also useful by hand: python3 sd_suggestions_probe.py out.json [args]."""

import json
import os
import sys

from types import SimpleNamespace


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": [], "searched": [], "fields": {}, "fields_after_down": {}}
    original_init = mainwindow.MainWindow.__init__

    def type_letter(combobox, letter):

        position = combobox.entry.get_position()
        combobox.entry.get_buffer().insert_text(position, letter, -1)
        combobox.entry.set_position(position + 1)

    def type_text(combobox, text):
        """One letter at a time where the cursor is, as the keyboard does."""

        entry = combobox.entry
        entry.grab_focus()
        entry.set_text("")

        for letter in text:
            type_letter(combobox, letter)

    def get_state(combobox):

        # pylint: disable=protected-access
        is_open = combobox._popover.get_visible()
        model = combobox._list_view.get_model()

        return {
            "text": combobox.entry.get_text(),
            "open": is_open,
            "offered": [model.get_item(i).get_string() for i in range(model.get_n_items())] if is_open else []
        }

    def steps(window):

        from pynicotine.config import config  # pylint: disable=import-outside-toplevel
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        search = window.search
        field = search.search_combobox
        search_class = type(core.search)  # the object itself has slots
        original_do_search = search_class.do_search

        def do_search(self, text, *args, **kwargs):
            results["searched"].append(text)
            return original_do_search(self, text, *args, **kwargs)

        search_class.do_search = do_search
        window.change_main_page(window.search_page)
        yield 500

        # One past search matches
        type_text(field, "daft")
        yield 600
        results["one_match"] = get_state(field)

        # Several do, with a common beginning
        type_text(field, "chin")
        yield 600
        results["several_matches"] = get_state(field)

        # The arrows show each search in the field, and going back up brings the typed text back
        # pylint: disable=protected-access
        results["marked_on_open"] = not field._list_view.get_model().get_selection().is_empty()
        field._on_entry_arrow_key_accelerator(field.entry, None, "down")
        yield 200
        results["after_down"] = get_state(field)["text"]
        field._on_entry_arrow_key_accelerator(field.entry, None, "up")
        yield 200
        results["after_up"] = get_state(field)

        # After the arrows, the keyboard is still in the field: typing goes on from the suggestion
        field._on_entry_arrow_key_accelerator(field.entry, None, "down")
        yield 200
        results["focus_after_down"] = window.widget.get_focus().is_ancestor(field.entry)
        type_letter(field, "x")
        yield 600
        results["typed_after_down"] = field.entry.get_text()

        # Enter, with the list open
        type_text(field, "chin")
        yield 600
        field.entry.emit("activate")
        yield 800
        results["after_enter"] = get_state(field)

        # Enter before the list has had time to open
        type_text(field, "chi")
        field.entry.emit("activate")
        yield 800
        results["after_quick_enter"] = get_state(field)

        # A search picked in the list
        type_text(field, "chinese man r")
        yield 600
        field._on_entry_arrow_key_accelerator(field.entry, None, "down")
        yield 200
        field._list_view.emit("activate", 0)
        yield 800
        results["after_picking"] = get_state(field)

        # The arrows without a list leave the text alone, and symbols stay as typed
        type_text(field, "AC/DC")
        yield 400
        field._on_entry_arrow_key_accelerator(field.entry, None, "down")
        results["down_without_list"] = field.entry.get_text()
        field.entry.emit("activate")
        yield 800
        results["with_symbols"] = {
            "field": field.entry.get_text(),
            "tab": [page.text for page in search.pages.values() if page.container is search.get_current_page()],
            "transmitted": list(core.search.searches.values())[-1].term_transmitted}

        # The same search again, in the same tab
        type_text(field, "AC/DC")
        field.entry.emit("activate")
        yield 800
        results["repeated"] = {"field": field.entry.get_text(), "tabs": [page.text for page in search.pages.values()],
                               "history": config.sections["searches"]["history"][:2]}

        # The recent ones, under the field before typing. An open tab isn't in them
        recent = search.sd_recent_flyout

        def get_recent():
            return [row.sd_term for row in recent.list] if recent.is_open() else None

        def press(key):
            recent.on_key_pressed(None, getattr(Gdk, f"KEY_{key}"), 0, Gdk.ModifierType.NO_MODIFIER_MASK)

        config.sections["searches"]["history"][:] = [
            "AC/DC", "one two three four", "one two three", "tuesday", "Tues-day", "TUESDAY!", "nina"]
        field.entry.grab_focus()
        recent.open()
        yield 300
        results["recent"] = get_recent()
        press("Down")
        press("Down")
        results["recent_marked"] = field.entry.get_text()
        press("Delete")
        yield 300
        results["recent_after_delete"] = [get_recent(), field.entry.get_text(), list(
            config.sections["searches"]["history"])]
        press("Escape")
        yield 300
        results["recent_after_escape"] = get_recent()
        field.entry.set_text("")
        yield 300
        results["recent_when_emptied"] = get_recent()
        type_letter(field, "n")
        yield 600
        results["recent_while_typing"] = get_recent()
        field.entry.set_text("")
        yield 300
        press("Down")
        field.entry.emit("activate")
        yield 800
        results["recent_searched"] = [results["searched"].pop(), get_recent()]

        # Back in the field for another search while the results of the last one arrive
        page = search.sd_filters_tab
        field.entry.grab_focus()
        recent.open()
        yield 300
        search._sd_focus_search_idle(page)  # pylint: disable=protected-access
        page._sd_focus_first_results()  # pylint: disable=protected-access
        yield 300
        results["recent_when_results_come"] = [recent.is_open(), recent.field_list.contains_focus()]
        recent.on_clear()
        results["recent_after_clear"] = [list(config.sections["searches"]["history"]), recent.open()]

        # A click in the field opens the list with the release, not in the middle of the click
        def release(event_type):
            event = SimpleNamespace(get_event_type=lambda: event_type)
            search._sd_on_field_event(SimpleNamespace(get_current_event=lambda: event))

        config.sections["searches"]["history"][:] = ["nina", "tuesday"]
        field.entry.grab_focus()
        search._sd_on_field_pressed(None, 1, field.entry.get_width() / 2, 5)
        release(Gdk.EventType.MOTION_NOTIFY)
        yield 300
        results["recent_while_pressed"] = recent.is_open()
        release(Gdk.EventType.BUTTON_RELEASE)
        yield 300
        results["recent_after_release"] = recent.is_open()
        recent.close()
        release(Gdk.EventType.BUTTON_RELEASE)
        yield 300
        results["recent_after_another_release"] = recent.is_open()
        search._sd_on_field_pressed(None, 1, 20, field.entry.get_height() + 40)
        release(Gdk.EventType.BUTTON_RELEASE)
        yield 300
        results["recent_after_click_on_list"] = recent.is_open()

        # The other fields that share the widget
        window.search.user_search_combobox.set_visible(True)

        for name, combobox in (
            ("user_search", search.user_search_combobox),
            ("user_browse", window.userbrowse.userbrowse_combobox),
            ("user_info", window.userinfo.userinfo_combobox),
            ("private_chat", window.privatechat.username_combobox),
            ("join_room", window.chatrooms.join_room_combobox)
        ):
            combobox.append("vinil_bcn")
            type_text(combobox, "nobody")
            combobox._on_entry_arrow_key_accelerator(combobox.entry, None, "down")
            results["fields_after_down"][name] = combobox.entry.get_text()
            type_text(combobox, "vin")
            results["fields"][name] = combobox.entry.get_text()
            combobox.entry.set_text("")

        yield 300

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        generator = steps(self)

        def advance():
            try:
                GLib.timeout_add(next(generator), advance)
                return False
            except StopIteration:
                pass
            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(2500, advance)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
