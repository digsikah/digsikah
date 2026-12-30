# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and presses Delete in Downloads and Uploads with the focus in several places, measures the ··· of
their rows and draws the red button in each state, writing what happened as JSON. Run by
test_sd_transfer_actions.py; also useful by hand: python3 sd_transfer_actions_probe.py out.json music_folder [args]."""

import json
import os
import sys

from unittest.mock import Mock

FOLDER = "Music\\The Band\\Record (1999)"
FILES = ("1 - One.mp3", "2 - Two.mp3")


def get_screen_rect(widget):
    """Left, top, right and bottom of a widget on the screen, whatever window it's in."""

    native = widget.get_native()
    surface = native.get_surface()
    transform = native.get_surface_transform()
    _is_valid, bounds = widget.compute_bounds(native)
    left, top = bounds.get_x() + transform.x, bounds.get_y() + transform.y

    while surface is not None and hasattr(surface, "get_position_x"):
        left += surface.get_position_x()
        top += surface.get_position_y()
        surface = surface.get_parent()

    return left, top, left + bounds.get_width(), top + bounds.get_height()


def measure_more_menu(page, button, results):
    """The menu of the ···, and then the one of the right click, which is the same one at the pointer."""

    button.emit("clicked")
    yield
    menu = page.popup_menu.popup_menu
    _left, _top, button_right, button_bottom = get_screen_rect(button)
    _left, menu_top, menu_right, _bottom = get_screen_rect(menu.get_first_child())
    results[f"{page.type} more menu"] = [menu_top - button_bottom, menu_right - button_right]
    menu.popdown()
    yield
    page.popup_menu.popup(100, 40)
    results[f"{page.type} right click"] = [menu.get_offset()[1], menu.get_halign().value_nick == "start"]
    menu.popdown()
    yield


def get_grey_texts(widget):
    """The names, with "from someone", in the rows that are off."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    texts = []

    if isinstance(widget, Gtk.Label) and widget.get_mapped() and widget.get_label() and not widget.is_sensitive():
        texts.append(widget.get_label())

    child = widget.get_first_child()

    while child is not None:
        texts.extend(get_grey_texts(child))
        child = child.get_next_sibling()

    return texts


def get_switch_source_steps(page, transfer):
    """What "Switch source" shows: without connection; with someone, and with someone better while the pointer is on the
    list and once it leaves; and when the search ends."""

    from pynicotine.core import core  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.sdswitchsource import SwitchSourceDialog  # pylint: disable=import-outside-toplevel
    from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

    def add_source(username, queue_length):
        dialog.responses.append((username, False, queue_length, 1000, [
            (item.virtual_path, item.size, item.file_attributes) for item in dialog.transfers]))
        dialog.refresh_rows()
        steps.append([username for username, _folder_path in dialog.source_rows])

    def get_accents():
        return [row.button.has_css_class("suggested-action") for row in dialog.source_rows.values()]

    dialog = SwitchSourceDialog(page, [transfer])
    steps = [dialog.about_label.get_text(), dialog.hint_box.get_visible()]
    core.users.login_status = UserStatus.ONLINE
    dialog = SwitchSourceDialog(page, [transfer])
    steps.append(dialog.about_label.get_text())
    dialog.token = dialog.token or 1
    add_source("slow", 9)
    dialog.pointer = Mock()
    dialog.pointer.contains_pointer.return_value = True
    add_source("fast", 1)
    dialog.pointer.contains_pointer.return_value = False
    dialog.on_pointer_left()
    steps += [[username for username, _folder_path in dialog.source_rows], get_accents(),
              dialog.waiting_row.get_visible(), dialog.hint_box.get_visible()]
    dialog.token = None
    dialog.on_give_up()
    steps.append(dialog.waiting_row.get_visible())
    core.users.login_status = UserStatus.OFFLINE
    return steps


def show_what_changed_meanwhile(window, results):
    """Files that change and arrive while Downloads isn't on screen, before it was ever opened and after."""

    from pynicotine.core import core  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.transfers import Transfers  # pylint: disable=import-outside-toplevel
    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    page = window.downloads

    def add_files(folder, num_files=2):
        for number in range(num_files):
            core.downloads.enqueue_download("beta", f"Music\\{folder}\\{number:03d} - Song.mp3", size=10, paused=True)

    def get_state():
        return [[page.tree_view.get_row_value(row, "status") for row in page.tree_view.iterators.values()],
                len(page.tree_view.iterators), page.file_counter.get_text()]

    window.change_main_page(window.downloads_page)
    yield
    window.change_main_page(window.search_page)
    yield
    add_files("Known")
    # As the list saved from another day, before its page is opened
    transfer = core.downloads.transfers["betaMusic\\Known\\000 - Song.mp3"]
    transfer.iterator = page.PENDING_ITERATOR_REBUILD
    page.file_checked(transfer.username, transfer.virtual_path, "ok")
    window.change_main_page(window.downloads_page)
    yield
    first_state = get_state()
    window.change_main_page(window.search_page)
    yield
    transfer.status = TransferStatus.USER_LOGGED_OFF
    page.update_model(transfer)
    add_files("Many", 120)
    num_updates = []
    original_update = Transfers.update_specific
    Transfers.update_specific = lambda *args, **kwargs: num_updates.append(1) or original_update(*args, **kwargs)
    window.change_main_page(window.downloads_page)
    yield
    second_state = get_state()
    num_changed = len(num_updates)
    window.change_main_page(window.search_page)
    yield
    window.change_main_page(window.downloads_page)
    yield
    Transfers.update_specific = original_update
    results["meanwhile"] = [first_state[1:], second_state[1:], second_state[0].count(page.get_status_text(
        transfer, transfer.status)), num_changed, len(num_updates) - num_changed]

    core.downloads.clear_downloads()
    yield


def main():

    output_path, music_folder_path = sys.argv[1:3]
    sys.argv = ["souldigger"] + sys.argv[3:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": []}
    original_init = mainwindow.MainWindow.__init__

    def get_button(widget, css_class="toggle"):
        """The first button you can see with this class."""

        if isinstance(widget, Gtk.Button) and widget.get_mapped() and widget.has_css_class(css_class):
            return widget

        child = widget.get_first_child()

        while child is not None:
            button = get_button(child, css_class)

            if button is not None:
                return button

            child = child.get_next_sibling()

        return None

    def press(window, key_name):
        """As GTK does with a key: from the window to the widget with the focus, until a shortcut takes it."""

        widget = window.widget.get_focus() or window.widget
        path = [widget]

        while widget is not window.widget:
            widget = widget.get_parent()
            path.append(widget)

        keyval = Gdk.keyval_from_name(key_name)

        for widget in reversed(path):
            for shortcut in getattr(widget, "shortcut_controller", None) or ():
                trigger = shortcut.get_trigger()

                if (isinstance(trigger, Gtk.KeyvalTrigger) and trigger.get_keyval() == keyval
                        and not trigger.get_modifiers()
                        and shortcut.get_action().activate(Gtk.ShortcutActionFlags(0), widget, None)):
                    return

    def show_transfers(window):

        # pylint: disable=import-outside-toplevel
        from pynicotine.core import core
        from pynicotine.slskmessages import FileAttributes
        from pynicotine.transfers import Transfer
        from pynicotine.transfers import TransferStatus

        for page, component, tab in (
            (window.downloads, core.downloads, window.downloads_page),
            (window.uploads, core.uploads, window.uploads_page)
        ):
            window.change_main_page(tab)
            yield

            for basename, status in zip(FILES, (TransferStatus.FINISHED, "File not shared.")):
                virtual_path = f"{FOLDER}\\{basename}"
                transfer = Transfer(
                    username="someone", virtual_path=virtual_path, folder_path=music_folder_path, size=10,
                    status=status, file_attributes=FileAttributes())
                component.transfers["someone" + virtual_path] = transfer
                page.transfer_list = component.transfers.values()
                page.update_model(transfer)

            yield
            view = page.tree_view
            view.expand_all_rows()
            yield

            columns = view.widget.get_columns()
            orders = [[column.get_id() for column in columns]]
            # As when you drag the title of Size to the end
            size_column = next(column for column in columns if column.get_id() == "size")
            view.widget.insert_column(len(orders[0]) - 1, size_column)
            yield
            orders.append([column.get_id() for column in columns])
            results[f"{page.type} last columns"] = [order[-2:] for order in orders]

            button = get_button(view.widget, "sd-row-more")
            image = button.get_child().get_first_child()
            _is_valid, bounds = image.compute_bounds(button)
            _is_valid, edge = button.compute_bounds(view.widget)
            results[f"{page.type} more"] = [
                button.get_width(), button.get_height(), bounds.get_x() + bounds.get_width() / 2,
                view.widget.get_width() - edge.get_x() - edge.get_width()]

            yield from measure_more_menu(page, button, results)

            focus_places = {
                "list": view.widget.grab_focus,
                "nowhere": lambda window=window: window.widget.set_focus(None),
                "button": get_button(window.widget).grab_focus
            }

            if page.sd_search_entry is not None:
                page.sd_search_entry.set_visible(True)
                focus_places["field"] = page.sd_search_entry.grab_focus

            for place, set_focus in focus_places.items():
                for key_name in ("Delete", "KP_Delete"):
                    view.expand_all_rows()
                    yield
                    view.selection.select_all()
                    set_focus()
                    press(window, key_name)
                    results[f"{page.type} {place} {key_name}"] = len(page.sd_pending_clear or ())
                    page.on_undo_clear()
                    yield

            # Nothing selected
            view.selection.unselect_all()
            window.widget.set_focus(None)
            press(window, "Delete")
            results[f"{page.type} nothing"] = len(page.sd_pending_clear or ())

            # What has failed: the one of a user who isn't connected goes on by itself
            waiting_transfer = Transfer(
                username="away", virtual_path=f"{FOLDER}\\{FILES[0]}", folder_path=music_folder_path, size=10,
                status=TransferStatus.USER_LOGGED_OFF, file_attributes=FileAttributes())
            component.transfers["away" + waiting_transfer.virtual_path] = waiting_transfer
            page.update_model(waiting_transfer)
            yield
            results[f"{page.type} grey text"] = get_grey_texts(view.widget)
            results[f"{page.type} user left"] = page.get_album_status([waiting_transfer], 0, 10, 0)

            if page.type == "download":
                results["switch source"] = get_switch_source_steps(page, waiting_transfer)

            page._on_sd_clear_failed()  # pylint: disable=protected-access
            results[f"{page.type} failed"] = sorted(str(transfer.status) for transfer in page.sd_pending_clear or ())
            page.on_undo_clear()
            yield

            if page.sd_search_entry is not None:
                for text in ("bänd", "nothing like this", ""):
                    page.sd_search_entry.set_text(text)
                    yield
                    yield
                    results.setdefault("no match", []).append(page.sd_no_match_state.widget.get_visible())

            # Quitting while "Undo" is there: what you took off the list doesn't come back
            page.clear_with_undo([waiting_transfer])
            page.finish_pending_clear()
            yield
            results[f"{page.type} left on quit"] = len(component.transfers)

            # Taken off the list for good: the file stays on the disk
            view.selection.select_all()
            press(window, "Delete")
            page.finish_pending_clear()
            yield
            results[f"{page.type} left"] = len(component.transfers)

        results["files"] = sorted(os.listdir(music_folder_path))

    def show_red_button(window):

        from pynicotine.gtkgui.widgets.theme import set_dark_mode  # pylint: disable=import-outside-toplevel

        for is_dark in (True, False):
            set_dark_mode(is_dark)

            for classes in (["destructive-action"], ["destructive-action", "sd-primary", "suggested-action"]):
                for state in (Gtk.StateFlags.NORMAL, Gtk.StateFlags.PRELIGHT, Gtk.StateFlags.ACTIVE):
                    # A new one each time, so that no colour is on its way from another
                    button = Gtk.Button(css_classes=classes, width_request=80)
                    button.set_state_flags(state, True)
                    test_window = Gtk.Window(child=button)
                    test_window.present()
                    yield

                    snapshot = Gtk.Snapshot()
                    Gtk.WidgetPaintable(widget=button).snapshot(snapshot, button.get_width(), button.get_height())
                    texture = window.get_renderer().render_texture(snapshot.to_node(), None)
                    pixels, stride = Gdk.TextureDownloader.new(texture).download_bytes()
                    offset = (texture.get_height() // 2) * stride + (texture.get_width() // 2) * 4
                    blue, green, red = pixels.get_data()[offset:offset + 3]
                    results.setdefault("red", []).append(
                        [is_dark, len(classes), state.value_nicks[0] if state else "normal", red, green, blue])
                    test_window.destroy()

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        def run_steps():

            for step in (lambda window: show_what_changed_meanwhile(window, results), show_transfers, show_red_button):
                try:
                    yield from step(self.widget if step is show_red_button else self)
                except Exception as error:  # pylint: disable=broad-except
                    results["errors"].append(f"{step.__name__}: {error!r}")

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)
            os._exit(0)  # pylint: disable=protected-access

        steps = run_steps()
        GLib.timeout_add(2500, lambda: GLib.timeout_add(300, lambda: next(steps, True) is None) and False)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
