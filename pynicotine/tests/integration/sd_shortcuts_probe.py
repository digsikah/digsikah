# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and presses, on each page, every keyboard shortcut of what's on screen, then those of the window on
the start page of each section. Writes the errors and the shortcuts pressed, as JSON. Run by test_sd_shortcuts.py;
also useful by hand: python3 sd_shortcuts_probe.py out.json [args]."""

import json
import os
import sys
import traceback


def main():

    output_path = sys.argv[1]
    sys.argv = ["digsikah"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": [], "pressed": {}, "starts": {}, "areas": {}}
    original_init = mainwindow.MainWindow.__init__

    def write_results():
        with open(output_path, "w", encoding="utf-8") as file_handle:
            json.dump(results, file_handle)
        os._exit(0)  # pylint: disable=protected-access

    def excepthook(*args):
        results["errors"].append("".join(traceback.format_exception(*args)))

    def get_shortcuts(widget):
        """[(widget, shortcut)], the ones of Digsikah (widgets/accelerator.py) in what's on screen."""

        found = []

        if not widget.get_mapped():
            return found

        for shortcut in list(getattr(widget, "shortcut_controller", None) or ()):
            found.append((widget, shortcut))

        child = widget.get_first_child()

        while child is not None:
            found += get_shortcuts(child)
            child = child.get_next_sibling()

        return found

    def steps(window):

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import JoinRoom  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFileListResponse  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import UserStats  # pylint: disable=import-outside-toplevel

        def close_dialogs():
            for toplevel in Gtk.Window.list_toplevels():
                if toplevel is not window.widget and toplevel.get_mapped():
                    toplevel.close()

        def press(widget, shortcut):

            results["pressed"].setdefault(name, []).append(shortcut.get_trigger().to_string())
            shortcut.get_action().activate(Gtk.ShortcutActionFlags.EXCLUSIVE, widget, None)
            close_dialogs()

        def show_folders():
            core.userbrowse.browse_user("anna")
            message = SharedFileListResponse(public_folders=[
                ("Music\\Low", [SharedFile(1, "one.flac", 30000000, None, FileAttributes(length=200))])
            ], private_folders=[])
            message.username = "anna"
            events.emit("shared-file-list-response", message)

        def show_room():
            events.emit("join-room", JoinRoom("Jazz", users=[UserStats(username="anna", status=2)]))
            core.chatrooms.show_room("Jazz")

        def show_search():
            window.change_main_page(window.search_page)
            core.search.do_search("blue", "global")

        pages = {
            "search start": lambda: window.change_main_page(window.search_page),
            "search": show_search,
            "downloads": lambda: window.change_main_page(window.downloads_page),
            "uploads": lambda: window.change_main_page(window.uploads_page),
            "shares": lambda: window.change_main_page(window.myshares_ui.page),
            "folders": show_folders,
            "chat": lambda: core.privatechat.show_user("anna"),
            "room": show_room
        }

        for name, show in pages.items():
            show()
            yield

            for widget, shortcut in get_shortcuts(window.widget):
                if not widget.get_mapped():
                    # The one before went to another page
                    show()
                    yield

                if widget.get_mapped():
                    press(widget, shortcut)

            yield

        # The tools of GTK for developers, which have keys of their own in every window
        windows = set(Gtk.Window.list_toplevels())
        window.widget.emit("enable-debugging", False)
        yield
        results["inspector"] = [
            toplevel.get_title() for toplevel in Gtk.Window.list_toplevels() if toplevel not in windows]

        # The ones of the window, on the pages a section starts with: the empty Search, and Users without anyone open
        core.search.remove_all_searches()
        core.userbrowse.remove_all_users()
        yield

        for name, page in (("search", window.search_page), ("users", window.userbrowse_page)):
            window.change_main_page(page)
            yield
            tab = window.tabs[window.current_page_id]
            results["starts"][name] = tab.get_current_page() is not None
            tab.toolbar_start_content.child_focus(Gtk.DirectionType.TAB_FORWARD)

            for action_name in ("change-focus-view", "close-tab"):
                window.lookup_action(action_name).activate()
                yield

        # Opening Settings again leaves the focus where it was, not one control further each time
        focus = []

        for _number in range(3):
            window.application.on_preferences()
            yield
            focus.append(window.widget.get_focus())
            window.sd_chrome.hide_settings()
            yield

        results["reopened"] = [widget is not None and widget is focus[0] for widget in focus]

        # Under Settings, the searches aren't on the screen: Ctrl+W leaves them alone
        show_search()
        yield
        results["covered"] = [len(core.search.searches)]
        window.application.on_preferences()
        yield
        window.lookup_action("close-tab").activate()
        yield
        results["covered"].append(len(core.search.searches))
        window.change_main_page(window.search_page)
        window.sd_chrome.hide_settings()
        yield
        window.lookup_action("close-tab").activate()
        yield
        results["covered"].append(len(core.search.searches))

        # F6 goes round the areas of a page, and never stops at one with nothing to do
        for name, page in (("search", window.search_page), ("uploads", window.uploads_page),
                           ("chat", window.private_page), ("shares", window.myshares_ui.page)):
            window.change_main_page(page)
            window.widget.set_focus(None)
            yield
            # pylint: disable-next=protected-access
            areas = window._get_focus_areas(window.tabs[window.current_page_id].page)
            visited = results["areas"][name] = []

            for _number in range(3):
                window.lookup_action("change-focus-view").activate()
                yield
                focus = window.widget.get_focus()
                is_needless = isinstance(focus, (Gtk.ScrolledWindow, Gtk.Label))
                visited.append(None if focus is None or is_needless else next(
                    (index for index, area in enumerate(areas) if focus.is_ancestor(area)), None))

        label = Gtk.Label(label="Someone", selectable=True)
        toplevel = Gtk.Window(child=label)
        toplevel.present()
        yield
        label.grab_focus()
        results["selected"] = label.get_selection_bounds()[0]
        toplevel.destroy()

    def init(window, *args, **kwargs):

        original_init(window, *args, **kwargs)
        # After the one of the application, that closes it
        sys.excepthook = excepthook
        iterator = steps(window)

        def advance():

            try:
                next(iterator)
            except StopIteration:
                write_results()
            except Exception:  # pylint: disable=broad-except
                results["errors"].append(traceback.format_exc())
                write_results()

            GLib.timeout_add(250, advance)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(2500, advance)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
