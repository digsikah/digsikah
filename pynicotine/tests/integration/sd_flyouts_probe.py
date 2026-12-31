# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah with two searches open, and opens and closes every flyout and menu of the main window three times:
some of them only failed when opened again. Also searches from the field and checks where the cursor goes. Writes, as
JSON, the errors and what it saw. Run by test_sd_flyouts.py; also useful by hand:
python3 sd_flyouts_probe.py out.json [args]."""

import json
import os
import sys
import traceback
import types


TIMES = 3


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": [], "opened": {}, "gaps": {}, "filters": [], "menus": 0, "focus": {},
               "submenu": {}, "groups": [], "person_menu": [], "unreadable": [], "texts": 0, "sizes": {},
               "country_widths": [], "margins": {}, "escape": {}}
    is_dark = True
    original_init = mainwindow.MainWindow.__init__

    def write_results():
        with open(output_path, "w", encoding="utf-8") as file_handle:
            json.dump(results, file_handle)
        os._exit(0)  # pylint: disable=protected-access

    def find_menu_buttons(widget):

        child = widget.get_first_child()

        while child is not None:
            if isinstance(child, Gtk.MenuButton) and child.get_mapped() and child.get_sensitive():
                yield child
            else:
                yield from find_menu_buttons(child)

            child = child.get_next_sibling()

    def find_widgets(widget, css_name):

        child = widget.get_first_child()

        while child is not None:
            if child.get_css_name() == css_name:
                yield child

            yield from find_widgets(child, css_name)
            child = child.get_next_sibling()

    def get_luminance(red, green, blue):
        return sum(weight * (value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4)
                   for weight, value in ((0.2126, red), (0.7152, green), (0.0722, blue)))

    def get_pixels(widget):

        paintable = Gtk.WidgetPaintable(widget=widget)
        snapshot = Gtk.Snapshot()
        paintable.snapshot(snapshot, paintable.get_intrinsic_width(), paintable.get_intrinsic_height())
        texture = widget.get_native().get_renderer().render_texture(snapshot.to_node(), None)
        pixels, _stride = Gdk.TextureDownloader.new(texture).download_bytes()

        return pixels.get_data()

    def get_margin_opacity(popover):
        """Of the corner of the popover's window, outside its box: the margin for the shadow, 0 when see-through."""

        return get_pixels(popover)[3]

    def check_texts(place, popover):
        """Every text of an open flyout or menu against its background: 4.5:1, as in WCAG. Those on a colour of their
        own (a badge, a button with the accent) and the disabled ones don't count."""

        base = (44 if is_dark else 249) / 255  # --sd-fly
        behind = get_luminance(base, base, base)
        sizes = set()

        for label in find_widgets(popover, "label"):
            if not label.get_mapped() or not label.get_label() or not label.is_sensitive():
                continue

            widget, on_colour = label, False

            while widget is not popover:
                on_colour = on_colour or any(
                    widget.has_css_class(name) for name in ("sd-badge", "suggested-action", "sd-avatar"))
                widget = widget.get_parent()

            if on_colour:
                continue

            colour = label.get_color()
            red, green, blue = (value * colour.alpha + base * (1 - colour.alpha)
                                for value in (colour.red, colour.green, colour.blue))
            text = get_luminance(red, green, blue)
            contrast = (max(text, behind) + 0.05) / (min(text, behind) + 0.05)
            results["texts"] += 1
            sizes.add(round(label.get_pango_context().get_font_description().get_size() / 1024))

            if contrast < 4.45:  # Links with the default accent are at 4.48
                results["unreadable"].append([place, "dark" if is_dark else "light", label.get_label(),
                                              round(contrast, 1)])

        return sizes

    def get_screen_rect(widget):
        """Left, top, right and bottom of a widget on the screen, whatever window it's in."""

        native = widget.get_native()
        surface = native.get_surface()
        transform = native.get_surface_transform()
        _success, bounds = widget.compute_bounds(native)
        left, top = bounds.get_x() + transform.x, bounds.get_y() + transform.y

        while surface is not None and hasattr(surface, "get_position_x"):
            left += surface.get_position_x()
            top += surface.get_position_y()
            surface = surface.get_parent()

        return left, top, left + bounds.get_width(), top + bounds.get_height()

    def find_popover_menus(widget):

        child = widget.get_first_child()

        while child is not None:
            if isinstance(child, Gtk.PopoverMenu):
                yield child

            child = child.get_next_sibling()

    def steps(window):

        nonlocal is_dark

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.dialogs import EntryDialog  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sddropdown import create_dropdown  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.popupmenu import PopupMenu  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel

        from pynicotine.gtkgui.widgets.popupmenu import popup_person_menu  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.theme import set_dark_mode  # pylint: disable=import-outside-toplevel

        searches = window.search
        entry = window.search_entry

        def is_in(widget):
            focus = window.widget.get_focus()
            return focus is not None and (focus is widget or focus.is_ancestor(widget))

        def answer(page):
            files = [SharedFile(1, f"@@a\\Papa Gumbo\\{number:02d}.flac", 30_000_000 + number, None,
                                FileAttributes(length=200, sample_rate=44100, bit_depth=16)) for number in range(1, 9)]
            page.file_search_response(types.SimpleNamespace(
                username="first", token=page.token, slot_available=True, upload_speed=500000, num_queued_uploads=0,
                public_files=files, private_files=[], addr=types.SimpleNamespace(ip="1.2.3.4"), unknown=None))

        def search(text):
            entry.grab_focus()
            entry.set_text(text)
            entry.emit("activate")
            return searches.pages

        def get_open_page():
            return next(page for page in searches.pages.values() if page.container is searches.get_current_page())

        window.change_main_page(window.search_page)
        yield

        search("papa gumbo")
        yield

        for _attempt in range(10):
            # With the computer busy, the new tab can take more than one step to open
            if not is_in(entry):
                break

            yield

        first = get_open_page()
        results["focus"]["field after searching"] = is_in(entry)
        answer(first)
        yield

        for _attempt in range(10):
            if is_in(first.tree_view.widget):
                break

            yield

        results["focus"]["list with the first results"] = is_in(first.tree_view.widget)

        search("nothing at all")
        yield

        for _attempt in range(10):
            if not is_in(entry):
                break

            yield

        second = get_open_page()
        results["focus"]["field after a search without results"] = is_in(entry)

        window.change_main_page(window.downloads_page)
        yield
        core.search.do_search("from another section", "global")
        yield
        results["focus"]["field after searching from another section"] = is_in(entry)

        # The flyouts opened by a button that stays pressed
        for name, button, popover, pages in (
            ("filters", searches.sd_filters_button, searches.sd_filters_popover, (first, second, first)),
            ("wishes", searches.sd_wishes_flyout.toggle, searches.sd_wishes_flyout.popover, (first,))
        ):
            opened = results["opened"][name] = []

            for page in pages:
                searches.set_current_page(page.container)
                yield

                for _time in range(TIMES):
                    button.set_active(True)
                    yield
                    opened.append(popover.get_visible())
                    results["sizes"][name] = sorted(check_texts(name, popover))
                    results["gaps"][name] = popover.get_offset()[1]
                    button.set_active(False)
                    yield

        # The flyout of Wishes, its right edge on its button's: without wishes, and with several and a long name
        flyout = searches.sd_wishes_flyout
        results["wishes_off_edge"] = []
        results["wishes_width"] = []

        for records in ((), (("Can", "Tago Mago"), ("Laika", "Silver Apples of the Moon " * 5), ("Pram", "Helium"))):
            for artist, title in records:
                core.wishes.add_record(artist, title, search_now=False)

            yield
            flyout.popup()
            yield
            yield
            root = flyout.toggle.get_root()
            contents = flyout.popover.get_first_child()
            _has_bounds, button = flyout.toggle.compute_bounds(root)
            _has_bounds, inside = contents.compute_bounds(flyout.popover)
            button_edge = root.get_surface_transform()[0] + button.get_x() + button.get_width()
            flyout_edge = (flyout.popover.get_surface().get_position_x() + flyout.popover.get_surface_transform()[0]
                           + inside.get_x() + inside.get_width())
            results["wishes_off_edge"].append(round(button_edge - flyout_edge))
            results["wishes_width"].append(round(inside.get_width()))
            flyout.popover.popdown()
            yield

        # The ··· of a wish: its menu is of that row, and removing it leaves the flyout open with the others
        flyout.popup()
        yield
        list_row = flyout.wishes_list.get_row_at_index(1)
        query = list_row.sd_query
        list_row.get_child().get_last_child().emit("clicked")
        yield
        results["wish_menu"] = {"of the row": flyout.menu_query == query}
        flyout.wish_menu.popup_menu.popdown()
        yield
        flyout.on_remove_wish()

        for _attempt in range(4):
            yield

        queries = [row["query"] for row in flyout._get_wishes()[1]]  # pylint: disable=protected-access
        results["wish_menu"]["removed"] = len(queries) == 2 and query not in queries
        results["wish_menu"]["still open"] = flyout.popover.get_visible()

        # The titles of the groups, with one group and with both
        def count_titles():
            rows = [flyout.wishes_list.get_row_at_index(index) for index in range(2)]
            return sum(row.get_header() is not None for row in rows)

        results["wish_groups"] = [count_titles()]
        core.wishes.db.set_wish_state(queries[0], "found")
        flyout.refresh()
        yield
        results["wish_groups"].append(count_titles())

        # One already downloaded, last, with its own menu; from there it's searched again
        core.wishes._set_inactive(queries[1], "downloaded")  # pylint: disable=protected-access
        flyout.refresh()
        yield
        list_row = flyout.wishes_list.get_row_at_index(1)
        list_row.get_child().get_last_child().emit("clicked")
        yield
        results["wish_downloaded"] = {
            "last": list_row.sd_query == queries[1], "menu": len(flyout.wish_menu.items),
            "count": flyout.button_count.get_text()}
        flyout.wish_menu.popup_menu.popdown()
        flyout.on_keep_searching()
        yield
        results["wish_downloaded"]["searched again"] = core.search.is_wish(queries[1])
        flyout.popover.popdown()
        yield

        # The bell with nothing new, and once the first notice arrives while it's open
        bell = window.sd_chrome.bell
        bell.popover.popup()
        yield
        results["bell"] = [[bell.scrolled.get_height(), bell.read_button.get_visible()]]
        core.activity.add("done", folder="Can - Tago Mago", path="")

        for _attempt in range(4):
            yield

        results["bell"].append([bell.scrolled.get_height(), bell.read_button.get_visible()])

        for number in range(20):
            core.activity.add("done", folder=f"Album {number}", path="")

        for _attempt in range(4):
            yield

        results["bell"].append([bell.scrolled.get_height(), bell.read_button.get_visible()])
        bell.popover.popdown()
        yield

        # The list of countries, wide enough for their names and readable too, in both modes
        picker = first.sd_country_picker
        picker.get_counts = lambda: {"US": 32, "ES": 13}
        picker.set_codes(["ES"])

        # Without the fade between the colours of both modes: with the computer busy, it was measured halfway
        settings = Gtk.Settings.get_default()
        animations = settings.props.gtk_enable_animations
        settings.props.gtk_enable_animations = False

        for is_dark in (False, True):
            set_dark_mode(is_dark)
            searches.sd_filters_button.set_active(True)
            yield
            check_texts("filters", searches.sd_filters_popover)
            picker.button.popup()
            yield
            yield
            results["sizes"]["countries"] = sorted(check_texts("countries", picker.popover))
            results["country_widths"] = [picker.button.get_width(), picker.popover.get_first_child().get_width()]
            picker.button.popdown()
            yield
            searches.sd_filters_button.set_active(False)
            yield

        # Escape in the field of the countries closes them, and the filters stay open
        searches.sd_filters_button.set_active(True)
        yield
        picker.button.popup()
        yield
        yield
        was_open = picker.popover.get_visible()
        picker.entry.emit("stop-search")
        yield
        results["escape"] = {"was open": was_open, "countries": picker.popover.get_visible(),
                             "filters": searches.sd_filters_popover.get_visible()}
        searches.sd_filters_button.set_active(False)
        yield

        settings.props.gtk_enable_animations = animations
        picker.set_codes([])

        # A filter picked in plain words, and one written by hand
        choices = first.sd_filter_choices
        choices["filterlength"].dropdown.set_selected(3)
        yield
        results["filters"].append(first.filters["filterlength"][1])
        choices["filtersize"].dropdown.set_selected(len(choices["filtersize"].options) + 1)
        yield
        results["filters"].append(choices["filtersize"].widget.get_visible_child_name())
        first.filter_file_size_combobox.set_text(">1m <10m")
        first.on_refilter()
        first.sd_reset_filter_choices()
        results["filters"].append(choices["filtersize"].widget.get_visible_child_name())
        first.on_clear_undo_filters()
        yield
        results["filters"].append([choice.widget.get_visible_child_name() for choice in choices.values()])
        first.set_filters({"sd_lossless_format": (None, "flac")})
        results["filters"].append(first.sd_extra_filters["sd_lossless_format"])
        first.set_filters({})
        yield

        # The type says what the field next to it asks for: the bits of a FLAC, the kbps of an MP3, nothing of an image
        def note_fields(name):
            fields = first.sd_filter_fields
            results["filter_fields"][name] = [
                fields["filterbr"].get_visible(), fields["resolution"].get_visible(),
                fields["filterbr"].get_sensitive(), fields["filterlength"].get_sensitive(),
                first.filters["filterbr"][1], first.sd_lossless_chip.get_label(), first.sd_lossless_chip.get_active()]

        def pick_type(condition):
            options = [option for option, _text in choices["filtertype"].options]
            choices["filtertype"].dropdown.set_selected(options.index(condition) + 1)

        results["filter_fields"] = {}
        choices["filterbr"].dropdown.set_selected(1)
        note_fields("any 320")
        pick_type("flac")
        note_fields("flac")
        first.sd_resolution_dropdown.set_selected(1)
        note_fields("flac 16")
        results["flac_name"] = first._get_quick_filter_name(first._get_quick_filter_values())
        first.sd_lossless_resolution_action.change_state(GLib.Variant("s", "24"))
        results["resolution_follows_chip"] = first.sd_resolution_dropdown.get_selected()
        pick_type("lossless")
        note_fields("lossless 24")
        first.sd_lossless_format_action.change_state(GLib.Variant("s", "flac"))
        results["type_follows_chip"] = choices["filtertype"].get_condition()
        pick_type("mp3")
        note_fields("mp3")
        pick_type("image")
        note_fields("image")
        first.set_filters({})
        results["clear"] = [first.sd_clear_filters_button.get_sensitive()]
        first.filters_undo = first.FILTERS_EMPTY
        first.update_filter_widgets()
        results["clear"].append(first.sd_clear_filters_button.get_sensitive())

        # The list of a field to write in says words too, and picking one goes back to the list
        first.push_history("filterbr", ">=320")
        first.push_history("filterbr", ">200")
        combobox = first.filter_bitrate_combobox
        results["written"] = [combobox._ids[position] for position in range(combobox.get_num_items())]
        choices["filterbr"].dropdown.set_selected(len(choices["filterbr"].options) + 1)
        yield
        first.on_filter_item_selected(combobox, ">=192 <320")
        results["written_picked"] = [first.filters["filterbr"][1], choices["filterbr"].dropdown.get_selected(),
                                     choices["filterbr"].widget.get_visible_child_name()]
        first.set_filters({})
        yield

        # The number in "Filters 2" is what you see on, however many values each chip sets
        def note_count(name):
            results["filter_counts"][name] = [searches.sd_filters_count.get_label(), first.num_enabled_filters,
                                              sum(chip.get_active() for chip in first.sd_chips.values())]

        results["filter_counts"] = {}
        first.sd_chips["music_only"].set_active(True)
        note_count("music")
        first.sd_chips["flac"].set_active(True)
        note_count("lossless")
        first.sd_lossless_format_action.change_state(GLib.Variant("s", "flac"))
        note_count("flac")
        first.sd_lossless_resolution_action.change_state(GLib.Variant("s", "24"))
        note_count("flac 24")
        first.sd_chips["mp3_320"].set_active(True)
        note_count("mp3 320")
        first.sd_chips["free_slot"].set_active(True)
        first.sd_chips["hide_owned"].set_active(True)
        note_count("all")
        first.set_filters({"filtertype": (None, "mp3"), "filterbr": (None, ">=256")})
        note_count("two fields")
        first.set_filters({})
        note_count("none")
        yield

        # A drop-down is as wide as the option it shows, and its list as wide as the longest one
        short, long = "#", "# # # # # # # # # # # # # # # # # # # #"
        dropdown = create_dropdown([short, long])
        holder = Gtk.Window(child=Gtk.Box(halign=Gtk.Align.START), default_width=600, default_height=300)
        holder.get_child().append(dropdown)
        holder.present()
        yield

        # The mouse over it lights up the whole field, and not again the list row where GTK puts the chosen option
        row = next(find_widgets(dropdown, "row"))
        looks = []

        for flags in (Gtk.StateFlags.NORMAL, Gtk.StateFlags.PRELIGHT, Gtk.StateFlags.PRELIGHT | Gtk.StateFlags.ACTIVE):
            row.set_state_flags(flags, True)
            yield 300
            looks.append(get_pixels(row))

        results["dropdown_row_looks"] = [look == looks[0] for look in looks] + [any(looks[0])]
        row.set_state_flags(Gtk.StateFlags.NORMAL, True)
        widths = [dropdown.get_width()]
        dropdown.activate()
        popover = next(find_widgets(dropdown, "popover"))

        for _attempt in range(20):
            yield

            if popover.get_mapped() and popover.get_first_child().get_width():
                break

        results["dropdown_long_row"] = [
            [label.get_width(), label.measure(Gtk.Orientation.HORIZONTAL, -1)[1]]
            for label in find_widgets(popover, "label") if label.get_text() == long]

        widths.append(round(popover.get_first_child().compute_bounds(popover)[1].get_width()))
        popover.popdown()
        dropdown.set_selected(1)
        yield
        widths.append(dropdown.get_width())
        dropdown.set_model(Gtk.StringList.new([short]))
        yield
        widths.append(dropdown.measure(Gtk.Orientation.HORIZONTAL, -1)[1])
        results["dropdown_widths"] = widths

        holder.destroy()
        yield

        # The list of a field in a dialog, a window with colours of its own
        dialog = EntryDialog(window.application, title="#", message="#", droplist=["One", "Two"], callback=print)
        dialog.present()
        yield
        dialog.entry_combobox.dropdown.activate()
        yield
        yield
        popover = next(find_widgets(dialog.entry_combobox.dropdown, "popover"))

        for _attempt in range(20):
            if popover.get_mapped():
                break

            yield

        results["margins"]["dialog"] = get_margin_opacity(popover)
        popover.popdown()
        yield

        # Nothing written, nothing to do: the main button waits. And the text over the field isn't wider than it
        button = dialog.widget.get_default_widget()
        is_ready = []

        for text in ("", "  ", "someone"):
            dialog.entry_combobox.set_text(text)
            is_ready.append(button.get_sensitive())

        dialog.message_label.set_label("word " * 40)
        yield
        results["entry_dialog"] = {
            "is_ready": is_ready,
            "is_text_wider": dialog.message_label.get_width() > dialog.entry_container.get_width()}
        dialog.close()
        yield

        # A menu with a submenu, opened by right click
        submenu = PopupMenu(window.application)
        submenu.add_items(("#" + "One", None), ("#" + "Two", None))
        menu = PopupMenu(window.application, window.sd_chrome.page_turn, connect_events=False)
        menu.add_items(("#" + "First", None), (">" + "More", submenu))
        menu.update_model()
        popover = menu.create_context_menu(window.sd_chrome.page_turn)
        rectangle = Gdk.Rectangle()
        rectangle.x = rectangle.y = 200
        popover.set_pointing_to(rectangle)
        popover.popup()
        yield
        results["margins"]["menu"] = get_margin_opacity(popover)
        row = next(row for row in find_widgets(popover, "modelbutton") if any(find_widgets(row, "popover")))
        row.emit("clicked")
        yield
        yield
        nested = next(find_widgets(row, "popover"))
        menu_rect, row_rect = get_screen_rect(popover.get_first_child()), get_screen_rect(row)
        nested_rect = get_screen_rect(nested.get_first_child())
        first_rect = get_screen_rect(next(find_widgets(nested, "modelbutton")))
        results["submenu"] = {
            "over the menu": menu_rect[2] - nested_rect[0],
            "over the row": row_rect[2] - nested_rect[0],
            "first row below": first_rect[1] - row_rect[1],
            "row marked": row.has_css_class("sd-submenu-open")
        }
        popover.popdown()
        yield
        results["submenu"]["row marked after closing"] = row.has_css_class("sd-submenu-open")

        # Expand and Collapse, for the group that is right-clicked and never for a file
        searches.set_current_page(first.container)
        yield
        view, menu = first.tree_view, first.popup_menu
        group = next(row for row in view.iterators.values() if view.is_row_expandable(row))
        view.collapse_all_rows()
        view.unselect_all_rows()
        view.select_row(group, should_scroll=False)

        for _time in range(2):
            menu.callback(menu, view.widget)
            results["groups"].append([menu.actions[_("Expand")].get_enabled(), view.get_selected_groups_action()])
            menu.actions[_("Expand")].activate(None)
            yield

        results["groups"].append(view.is_row_expanded(group))
        view.expand_all_rows()
        view.unselect_all_rows()
        view.select_row(next(row for row in view.iterators.values() if view.get_row_value(row, "filename")),
                        should_scroll=False)
        menu.callback(menu, view.widget)
        results["groups"].append(menu.actions[_("Expand")].get_enabled())

        # Every other one, section by section
        for tab in window.tabs.values():
            window.change_main_page(tab.page)
            yield

            for button in list(find_menu_buttons(window.widget)):
                for _time in range(TIMES):
                    button.popup()
                    yield

                    if button.get_popover() is not None and button.get_popover().get_mapped():
                        check_texts(button.get_tooltip_text() or "menu", button.get_popover())

                    button.popdown()
                    yield

                results["menus"] += 1

        # The person's menu on a name that is only a label, as in Statistics, has room for all its items
        label = Gtk.Label(label="someone")
        line = Gtk.Box()
        line.append(label)
        window.change_main_page(window.search_page)
        window.search_page.append(line)
        yield
        popup_person_menu(window.application, label, "someone", 5, 5)
        yield
        yield
        yield
        popover = [*find_popover_menus(line), *find_popover_menus(label)][0]
        scrolled = popover.get_child()

        while not isinstance(scrolled, Gtk.ScrolledWindow):
            scrolled = scrolled.get_first_child()

        results["person_menu"] = [
            [adjustment.get_upper(), adjustment.get_page_size()]
            for adjustment in (scrolled.get_hadjustment(), scrolled.get_vadjustment())
        ]
        popover.popdown()
        yield

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        def add_error(error_type, value, error_traceback):
            results["errors"].append("".join(traceback.format_exception(error_type, value, error_traceback)))

        def start():
            sys.excepthook = add_error
            generator = steps(self)

            def step():
                try:
                    next(generator)

                except StopIteration:
                    write_results()

                except Exception:  # pylint: disable=broad-except
                    add_error(*sys.exc_info())
                    write_results()

                return True

            GLib.timeout_add(120, step)

        GLib.timeout_add(2500, start)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
