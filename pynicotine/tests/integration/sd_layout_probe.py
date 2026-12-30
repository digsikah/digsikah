# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, visits every section and writes, as JSON, where the big boxes of each one start and end. Run by
test_sd_layout.py; also useful by hand: python3 sd_layout_probe.py out.json [args]."""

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
    from pynicotine.config import config  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    box_classes = {"sd-card", "card", "sd-list-card", "sd-chat-card", "sd-empty-card", "sd-home-page",
                   "sd-segmented", "sd-selector-bar", "sd-wishes-bar"}
    # ★ Wishes, at the end of Search's first row, is a control of the row, not a box of the page
    row_classes = {"sd-segmented", "sd-selector-bar", "sd-wishes-bar"}
    row_types = (Gtk.Button, Gtk.Entry, Gtk.SearchEntry, Gtk.MenuButton, Gtk.ColumnView, Gtk.DropDown)
    title_classes = {"sd-settings-title", "sd-wizard-title", "sd-person-title", "sd-person-crumb"}
    results = {}

    def bounds(widget, root):
        is_ok, rect = widget.compute_bounds(root)

        if not is_ok:
            return None

        left, top = rect.get_x(), rect.get_y()
        right, bottom = left + rect.get_width(), top + rect.get_height()

        # A row that doesn't fit is cut at the end (sdlayout.shrinkable): what is cut isn't on screen
        ancestor = widget.get_parent()

        while ancestor is not None and ancestor is not root:
            if isinstance(ancestor, Gtk.ScrolledWindow):
                is_clip_ok, clip = ancestor.compute_bounds(root)

                if is_clip_ok and ancestor.get_policy()[0] == Gtk.PolicyType.EXTERNAL:
                    right = min(right, clip.get_x() + clip.get_width())

                    if right - left <= 0:
                        return None

                if is_clip_ok:
                    # What is scrolled out of sight isn't on screen either: in a short window (1366×768 at
                    # 175 %, or 150 %) the home of Search scrolls inside its box, and the buttons further
                    # down are under the status bar, but hidden
                    top = max(top, clip.get_y())
                    bottom = min(bottom, clip.get_y() + clip.get_height())

                    if bottom - top <= 0:
                        return None

            ancestor = ancestor.get_parent()

        return (left, top, right, bottom)

    def walk(widget):
        child = widget.get_first_child()

        while child is not None:
            # A flyout (as Wishes in a small window) floats over the window, in a surface of its own: it isn't
            # part of the page's layout
            if child.get_mapped() and not isinstance(child, Gtk.Popover):
                yield child
                yield from walk(child)

            child = child.get_next_sibling()

    def measure(window):
        edges = []
        boxes = []
        owners = {}

        for widget in walk(window.notebook.widget):
            if not (box_classes & set(widget.get_css_classes()) or isinstance(widget, row_types)):
                continue

            rect = bounds(widget, window.widget)

            # Not the arrows of a row of tabs and other tiny bits
            if rect and rect[2] - rect[0] > 20 and rect[3] - rect[1] > 20:
                edges.append(rect)
                owners[rect] = widget

                if box_classes & set(widget.get_css_classes()) and not row_classes & set(widget.get_css_classes()):
                    boxes.append(rect)

        # The big boxes that aren't inside another one, and the space between neighbours
        outer = [box for box in boxes if not any(
            other != box and other[0] <= box[0] and other[1] <= box[1] and other[2] >= box[2]
            and other[3] >= box[3] for other in boxes)]
        gaps = []

        for box in outer:
            # Only the nearest neighbour on the right and below: with three boxes in a row (the Chat with its
            # list, the conversation and the user's card), the first and the third aren't neighbours
            right = [other[0] - box[2] for other in outer
                     if other[0] >= box[2] and other[1] < box[3] and other[3] > box[1]]
            below = [other[1] - box[3] for other in outer
                     if other[1] >= box[3] and other[0] < box[2] and other[2] > box[0]]
            gaps.extend(min(spaces) for spaces in (right, below) if spaces)

        notebook = bounds(window.notebook.widget, window.widget)
        tab_row = status_bar = logo = first_tab = None

        for widget in walk(window.widget):
            classes = widget.get_css_classes()

            if "sd-titlebar-back" in classes and logo is None and widget.get_mapped():
                # The ← is always there, before the logo: its icon starts the line
                logo = bounds(widget.get_first_child() or widget, window.widget)

            elif "sd-logo" in classes and logo is None:
                logo = bounds(widget, window.widget)

            elif "sd-first-maintab" in classes and first_tab is None and widget.get_mapped():
                # Where its icon starts, not its click area
                first_tab = bounds(widget.get_first_child(), window.widget)

            if "sd-tabrow" in classes and tab_row is None:
                tab_row = bounds(widget, window.widget)

            elif "sd-statusbar" in classes and status_bar is None:
                status_bar = bounds(widget, window.widget)

        def chain(rect):
            # What sets the air on that side: each parent up to the notebook, with its margins
            widget = owners[rect]
            links = []

            while widget is not None and widget is not window.notebook.widget.get_parent():
                links.append(f"{type(widget).__name__}{sorted(widget.get_css_classes())}"
                             f" m={widget.get_margin_start()},{widget.get_margin_end()},{widget.get_margin_top()}"
                             f",{widget.get_margin_bottom()}")
                widget = widget.get_parent()

            return links

        # Every button with only an icon has a name (its tooltip), for keyboards and screen readers
        unnamed = []

        for widget in walk(window.widget):
            if (isinstance(widget, (Gtk.Button, Gtk.MenuButton)) and widget.get_icon_name()
                    and not widget.get_label() and not widget.get_tooltip_text()
                    and not isinstance(widget.get_parent(), Gtk.MenuButton)
                    # GTK's own arrows to scroll a row of tabs
                    and widget.get_icon_name() not in {"pan-start-symbolic", "pan-end-symbolic"}):
                unnamed.append(widget.get_icon_name())

        # The tabs inside a section go in the first row of the page, outside every card, at the left edge (like
        # Downloads | Uploads in Transfers)
        selector_bars = []

        for widget in walk(window.notebook.widget):
            if not widget.has_css_class("sd-selector-bar") or not widget.get_mapped():
                continue

            if widget.has_css_class("sd-card-tabs"):
                # The lists of the card beside a conversation (their folders, the people in the room), not the views of
                # the section
                continue

            ancestor = widget.get_parent()
            in_card = False
            in_tab_row = False

            while ancestor is not None and ancestor is not window.notebook.widget:
                if {"sd-card", "sd-chat-card"} & set(ancestor.get_css_classes()):
                    in_card = True

                # In Users, the views of the open tab go at the end of the row of tabs
                if ancestor.get_css_name() == "header" and isinstance(ancestor.get_parent(), Gtk.Notebook):
                    in_tab_row = True

                ancestor = ancestor.get_parent()

            rect = bounds(widget, window.widget)
            before = next((button for button in walk(window.notebook.widget)
                           if button.has_css_class("sd-narrow-back") and button.get_mapped()), None)

            if rect and before is not None:
                # In a narrow window, ← back to the list starts the row, at the edge, before the tabs
                rect = bounds(before, window.widget)

            if rect:
                selector_bars.append({"x": rect[0], "in_card": in_card, "in_tab_row": in_tab_row})

        # While you're not connected, a strip at the top of every section, above the first row
        banner = next((bounds(widget, window.widget) for widget in walk(window.widget)
                       if widget.has_css_class("sd-offline-banner")), None)

        # Where the section's main box starts. Notices, filters and titles go inside it or in the first row, so this
        # line is the same in every section
        box_top = None

        for widget in walk(window.notebook.widget):
            classes = set(widget.get_css_classes())

            if not ((box_classes | {"card"}) & classes) or row_classes & classes:
                continue

            rect = bounds(widget, window.widget)

            if rect and rect[2] - rect[0] > 20 and rect[3] - rect[1] > 20:
                box_top = rect[1] if box_top is None else min(box_top, rect[1])

        # Every box header is 48 px; its line is the pixel under them, at the same height in every box
        header_lines = []

        for widget in walk(window.notebook.widget):
            classes = set(widget.get_css_classes())

            if not {"sd-header-line", "sd-chat-header", "sd-breadcrumb-bar"} & classes:
                continue

            rect = bounds(widget, window.widget)
            ancestor = widget.get_parent()

            while ancestor is not None and not (box_classes - row_classes) & set(ancestor.get_css_classes()):
                ancestor = ancestor.get_parent()

            box = bounds(ancestor, window.widget) if ancestor is not None else None

            if rect and box:
                line_y = rect[1] if "sd-header-line" in classes else rect[3] - 1
                header_lines.append({"what": sorted(classes), "y": line_y - box[1]})

        leftmost = min(edges, key=lambda edge: edge[0])
        topmost = min(edges, key=lambda edge: edge[1])

        return {
            "left_chain": chain(leftmost), "top_chain": chain(topmost),
            "logo": logo, "first_tab": first_tab, "unnamed": sorted(set(unnamed)),
            "selector_bars": selector_bars, "offline_banner": banner,
            # How narrow the window can be made on this page (Snap, half a screen)
            "min_width": window.notebook.get_current_page().measure(Gtk.Orientation.HORIZONTAL, -1)[0]
            if window.notebook.get_current_page() is not None else 0,
            "fractional": sorted({value for edge in edges for value in edge if value != int(value)}),
            "header_lines": header_lines, "tab_row": tab_row, "status_bar": status_bar, "box_top": box_top,
            "gaps": sorted(set(gaps)),
            "window": [window.widget.get_width(), window.widget.get_height()],
            "notebook": notebook,
            "left": min(edge[0] for edge in edges), "right": max(edge[2] for edge in edges),
            "top": min(edge[1] for edge in edges), "bottom": max(edge[3] for edge in edges)
        }

    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        pages = [("transfers", self.downloads_page), ("uploads", self.uploads_page),
                 ("chat", self.private_page),
                 # With a conversation open, its header beside the list's
                 ("chat-person", self.private_page, lambda: self.privatechat.show_user("someone")),
                 ("rooms", self.chatrooms_page), ("search", self.search_page),
                 ("users", self.userlist_page), ("browse", self.userbrowse_page),
                 ("myshares", self.myshares_ui.page),
                 # The views with a list on the left and a box on the right, like the others
                 ("discover", self.userbrowse_page,
                  self.sd_users.show_discover),
                 # With every notice that can show between the first row and the box
                 ("transfers-notices", self.downloads_page, lambda: [
                     banner.set_visible(True) for banner in (self.downloads.own_minimum_banner,
                                                             self.downloads.stuck_banner) if banner is not None]),
                 ("wishes", self.search_page, self.search.show_wishes),
                 ("myshares-health", self.myshares_ui.page, lambda: self.myshares.health_banner.set_visible(True)),
                 # A user in the pane on the right, and everything with a lock in one list
                 ("access", self.myshares_ui.page, lambda: self.myshares.show_access(("person", "someone"))),
                 ("myshares-locked", self.myshares_ui.page, lambda: self.myshares.set_locked_only(True)),
                 ("banned", self.userbrowse_page,
                  self.sd_users.on_show_banned)]
        # The same sections with the small player, which is then the last box
        with_player = {"transfers", "chat", "users", "search", "myshares"}
        num_without_player = len(pages)
        pages += [(f"{page[0]}-player", *page[1:]) for page in pages if page[0] in with_player]
        # And the pages that cover the sections, which have neither tabs nor status bar

        def show_own(page_id):
            return lambda: self.sd_users.show_own_profile(page_id)

        def show_untabbed_collection():
            # With its tab hidden, it's one more page of your profile
            config.sections["souldigger"]["collection_tab"] = False
            self.sd_chrome.update_tab_order()
            self.sd_users.show_own_profile("collection")

        covers = [("settings-player", self.application.on_preferences),
                  ("help-player", self.application.show_help),
                  ("own-profile-player", self.sd_users.show_own_profile),
                  *((f"own-{page_id}-player", show_own(page_id))
                    for page_id in ("edit", "history", "stats")),
                  ("activity-player", self.sd_chrome.bell.show_page),
                  ("own-collection-player", show_untabbed_collection)]
        state = {"index": 0, "cover": 0}
        section_names = []

        def measure_title():
            # The title of the page (28 px), and what is first under it
            page = self.sd_chrome.content_stack.get_visible_child()
            titles = [rect for widget in walk(page) if isinstance(widget, Gtk.Label)
                      and title_classes & {*widget.get_css_classes(), *widget.get_parent().get_css_classes()}
                      and (rect := bounds(widget, self.widget))]
            title = min(titles, key=lambda rect: rect[1])
            under = [rect for widget in walk(page)
                     if (box_classes | {"sd-settings-card", "sd-wizard-note"}) & set(widget.get_css_classes())
                     or isinstance(widget, (*row_types, Gtk.Label))
                     if (rect := bounds(widget, self.widget))
                     and rect[1] >= title[3] - 1 and rect[0] < title[2] and rect[2] > title[0]]
            return title, min(under, key=lambda rect: rect[1]) if under else None

        def measure_player():
            player_bar = self.sd_player.player_bar
            stack = self.sd_chrome.content_stack
            return {"player": bounds(player_bar, self.widget), "page": bounds(stack, self.widget) if stack else None,
                    "window": [self.widget.get_width(), self.widget.get_height()]}

        def cover_step():
            index = state["cover"]

            if index > 0:
                result = results.setdefault("covers", {})[covers[index - 1][0]] = measure_player()
                result["title"], result["under_title"] = measure_title()

            if index >= len(covers):
                GLib.timeout_add(1200, section_step)
                return False

            covers[index][1]()
            state["cover"] += 1
            return True

        def measure_bars():
            return {"tab_row": bounds(self.sd_chrome.tab_row, self.widget),
                    "status_bar": bounds(self.sd_chrome.status_bar, self.widget),
                    "player": bounds(self.sd_player.player_bar, self.widget),
                    "active": self.sd_chrome.active_group_id}

        def section_step():
            # Your collection from its tab: the bars of the window don't move when you go in or out
            name = ("before", "collection", "after")[len(section_names)]

            if not section_names:
                config.sections["souldigger"]["collection_tab"] = True
                self.sd_chrome.update_tab_order()

            if not state.get("is_moved"):
                if name == "collection":
                    self.sd_chrome.show_collection()
                else:
                    self.sd_chrome.hide_settings()
                    self.sd_chrome.select_group_num(1)

                state["is_moved"] = True
                return True

            state["is_moved"] = False
            section_names.append(name)
            results.setdefault("covers", {}).setdefault("section", {})[name] = measure_bars()

            if name == "after":
                with open(output_path, "w", encoding="utf-8") as file_handle:
                    json.dump(results, file_handle)
                os._exit(0)  # pylint: disable=protected-access

            return True

        def step():
            index = state["index"]

            if index > 0:
                results[pages[index - 1][0]] = measure(self)

                if index > num_without_player:
                    results[pages[index - 1][0]].update(measure_player())

            if index == num_without_player:
                self.sd_player._set_bar_visible(True)  # pylint: disable=protected-access
                self.sd_player.play_button.set_tooltip_text("Play")  # it gets it when a song is opened

            if index >= len(pages):
                GLib.timeout_add(1200, cover_step)
                return False

            # Like choosing the section in the tab bar: nothing to go back to, so no ← before the logo
            self.sd_chrome._navigating_by_tab = True  # pylint: disable=protected-access
            self.change_main_page(pages[index][1])
            self.sd_chrome._navigating_by_tab = False  # pylint: disable=protected-access

            if len(pages[index]) > 2:
                pages[index][2]()

            state["index"] += 1
            return True

        GLib.timeout_add(1200, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
