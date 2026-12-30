# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2008-2009 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2006-2009 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.application import GTK_MINOR_VERSION
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdnote import show_error_note
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.i18n import elide_before_name
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import TRANSLATE_PUNCTUATION
from pynicotine.utils import humanize


class PopupMenu:

    popup_id_counter = 0

    def __init__(self, application, parent=None, callback=None, connect_events=True):

        self.model = Gio.Menu()
        self.application = application
        self.parent = parent
        self.callback = callback

        self.popup_menu = None
        self.menu_button = None
        self.gesture_click = None
        self.gesture_press = None

        if GTK_API_VERSION >= 4:
            self.valid_parent_widgets = Gtk.Box
        else:
            self.valid_parent_widgets = (Gtk.Box, Gtk.EventBox)

        if connect_events and parent:
            self.connect_events(parent)

        self.pending_items = []
        self.actions = {}
        self.items = {}
        self.submenus = []

        self.menu_section = None
        self.editing = False
        self.has_clicked_content = False

        PopupMenu.popup_id_counter += 1
        self.popup_id = PopupMenu.popup_id_counter

    def destroy(self):
        self.clear()
        self.__dict__.clear()

    def set_parent(self, parent):

        if parent:
            self.connect_events(parent)
            self.parent = parent

    def set_menu_button(self, button):

        if self.menu_button is not None:
            self.menu_button.set_menu_model(None)

        self.menu_button = button

        if button is None:
            return

        button.set_menu_model(self.model)

        # Workaround for GTK bug where clicks stop working after clicking inside popover once
        if GTK_API_VERSION >= 4 and os.environ.get("GDK_BACKEND") == "broadway":
            popover = list(button)[-1]
            popover.set_has_arrow(False)

    def create_context_menu(self, parent):

        if self.popup_menu and (GTK_API_VERSION < 4 or self.popup_menu.get_parent() is not None):
            return self.popup_menu

        # Menus can only attach to a Gtk.Box/Gtk.EventBox parent, otherwise sizing and theming issues may occur
        while not isinstance(parent, self.valid_parent_widgets):
            parent = parent.get_parent()

        if self.popup_menu:
            # The box was emptied, and the menu went out with the rest: opened like this, it would close the program
            self.popup_menu.set_parent(parent)
            return self.popup_menu

        if GTK_API_VERSION >= 4:
            self.popup_menu = Gtk.PopoverMenu.new_from_model_full(self.model,  # pylint: disable=no-member
                                                                  Gtk.PopoverMenuFlags.NESTED)
            self.popup_menu.set_parent(parent)
            self.popup_menu.set_halign(Gtk.Align.START)
            self.popup_menu.set_has_arrow(False)

            # Workaround for wrong widget receiving focus after closing menu in GTK 4
            self.popup_menu.connect("closed", lambda *_args: self.parent.child_focus(Gtk.DirectionType.TAB_FORWARD))

            # Workaround for popover not closing after showing and hiding submenu in GTK 4
            # https://gitlab.gnome.org/GNOME/gtk/-/issues/4529
            for widget, callback in (
                (self.popup_menu, self._on_click_popover_gtk4),
                (self.popup_menu.get_child().get_parent(), self._on_click_content_gtk4)
            ):
                gesture_click = Gtk.GestureClick(button=0)
                gesture_click.connect("pressed", callback)
                widget.add_controller(gesture_click)
        else:
            self.popup_menu = Gtk.Menu.new_from_model(self.model)
            self.popup_menu.attach_to_widget(parent)

        return self.popup_menu

    def _create_action(self, action_id, stateful=False):

        state = GLib.Variant.new_boolean(False) if stateful else None
        action = Gio.SimpleAction(name=action_id, state=state)

        self.application.add_action(action)
        return action

    def _create_menu_item(self, item):
        """
        Types of menu items:
            > - submenu
            % - submenu, hidden when disabled
            $ - boolean
            O - choice
            # - regular
            = - hidden when disabled
            ^ - hidden in macOS menu bar
        """

        submenu = False
        boolean = False
        choice = False
        item_type = item[0][0]
        label = item[0][1:]

        if item_type in {">", "%"}:
            submenu = True

        elif item_type == "$":
            boolean = True

        elif item_type == "O":
            choice = True

        if isinstance(item[1], str):
            # Action name provided, don't create action here
            action_id = item[1]
            action = None

        else:
            normalized_label = "-".join(label.translate(TRANSLATE_PUNCTUATION).lower().split())
            action_id = f"app.menu-{normalized_label}-{self.popup_id}"
            action = self._create_action(action_id.replace("app.", "", 1), (boolean or choice))

        if choice and len(item) > 2 and isinstance(item[2], str):
            # Choice target name
            action_id = f"{action_id}::{item[2]}"

        menuitem = Gio.MenuItem.new(label, action_id)
        self._set_sd_icon(menuitem, label)

        if item_type in {"=", "%"}:
            menuitem.set_attribute_value("hidden-when", GLib.Variant.new_string("action-disabled"))

        elif item_type == "^":
            menuitem.set_attribute_value("hidden-when", GLib.Variant.new_string("macos-menubar"))

        if submenu:
            menuitem.set_submenu(item[1].model)
            self.submenus.append(item[1])

            if SOULDIGGER_THEME_ENABLED and isinstance(item[1], UserPopupMenu) and menuitem.get_attribute_value(
                    "icon", None) is None and GTK_API_VERSION >= 4:
                # "name ›", a person's submenu, has the person's icon like Profile, so the menu doesn't mix rows with an
                # icon and rows without
                menuitem.set_icon(Gio.ThemedIcon.new("sd-person-symbolic"))

            if (GTK_API_VERSION, GTK_MINOR_VERSION) >= (4, 20) and sys.platform == "darwin" and label == _("_Window"):
                menuitem.set_attribute_value("gtk-macos-special", GLib.Variant.new_string("window-submenu"))

            if GTK_API_VERSION == 3:
                # Ideally, we wouldn't hide disabled submenus, but a GTK limitation forces us to
                # https://discourse.gnome.org/t/question-how-do-i-disable-a-menubar-menu-in-gtk-is-it-even-possible/906/9
                menuitem.set_attribute_value("hidden-when", GLib.Variant.new_string("action-disabled"))

        elif action and item[1]:
            # Callback
            action_name = "change-state" if boolean or choice else "activate"
            action.connect(action_name, *item[1:])

        self.items[label] = menuitem

        if action is not None:
            self.actions[label] = action

        return menuitem

    @staticmethod
    def _set_sd_icon(menuitem, *labels):
        """The icon of a common command, drawn by theme.decorate_menu_icons."""

        if not SOULDIGGER_THEME_ENABLED or GTK_API_VERSION < 4:
            return

        for label in labels:
            icon_name = get_menu_icon(label)

            if icon_name is not None:
                menuitem.set_icon(Gio.ThemedIcon.new(icon_name))
                return

        menuitem.set_attribute_value(Gio.MENU_ATTRIBUTE_ICON, None)

    def _add_item_to_section(self, item):

        if item[0] == "@":
            # Another menu's items straight in this one, as a section, instead of a submenu such as User Actions ›
            self.model.append_item(Gio.MenuItem.new_section(label=None, section=item[1].model))
            self.submenus.append(item[1])
            self.menu_section = None
            return

        if not self.menu_section or not item[0]:
            # Create new section

            self.menu_section = Gio.Menu()
            menuitem = Gio.MenuItem.new_section(label=None, section=self.menu_section)
            self.model.append_item(menuitem)

            if not item[0]:
                return

        menuitem = self._create_menu_item(item)
        self.menu_section.append_item(menuitem)

    def update_item_label(self, item_id, label):

        item = self.items[item_id]
        variant_type = GLib.VariantType("s")
        old_label = item.get_attribute_value(Gio.MENU_ATTRIBUTE_LABEL, variant_type)

        for i in range(self.model.get_n_items()):
            section = self.model.get_item_link(i, Gio.MENU_LINK_SECTION)

            if section is None:
                continue

            for j in range(section.get_n_items()):
                if section.get_item_attribute_value(j, Gio.MENU_ATTRIBUTE_LABEL, variant_type) == old_label:
                    item.set_label(label)
                    self._set_sd_icon(item, label, item_id)
                    section.remove(j)
                    section.insert_item(j, item)
                    break

    def update_model(self):
        """This function is called before a menu model needs to be manipulated
        (enabling/disabling actions, showing a menu in the GUI)"""

        if not self.pending_items:
            return

        for item in self.pending_items:
            self._add_item_to_section(item)

        self.pending_items.clear()

        for submenu in self.submenus:
            submenu.update_model()

    def set_accel_label(self, item_id, accel):
        """Shortcut shown in grey on the right of a menu item, as in Windows 11, or none with None."""

        item = self.items.get(item_id)

        if item is None:
            return

        item.set_attribute_value("accel", GLib.Variant.new_string(accel) if accel else None)
        label = item.get_attribute_value(Gio.MENU_ATTRIBUTE_LABEL, GLib.VariantType("s"))

        if label is not None:
            # Insert the item again, so that the menu model gets the shortcut
            self.update_item_label(item_id, label.get_string())

    def add_items(self, *items):
        for item in items:
            self.pending_items.append(item)

    def clear(self):

        for submenu in self.submenus:
            # Ensure we remove all submenu actions
            submenu.clear()

        self.submenus.clear()
        self.model.remove_all()

        for action in self.actions.values():
            self.application.remove_action(action.get_name())

        self.actions.clear()
        self.items.clear()

        self.menu_section = None

    def _hide_tooltip_under_menu(self, pos_x, pos_y, menu):
        """The row's tooltip (a path in two lines) stayed over the first item of the menu. Off while the menu is
        open."""

        widget = self.parent.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT) if self.parent is not None else None

        while widget is not None and widget is not self.parent and not widget.get_has_tooltip():
            widget = widget.get_parent()

        if widget is None or widget is self.parent or not widget.get_has_tooltip():
            return

        widget.set_has_tooltip(False)

        def on_closed(popover):
            widget.set_has_tooltip(True)
            popover.disconnect(handler_id)

        handler_id = menu.connect("closed", on_closed)

    def popup(self, pos_x, pos_y, controller=None, menu=None):

        if menu is None:
            menu = self.create_context_menu(self.parent)

        if GTK_API_VERSION >= 4:
            if not pos_x and not pos_y:
                pos_x = pos_y = 0

            rectangle = Gdk.Rectangle()
            rectangle.x = pos_x
            rectangle.y = pos_y

            # Width/height 4 instead of 1 to work around this GTK bug in most cases:
            # https://gitlab.gnome.org/GNOME/gtk/-/issues/5712
            rectangle.width = rectangle.height = 4

            # At the pointer, also after popup_from_button()
            menu.set_halign(Gtk.Align.START)
            menu.set_offset(0, 0)
            menu.set_pointing_to(rectangle)
            self._hide_tooltip_under_menu(pos_x, pos_y, menu)
            menu.popup()
            return

        event = None

        if controller is not None:
            sequence = controller.get_current_sequence()

            if sequence is not None:
                event = controller.get_last_event(sequence)

        menu.popup_at_pointer(event)

    def popup_from_button(self, button):
        """The menu of the right click, opened from the ··· of a row (GTK 4). It's placed like the menu of any other
        button: 8 px below, or above when there's no room, and lined up with the side of the button that has room."""

        self.update_model()

        if self.callback is not None:
            self.callback(self, self.parent)

        menu = self.create_context_menu(self.parent)
        has_bounds, bounds = button.compute_bounds(menu.get_parent())
        has_root_bounds, root_bounds = button.compute_bounds(button.get_root())
        has_center, center = button.compute_point(
            self.parent, Graphene.Point().init(button.get_width() / 2, button.get_height() / 2))

        if not has_bounds or not has_root_bounds or not has_center:
            return

        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y = round(bounds.get_x()), round(bounds.get_y())
        rectangle.width, rectangle.height = round(bounds.get_width()), round(bounds.get_height())

        is_right_half = root_bounds.get_x() + root_bounds.get_width() / 2 > button.get_root().get_width() / 2
        menu.set_halign(Gtk.Align.END if is_right_half else Gtk.Align.START)
        set_flyout_gap(menu)
        menu.set_pointing_to(rectangle)
        self._hide_tooltip_under_menu(center.x, center.y, menu)
        menu.popup()

    # Events #

    def _callback(self, controller=None, pos_x=None, pos_y=None):

        menu = None
        menu_model = self
        callback = self.callback
        self.update_model()

        select_row_at = getattr(self.parent, "sd_select_row_at", None)

        if select_row_at is not None and pos_x is not None and pos_y is not None:
            if not select_row_at(pos_x, pos_y):  # pylint: disable=not-callable
                # The empty space of a list: its own menu, if it has one, or none
                empty_menu = getattr(self.parent, "sd_empty_area_menu", None)

                if empty_menu is None:
                    return False

                empty_menu.update_model()
                empty_menu.popup(pos_x, pos_y, controller, menu=empty_menu.create_context_menu(self.parent))
                return True

        if isinstance(self.parent, Gtk.TreeView):
            if pos_x and pos_y:
                from pynicotine.gtkgui.widgets.treeview import set_treeview_selected_row

                bin_x, bin_y = self.parent.convert_widget_to_bin_window_coords(pos_x, pos_y)
                set_treeview_selected_row(self.parent, bin_x, bin_y)

                if not self.parent.get_path_at_pos(bin_x, bin_y):
                    # Special case for column header menu

                    self.parent.x_pos = bin_x
                    menu_model = self.parent.column_menu
                    menu = menu_model.create_context_menu(menu_model.parent)
                    callback = menu_model.callback

            elif not self.parent.get_selection().count_selected_rows():
                # No rows selected, don't show menu
                return False

        if callback is not None:
            callback(menu_model, self.parent)

        self.popup(pos_x, pos_y, controller, menu=menu)
        return True

    def _callback_click_gtk4(self, controller, _num_p, pos_x, pos_y):
        return self._callback(controller, pos_x, pos_y)

    def _callback_click_gtk4_darwin(self, controller, _num_p, pos_x, pos_y):

        try:
            event = controller.get_last_event()
        except TypeError:
            # PyGObject <3.48.0
            return False

        if event.triggers_context_menu():
            return self._callback(controller, pos_x, pos_y)

        return False

    def _callback_click_gtk3(self, controller, _num_p, pos_x, pos_y):

        sequence = controller.get_current_sequence()
        event = controller.get_last_event(sequence)
        show_context_menu = event.triggers_context_menu()

        if show_context_menu:
            return self._callback(controller, pos_x, pos_y)

        return False

    def _callback_menu(self, *_args):
        return self._callback()

    def _on_click_popover_gtk4(self, *_args):

        if not self.has_clicked_content:
            # Clicked outside the popover, close it. Normally GTK handles this,
            # but due to a bug, a popover intercepts clicks outside it after
            # closing a child popover.
            self.popup_menu.set_visible(False)

        self.has_clicked_content = False

    def _on_click_content_gtk4(self, *_args):
        self.has_clicked_content = True

    def connect_events(self, parent):

        if GTK_API_VERSION >= 4:
            self.gesture_click = Gtk.GestureClick()
            self.gesture_click.set_button(Gdk.BUTTON_SECONDARY)
            self.gesture_click.connect("pressed", self._callback_click_gtk4)
            parent.add_controller(self.gesture_click)

            self.gesture_press = Gtk.GestureLongPress()
            parent.add_controller(self.gesture_press)

            for accelerator in ("<Shift>F10", "Menu"):
                Accelerator(accelerator, parent, self._callback_menu)

            if sys.platform == "darwin":
                gesture_click_darwin = Gtk.GestureClick()
                parent.add_controller(gesture_click_darwin)

                gesture_click_darwin.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
                gesture_click_darwin.connect("pressed", self._callback_click_gtk4_darwin)

        else:
            self.gesture_click = Gtk.GestureMultiPress(widget=parent)
            self.gesture_click.set_button(0)
            self.gesture_click.connect("pressed", self._callback_click_gtk3)

            self.gesture_press = Gtk.GestureLongPress(widget=parent)

            # Shift+F10
            parent.connect("popup-menu", self._callback_menu)

        self.gesture_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        self.gesture_press.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.gesture_press.set_touch_only(True)
        self.gesture_press.connect("pressed", self._callback)


class FilePopupMenu(PopupMenu):

    def __init__(self, application, parent=None, callback=None, connect_events=True):

        super().__init__(application=application, parent=parent, callback=callback,
                         connect_events=connect_events)

        self._setup_file_menu()

    def _setup_file_menu(self):

        if SOULDIGGER_THEME_ENABLED:
            # Windows menus don't have a grey title line ("N files selected")
            return

        self.add_items(
            ("#" + "selected_files", None),
            ("", None)
        )

    def add_expand_item(self, tree_view):
        """Expand or Collapse, for the selected groups of a list. The same item in every list with groups; hidden when
        only files are selected. update_expand_item() sets it before the menu shows."""

        def on_activate(*_args):
            if tree_view.get_selected_groups_action() == "collapse":
                tree_view.collapse_selected_rows()
            else:
                tree_view.expand_selected_rows()

        self.add_items(("=" + _("Expand"), on_activate))

    def update_expand_item(self, tree_view):

        action = tree_view.get_selected_groups_action()
        item_id = _("Expand")

        self.actions[item_id].set_enabled(action is not None)
        self.update_item_label(item_id, _("Collapse") if action == "collapse" else _("Expand"))
        self.set_accel_label(item_id, "Left" if action == "collapse" else "Right")

    def set_num_selected_files(self, num_files):

        if "selected_files" not in self.actions:
            return

        self.actions["selected_files"].set_enabled(False)
        self.update_item_label(
            "selected_files",
            ngettext("%(num)s File Selected", "%(num)s Files Selected", num_files) % {"num": humanize(num_files)}
        )


def user_actions_item(user_menu, username=None):
    """User Actions › in Nicotine+. In Digsikah, in a menu about files, "name ›" with the person's items; where the
    menu is already about the person, straight in it."""

    if SOULDIGGER_THEME_ENABLED:
        # A single _ would be taken as the mark of an access key
        return (">" + username.replace("_", "__"), user_menu) if username else ("@", user_menu)

    return (">" + _("User Actions"), user_menu)


class UserPopupMenu(PopupMenu):

    def __init__(self, application, parent=None, callback=None, connect_events=True, username=None,
                 tab_name=None):

        super().__init__(application=application, parent=parent, callback=callback,
                         connect_events=connect_events)

        self.username = username
        self.tab_name = tab_name
        self.popup_menu_private_rooms = None
        # In a menu about something of theirs (a download, a result), they open at the album it's in
        self.sd_folder_path = None

        if tab_name != "private_rooms":
            self.popup_menu_private_rooms = UserPopupMenu(self.application, username=username, tab_name="private_rooms")
            self.setup_user_menu(username)

    def setup_user_menu(self, username):

        self.set_user(username)

        if SOULDIGGER_THEME_ENABLED:
            self._setup_souldigger_user_menu()
            return

        self.add_items(
            ("#" + "username", self.on_copy_user),
            ("", None)
        )

        if self.tab_name != "userinfo":
            self.add_items(("#" + _("View User _Profile"), self.on_user_profile))

        if self.tab_name != "privatechat":
            self.add_items(("#" + _("_Send Message"), self.on_send_message))

        if self.tab_name != "userbrowse":
            self.add_items(("#" + _("_Browse Files"), self.on_browse_user))

        self.add_items(
            ("#" + _("Send them a _folder…"), self.on_send_folder),
            ("#" + _("_Gift privilege days…"), self.on_gift_privileges)
        )

        if self.tab_name != "userlist":
            self.add_items(("$" + _("_Add Buddy"), self.on_add_to_list))

        self.add_items(
            ("", None),
            ("$" + _("Ban User"), self.on_ban_user),
            ("$" + _("Ignore User"), self.on_ignore_user),
            ("", None),
            ("$" + _("Ban IP Address"), self.on_ban_ip),
            ("$" + _("Ignore IP Address"), self.on_ignore_ip),
            ("#" + _("Show IP A_ddress"), self.on_show_ip_address),
            ("", None),
            (">" + _("Private Rooms"), self.popup_menu_private_rooms)
        )

    def _setup_souldigger_user_menu(self):
        """The same short menu for a person everywhere: Profile and folders · Message · Follow · ─ · Ban... and, if
        you have private rooms, Invite to Private Room ›. Without the item that leads where you already are. Send them a
        folder, Gift privilege days and Copy name are in the ··· of their profile, to keep this one short."""

        if self.tab_name not in {"userbrowse", "userinfo", "userlist"}:
            self.add_items(("#" + _("Profile and folders"), self.on_open_person))

        if self.tab_name != "privatechat":
            self.add_items(("#" + _("Message"), self.on_send_message))

        self.add_items(("#" + _("Follow"), self.on_toggle_follow))

        if self.tab_name == "userlist":
            # In the ··· of each person in Users, beside Follow
            self.add_items(("$" + _("Alert me when they come online"), self.on_toggle_alert))

        self.add_items(
            ("", None),
            ("#" + _("Ban…"), self.on_sd_ban),
            ("%" + _("Invite to private room"), self.popup_menu_private_rooms)
        )

    def _toggle_souldigger_user_items(self):

        from pynicotine.gtkgui.sdusers import get_ban_text  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import is_following  # pylint: disable=import-outside-toplevel

        if _("Ban…") in self.items:
            self.update_item_label(_("Ban…"), _("Remove ban") if get_ban_text(self.username) else _("Ban…"))

        if _("Follow") in self.items:
            self.update_item_label(_("Follow"), _("Stop following") if is_following(self.username) else _("Follow"))

        alert = _("Alert me when they come online")

        if alert in self.actions:
            from pynicotine.gtkgui.sdusers import is_alerting  # pylint: disable=import-outside-toplevel
            self.actions[alert].set_state(GLib.Variant.new_boolean(is_alerting(self.username)))

        self.popup_menu_private_rooms.populate_private_rooms()
        self.popup_menu_private_rooms.update_model()

        invite = _("Invite to private room")

        if invite in self.actions:
            # Only if you have private rooms
            self.actions[invite].set_enabled(bool(self.popup_menu_private_rooms.items))

    def on_toggle_follow(self, *_args):

        from pynicotine.gtkgui import sdusers  # pylint: disable=import-outside-toplevel

        if sdusers.is_following(self.username):
            sdusers.unfollow_and_tell(self.username)
        else:
            sdusers.follow_and_tell(self.username)

    def on_toggle_alert(self, action, state):

        if self.editing:
            return

        from pynicotine.gtkgui.sdusers import set_alert_and_tell  # pylint: disable=import-outside-toplevel

        set_alert_and_tell(self.username, state.get_boolean())
        action.set_state(state)

    def on_sd_ban(self, *_args):
        """Ban… or Remove ban, as the item says."""

        from pynicotine.gtkgui.sdusers import get_ban_text  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import remove_ban_and_tell  # pylint: disable=import-outside-toplevel

        if get_ban_text(self.username):
            remove_ban_and_tell(self.username)
            return

        from pynicotine.gtkgui.dialogs.ban import show_ban_dialog  # pylint: disable=import-outside-toplevel
        show_ban_dialog(self.application, self.username)

    def update_username_item(self):
        if self.username and "username" in self.items:
            self.update_item_label("username", self.username.replace("_", "__"))

    def set_user(self, username):

        if username == self.username:
            return

        self.username = username
        self.update_username_item()

        if self.popup_menu_private_rooms is not None:
            self.popup_menu_private_rooms.set_user(self.username)

    def toggle_user_items(self):

        if SOULDIGGER_THEME_ENABLED:
            self.editing = True
            self._toggle_souldigger_user_items()
            self.editing = False
            return

        self.editing = True

        local_username = core.users.login_username or config.sections["server"]["login"]
        add_to_list = _("_Add Buddy")

        if add_to_list in self.actions:
            self.actions[add_to_list].set_state(GLib.Variant.new_boolean(self.username in core.buddies.users))

        for action_id, value in (
            (_("Ban User"), core.network_filter.is_user_banned(self.username)),
            (_("Ignore User"), core.network_filter.is_user_ignored(self.username)),
            (_("Ban IP Address"), core.network_filter.is_user_ip_banned(self.username)),
            (_("Ignore IP Address"), core.network_filter.is_user_ip_ignored(self.username))
        ):
            # Disable menu item if it's our own username and we haven't banned ourselves before
            self.actions[action_id].set_enabled(GLib.Variant.new_boolean(self.username != local_username or value))
            self.actions[action_id].set_state(GLib.Variant.new_boolean(value))

        self.popup_menu_private_rooms.populate_private_rooms()
        self.popup_menu_private_rooms.update_model()

        self.actions[_("Private Rooms")].set_enabled(bool(self.popup_menu_private_rooms.items))
        self.editing = False

    def populate_private_rooms(self):

        self.clear()

        _reserved = _("Make Owner of %s")

        for room_name, data in core.chatrooms.private_rooms.items():
            is_owner = core.chatrooms.is_room_owner(room_name)
            is_operator = core.chatrooms.is_room_operator(room_name)

            if not is_owner and not is_operator:
                continue

            if self.username == data.owner:
                continue

            is_user_member = (self.username in data.members)
            is_user_operator = (self.username in data.operators)

            if not is_user_operator:
                if is_user_member:
                    self.add_items(
                        ("#" + _("Remove from Private Room %s") % room_name, self.on_remove_room_member, room_name))
                else:
                    self.add_items(
                        ("#" + _("Add to Private Room %s") % room_name, self.on_add_room_member, room_name))

            if not is_owner:
                continue

            if is_user_operator:
                self.add_items(
                    ("#" + _("Remove as Operator of %s") % room_name, self.on_remove_room_operator, room_name))

            elif is_user_member:
                self.add_items(
                    ("#" + _("Add as Operator of %s") % room_name, self.on_add_room_operator, room_name))

            self.add_items(("", None))

    def update_model(self):
        super().update_model()
        self.update_username_item()

    # Events #

    def on_send_message(self, *_args):
        core.privatechat.show_user(self.username)

    def on_show_ip_address(self, *_args):
        core.users.request_ip_address(self.username, notify=True)

    def on_user_profile(self, *_args):
        core.userinfo.show_user(self.username)

    def on_open_person(self, *_args):
        """Who they are with their albums and their folders, at the one the menu is about."""
        self.application.window.userbrowse.sd_open_person(self.username, folder_path=self.sd_folder_path)

    def on_browse_user(self, *_args):
        core.userbrowse.browse_user(self.username)

    def on_send_folder_selected(self, selected, username):

        from pynicotine.gtkgui.widgets.dialogs import MessageDialog
        from pynicotine.sdsend import send_folder

        for folder_path in selected:
            num_sent, num_locked, is_shared = send_folder(username, folder_path)

            if not is_shared:
                message = _("You can only send folders you share. Add it in My Shares first.")

            elif not num_sent:
                message = _("Everything in this folder is locked, and %s has no access to it. Give them "
                            "access first in My Shares.") % username

            else:
                message = ngettext(
                    "%(num)s file is in %(user)s's queue. They'll get it if their program lets you send them files: in "
                    "Digsikah, if you're in one of their groups.",
                    "%(num)s files are in %(user)s's queue. They'll get them if their program lets you send them "
                    "files: in Digsikah, if you're in one of their groups.", num_sent) % {
                    "num": humanize(num_sent), "user": username}
                message = elide_before_name(message, username)

                if num_locked:
                    message += " " + ngettext(
                        "%s locked file is left out because they have no access.",
                        "%s locked files are left out because they have no access.", num_locked) % humanize(num_locked)

            MessageDialog(application=self.application, title=_("Send them a folder"), message=message).present()
            return

    def on_gift_privileges_response(self, dialog, _response_id, username):

        try:
            days = int(dialog.get_entry_value())

        except ValueError:
            days = 0

        if days <= 0:
            self.on_gift_privileges(username=username, error=_("Enter a number of days."))
            return

        if core.users.login_status == UserStatus.OFFLINE:
            show_error_note(_("You're not connected. Connect and try again."))
            return

        core.users.request_give_privileges(username, days)
        core.users.request_check_privileges()  # the days you have left now
        show_note(_("Gift sent to %s") % username)

    def on_gift_privileges(self, *_args, username=None, error=None):

        from pynicotine.gtkgui.widgets.dialogs import EntryDialog
        from pynicotine.gtkgui.widgets.dialogs import MessageDialog

        username = username or self.username
        seconds = core.users.privileges_left

        if seconds is not None and seconds < 86400:
            MessageDialog(
                application=self.application, title=_("Gift privilege days"),
                message=_("You have no privilege days to gift. You get them by making a donation to Soulseek: "
                          "Settings › About › Become privileged.")
            ).present()
            return

        days_left = _("Unknown") if seconds is None else humanize(seconds // 86400)
        message = _("Gift %(user)s some of your Soulseek privilege days. You have %(days)s left.") % {
            "user": username, "days": days_left}

        if error:
            message = error + "\n\n" + message

        EntryDialog(
            application=self.application,
            title=_("Gift privilege days"),
            message=message,
            action_button_label=_("_Gift"),
            placeholder=_("Number of days"),
            callback=self.on_gift_privileges_response,
            callback_data=username
        ).present()

    def on_send_folder(self, *_args):

        from pynicotine.gtkgui.widgets.filechooser import FolderChooser

        shared_folders = config.sections["transfers"]["shared"] + config.sections["transfers"]["buddyshared"]
        initial_folder = shared_folders[0][1] if shared_folders else None

        FolderChooser(
            application=self.application,
            title=_("Send a folder to %s") % self.username,
            callback=self.on_send_folder_selected,
            callback_data=self.username,
            initial_folder=initial_folder
        ).present()

    def on_add_room_member(self, _action, _parameter, room_name):
        core.chatrooms.request_add_room_member(room_name, self.username)

    def on_remove_room_member(self, _action, _parameter, room_name):
        core.chatrooms.request_remove_room_member(room_name, self.username)

    def on_add_room_operator(self, _action, _parameter, room_name):
        core.chatrooms.request_add_room_operator(room_name, self.username)

    def on_remove_room_operator(self, _action, _parameter, room_name):
        core.chatrooms.request_remove_room_operator(room_name, self.username)

    def on_change_room_owner(self, _action, _parameter, room_name):
        """Reserved for the future. Not implemented in the server yet."""

        OptionDialog(
            application=self.application,
            title=_("Change Room Owner?"),
            message=_("Do you really want to make %(user)s the new owner of your private room %(room)s?") % {
                "user": self.username,
                "room": room_name
            },
            buttons=[
                ("cancel", _("_Cancel")),
                ("ok", _("Ch_ange"))
            ],
            callback=None
        ).present()

    def on_add_to_list(self, action, state):

        if self.editing:
            return

        if state.get_boolean():
            core.buddies.add_buddy(self.username)
        else:
            core.buddies.remove_buddy(self.username)

        action.set_state(state)

    def on_ban_user(self, action, state):

        if self.editing:
            return

        if state.get_boolean():
            if GTK_API_VERSION >= 4:
                # Digsikah: the ban dialog asks for how long and what to block. The
                # menu item shows the real state next time it opens.
                from pynicotine.gtkgui.dialogs.ban import show_ban_dialog  # pylint: disable=import-outside-toplevel
                show_ban_dialog(self.application, self.username)
                return

            core.network_filter.ban_user(self.username)
        else:
            core.network_filter.unban_user(self.username)

        action.set_state(state)

    def on_ban_ip(self, action, state):

        if self.editing:
            return

        if state.get_boolean():
            core.network_filter.ban_user_ip(self.username)
        else:
            core.network_filter.unban_user_ip(self.username)

        action.set_state(state)

    def on_ignore_ip(self, action, state):

        if self.editing:
            return

        if state.get_boolean():
            core.network_filter.ignore_user_ip(self.username)
        else:
            core.network_filter.unignore_user_ip(self.username)

        action.set_state(state)

    def on_ignore_user(self, action, state):

        if self.editing:
            return

        if state.get_boolean():
            core.network_filter.ignore_user(self.username)
        else:
            core.network_filter.unignore_user(self.username)

        action.set_state(state)

    def on_copy_user(self, *_args):
        clipboard.copy_text(self.username)


_person_menus = {}


def popup_menu_at(widget, model, pos_x=None, pos_y=None):
    """Opens a menu at a point of a widget, or without a point, below the widget like the menu of a button. It's
    forgotten when it closes."""

    # A menu gets its final size a moment after it opens (the icons, a submenu). GTK only passes the new size on when
    # the parent has a layout manager: on a label, the menu would stay too small, with scrollbars
    parent = widget

    while parent.get_layout_manager() is None and parent.get_parent() is not None:
        parent = parent.get_parent()

    popover = Gtk.PopoverMenu(menu_model=model, flags=Gtk.PopoverMenuFlags.NESTED, has_arrow=False,
                              halign=Gtk.Align.START)
    popover.set_parent(parent)

    if pos_x is not None:
        success, point = widget.compute_point(parent, Graphene.Point().init(pos_x, pos_y))

        if success:
            pos_x, pos_y = point.x, point.y

        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = int(pos_x), int(pos_y), 1, 1
        popover.set_pointing_to(rectangle)

    marked = _get_marked_widget(widget)

    def on_closed(popover):
        remove_css_class(marked, "sd-menu-open")
        idle_add(popover.unparent)

    popover.connect("closed", on_closed)
    popover.popup()
    # Under the menu, that covers part of it and takes the pointer, you still see what it's about
    add_css_class(marked, "sd-menu-open")


def _get_marked_widget(widget):
    """The row a menu is about, or the widget itself if it's a button or isn't in a list."""

    row = widget

    while row is not None and not isinstance(row, Gtk.Button):
        if row.get_css_name() == "row":
            return row

        row = row.get_parent()

    return widget


def join_sections(*sections):
    """A Gio.Menu with a line between its parts; the empty ones are left out."""

    menu = Gio.Menu()

    for section in sections:
        if section.get_n_items():
            menu.append_section(None, section)

    return menu


def popup_person_menu(application, widget, username, pos_x=None, pos_y=None, tab_name=None, first_section=None):
    """The person's menu, the same everywhere, at the pointer over any widget, e.g. a name in a list that has no menu
    of its own (History, Statistics, Home...). first_section: a Gio.Menu about the row itself, over the person's."""

    if not username:
        return

    menu = _person_menus.get(tab_name)

    if menu is None:
        menu = _person_menus[tab_name] = UserPopupMenu(application, tab_name=tab_name)

    menu.update_model()
    menu.set_user(username)
    menu.toggle_user_items()

    model = menu.model

    if first_section is not None:
        model = Gio.Menu()
        model.append_section(None, first_section)

        # Section by section: the lines between them aren't drawn when they all go inside another one
        for index in range(menu.model.get_n_items()):
            model.append_section(None, menu.model.get_item_link(index, Gio.MENU_LINK_SECTION))

    popup_menu_at(widget, model, pos_x, pos_y)


def popup_actions(widget, sections, pos_x=None, pos_y=None):
    """A menu with commands of its own over a row, with the same icons as the others. sections: lists of (text,
    callback, icon id or None, shortcut or None), with a line between them; the empty ones are left out. True if there
    was something to show."""

    group = Gio.SimpleActionGroup()
    model = Gio.Menu()

    for index, commands in enumerate(sections):
        section = Gio.Menu()

        for position, (text, callback, icon_id, accelerator) in enumerate(commands):
            name = f"item-{index}-{position}"
            action = Gio.SimpleAction(name=name)
            action.connect("activate", lambda _action, _parameter, callback=callback: callback())
            group.add_action(action)

            item = Gio.MenuItem.new(text, f"sdrow.{name}")
            icon_name = get_menu_icon(icon_id or text)

            if icon_name:
                item.set_icon(Gio.ThemedIcon.new(icon_name))

            if accelerator:
                item.set_attribute_value("accel", GLib.Variant("s", accelerator))

            section.append_item(item)

        if commands:
            model.append_section(None, section)

    if not model.get_n_items():
        return False

    widget.insert_action_group("sdrow", group)
    popup_menu_at(widget, model, pos_x, pos_y)
    return True


def add_context_click(widget, callback):
    """callback(pos_x, pos_y) with the right button, a long touch, or Shift+F10 and the menu key when the focus is
    on the widget or on its row. It returns True if it opened a menu."""

    def on_pressed(gesture, pos_x, pos_y):
        if callback(pos_x, pos_y):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
    click.connect("pressed", lambda gesture, _num_press, pos_x, pos_y: on_pressed(gesture, pos_x, pos_y))
    widget.add_controller(click)

    long_press = Gtk.GestureLongPress(touch_only=True)
    long_press.connect("pressed", on_pressed)
    widget.add_controller(long_press)

    widget.sd_popup_menu = callback


def _find_context_widget(widget):
    """The widget of add_context_click inside a row, the first one you can see."""

    if getattr(widget, "sd_popup_menu", None) is not None:
        return widget

    child = widget.get_first_child()

    while child is not None:
        found = _find_context_widget(child) if child.get_mapped() else None

        if found is not None:
            return found

        child = child.get_next_sibling()

    return None


def popup_focused_menu(window):
    """Shift+F10 or the menu key: the menu of what has the focus, for every add_context_click of the window. False if it
    has none, so that the lists with a menu of their own answer the key."""

    focus = window.get_focus()
    widget = focus

    while widget is not None and getattr(widget, "sd_popup_menu", None) is None:
        widget = widget.get_parent()

    if widget is None and focus is not None and focus.get_css_name() in {"row", "cell", "child"}:
        # In a list the focus is on the row, around the widget
        widget = _find_context_widget(focus)

    if widget is None:
        return False

    return bool(widget.sd_popup_menu(0, widget.get_height() / 2))


def add_person_menu(widget, application, get_username, tab_name=None):
    """Right click (or a long touch, or the menu key) on the widget opens the person's menu. get_username() says
    whose: the widget can be a cell that shows another row later."""

    def popup(pos_x, pos_y):
        username = get_username()

        if not username:
            return False

        popup_person_menu(application, widget, username, pos_x, pos_y, tab_name)
        return True

    add_context_click(widget, popup)
