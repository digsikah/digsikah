# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, visits every section, Settings and Help, and writes, as JSON, what a keyboard or a screen reader
finds there: controls without a name, and every stop of Tab, in order, with whether it can be seen. Run by
test_sd_a11y.py; also by hand: python3 sd_a11y_probe.py out.json [args]."""

import json
import os
import sys
import traceback

from types import SimpleNamespace


def main():  # pylint: disable=too-many-statements

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.sddata import ReportErrorDialog  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.sdlegaldialog import ThirdPartyDialog  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.sdwishdialog import WishDialog  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets import sdkeyboard  # pylint: disable=import-outside-toplevel

    results = {}
    named_controls = (Gtk.Switch, Gtk.DropDown, Gtk.SpinButton, Gtk.Entry, Gtk.SearchEntry, Gtk.Scale)
    # What the CSS draws a focus ring around (style_souldigger.css, "Focus de teclat")
    ring_names = {"button", "switch", "checkbutton", "tab", "row", "child", "scale", "text", "entry",
                  "modelbutton", "spinbutton", "textview", "scrolledwindow", "expander-widget"}

    def walk(widget):
        child = widget.get_first_child()

        while child is not None:
            if child.get_mapped():
                yield child
                yield from walk(child)

            child = child.get_next_sibling()

    def where(widget):
        parts = []

        while widget is not None and len(parts) < 5:
            classes = [css_class for css_class in widget.get_css_classes() if css_class.startswith("sd-")]

            if classes:
                parts.append(f"{type(widget).__name__}{classes}")

            widget = widget.get_parent()

        return " < ".join(parts)

    def has_text(widget):
        return any(isinstance(child, Gtk.Label) and child.get_label().strip() for child in walk(widget))

    def has_name(widget):
        return (Gtk.test_accessible_has_property(widget, Gtk.AccessibleProperty.LABEL)
                or Gtk.test_accessible_has_relation(widget, Gtk.AccessibleRelation.LABELLED_BY)
                or bool(widget.get_tooltip_text()))

    def audit(window):
        unnamed = set()

        for root in [window] + [popover for popover in walk(window) if isinstance(popover, Gtk.Popover)]:
            for widget in walk(root):
                parent = widget.get_parent()

                if isinstance(widget, named_controls) and not has_name(widget):
                    unnamed.add(f"{type(widget).__name__} @ {where(widget)}")

                elif (isinstance(widget, (Gtk.Button, Gtk.MenuButton)) and not isinstance(widget, Gtk.CheckButton)
                      and not isinstance(parent, (Gtk.MenuButton, Gtk.SpinButton))
                      and not (widget.get_label() or "").strip() and not has_text(widget)
                      and not has_name(widget)):
                    # GTK's own arrows to scroll a row of tabs have no focus and need no name
                    if widget.get_focusable():
                        unnamed.add(f"{type(widget).__name__} @ {where(widget)}")

        return sorted(unnamed)

    def tab_walk(window):
        window.set_focus(None)
        # As pressing Tab (sdkeyboard skips the scrolled areas with nothing to scroll)
        window._sd_tab_direction = Gtk.DirectionType.TAB_FORWARD  # pylint: disable=protected-access
        window.child_focus(Gtk.DirectionType.TAB_FORWARD)
        while getattr(window, "_sd_pending", None) is not None:
            sdkeyboard.run_pending(window)

        focus = window.get_focus()
        seen = []
        stops = []

        for _ in range(200):
            if focus is None or hash(focus) in seen:
                # Round the window and back to a stop already seen
                break

            seen.append(hash(focus))

            is_ok, rect = focus.compute_bounds(window)
            stops.append({
                "what": f"{type(focus).__name__}({focus.get_css_name()}) @ {where(focus)}",
                "visible": bool(is_ok and rect.get_width() > 1 and rect.get_height() > 1),
                # A notebook with the focus draws it on its current tab
                "ring": (focus.get_css_name() in ring_names or focus.has_css_class("sd-reading-area")
                         or (isinstance(focus, Gtk.Notebook) and focus.get_show_tabs())),
                "classes": sorted(focus.get_css_classes()) + sorted(
                    focus.get_parent().get_css_classes() if focus.get_parent() else [])
            })
            window._sd_tab_direction = Gtk.DirectionType.TAB_FORWARD  # pylint: disable=protected-access
            window._sd_tab_from = focus  # pylint: disable=protected-access
            if not window.child_focus(Gtk.DirectionType.TAB_FORWARD):
                # As GTK does with the Tab key: at the end, round to the start
                window.set_focus(None)
                window.child_focus(Gtk.DirectionType.TAB_FORWARD)

            while getattr(window, "_sd_pending", None) is not None:
                sdkeyboard.run_pending(window)

            focus = window.get_focus()

        window._sd_tab_direction = None  # pylint: disable=protected-access
        # Back at the first stop, it went round the whole window; at any other one, Tab is trapped in a part of it
        trapped_at = stops[-1]["what"] if stops and (focus is None or seen.index(hash(focus)) > 1) else None

        if isinstance(focus, Gtk.ListBoxRow) and not window.is_active():
            # GTK's row only lets go of the focus in the window you're using, and here no window manager says it is
            trapped_at = None

        return stops, trapped_at

    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):  # pylint: disable=too-many-locals
        original_init(self, *args, **kwargs)
        window = self
        chrome = window.sd_chrome
        application = window.application
        users = window.sd_users

        def by_tab(page):
            def show():
                chrome._navigating_by_tab = True  # pylint: disable=protected-access
                window.change_main_page(page)
                chrome._navigating_by_tab = False  # pylint: disable=protected-access
            return show

        def get_tabs(is_compact):
            """The tooltip of each top tab, and whether it has a name of its own"""

            chrome.apply_compact(is_compact)
            return [[button.get_tooltip_text(),
                     Gtk.test_accessible_has_property(button, Gtk.AccessibleProperty.LABEL)]
                    for button in chrome.group_buttons.values()]

        def get_tour_keys():
            """Where Tab goes in the bubble of the guided tour, over the search field, which wants the focus"""

            window.change_main_page(window.search_page)
            application.start_tour()
            tour = application.sd_tour
            tour.on_next()
            names = {tour.close_button: "close", tour.back_button: "back", tour.next_button: "next"}
            keys = []

            for keyval in (Gdk.KEY_Tab, Gdk.KEY_Tab, Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
                tour.on_key_pressed(None, keyval, 0, Gdk.ModifierType.NO_MODIFIER_MASK)
                keys.append(names.get(window.widget.get_focus()))

            tour.finish()
            return keys

        def get_tour_ends():
            """Where the guided tour leaves you: where you were, or in Search if it comes from the welcome"""

            from pynicotine.config import config  # pylint: disable=import-outside-toplevel

            def take(is_first_time=False):

                application.start_tour(is_first_time)
                tour = application.sd_tour
                num_stops = 0

                while tour.visit is not None:
                    num_stops += 1
                    tour.on_next()

                return num_stops

            ends = {}
            by_tab(window.chatrooms_page)()
            application.show_help("privacy")
            back_stack = list(chrome.back_stack)
            ends["stops"] = take()
            ends["returns_to_help"] = application.sd_help.is_visible()
            ends["keeps_back"] = chrome.back_stack == back_stack

            config.sections["souldigger"]["collection_tab"] = False
            ends["stops_without_collection"] = take(is_first_time=True)
            config.sections["souldigger"]["collection_tab"] = True
            ends["first_time"] = window.current_page_id
            ends["first_time_back"] = len(chrome.back_stack)
            return ends

        rooms = SimpleNamespace(
            rooms=[SimpleNamespace(name=name, num_users=num_users)
                   for name, num_users in (("Electronic", 120), ("Jazz", 40), ("Catalunya", 12))],
            rooms_owner=[], rooms_member=[])
        steps = [
            ("transfers", by_tab(window.downloads_page)),
            ("help", lambda: application.show_help("privacy")),
            ("search", by_tab(window.search_page)),
            ("users", by_tab(window.userbrowse_page)),
            ("discover", users.show_discover),
            ("person", lambda: users.show_user("someone")),
            ("myshares", by_tab(window.myshares_ui.page)),
            ("chat", by_tab(window.private_page)),
            ("chat-person", lambda: window.privatechat.show_user("someone")),
            ("folders", lambda: window.userbrowse.sd_open_person("someone", "folders")),
            ("rooms", by_tab(window.chatrooms_page)),
            ("rooms-find", lambda: chrome.chat_sidebar.on_room_list(rooms)),
            ("own-profile", lambda: users.show_own_profile("profile")),
            ("own-statistics", lambda: users.show_own_profile("stats")),
            ("report-error", lambda: open_dialog(ReportErrorDialog(application))),
            ("new-wish", lambda: open_dialog(WishDialog(window))),
            ("licenses", lambda: open_dialog(ThirdPartyDialog(application))),
            ("settings", lambda: (application.on_preferences(), application.sd_settings.show_section("general")))
        ]
        state = {"index": 0, "dialog": None}

        def open_dialog(dialog):
            state["dialog"] = dialog
            dialog.present()

        def step():
            index = state["index"]

            try:
                if index > 0:
                    name = steps[index - 1][0]
                    dialog, state["dialog"] = state["dialog"], None
                    widget = window.widget if dialog is None else dialog.widget
                    stops, trapped_at = tab_walk(widget)
                    results[name] = {"unnamed": audit(widget), "tab": stops, "trapped_at": trapped_at}

                    if dialog is not None:
                        dialog.close()

                    if name == "search":
                        results[name].update({"compact_tabs": get_tabs(True), "wide_tabs": get_tabs(False)})

                if index >= len(steps):
                    results["tour"] = {"unnamed": [], "tab": [], "trapped_at": None, "keys": get_tour_keys(),
                                       "ends": get_tour_ends()}

                    with open(output_path, "w", encoding="utf-8") as file_handle:
                        json.dump(results, file_handle)
                    os._exit(0)  # pylint: disable=protected-access

                steps[index][1]()

            except Exception:  # pylint: disable=broad-except
                results["error"] = traceback.format_exc()

                with open(output_path, "w", encoding="utf-8") as file_handle:
                    json.dump(results, file_handle)
                os._exit(1)  # pylint: disable=protected-access

            state["index"] += 1
            return True

        GLib.timeout_add(1200, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
