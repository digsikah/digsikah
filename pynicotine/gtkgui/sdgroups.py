# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The groups of Who Has Access.

Groups are only for locks and for who can send you files without asking, so they live next to the locks: Shared
Folders › Who Has Access › Groups. Each group shows its people and what it opens. Here you create, rename and
delete groups, add and remove people, and take away what a group opens. To open something new to a group, you lock
it for the group in Files and Locks."""

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.widgets.sdclamp import card_text
from pynicotine.gtkgui.widgets.sdkeyboard import FlowRow
from pynicotine.gtkgui.widgets.sdnote import INFO_ICON
from pynicotine.gtkgui.widgets.sdnote import show_error_note
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import humanize
from pynicotine.gtkgui.sdcommon import get_database


def remove_access(grant_ids, on_changed, flyout=None):
    """Takes these away and says so, with Undo: until when it lasted isn't written anywhere else."""

    database = get_database()

    if database is None:
        return

    deleted = [row for grant_id in grant_ids for row in database.revoke_grant(grant_id)]
    on_changed()

    if not deleted:
        return

    def undo():
        database.put_back_grants(deleted)
        on_changed()

    show_note(_("Access removed"), undo=undo, flyout=flyout)


def _label(text="", css_classes=(), wrap=False, hexpand=False):

    label = Gtk.Label(label=text, xalign=0, wrap=wrap, hexpand=hexpand)

    if not wrap:
        label.set_ellipsize(3)  # Pango.EllipsizeMode.END

    for css_class in css_classes:
        add_css_class(label, css_class)

    return label


class GroupsList:

    def __init__(self, window, changed_callback, real_name_func, created_callback):

        self.window = window
        self.changed_callback = changed_callback
        self.created_callback = created_callback  # with the id of a new group, to show it
        self.real_name = real_name_func

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(self.list_box, "sd-access-list")
        add_css_class(self.list_box, "sd-groups-list")

        # Like the other empty pages of Access (People, Answers), with its icon and in the middle (the common
        # StateView), not a bare title at the top
        from pynicotine.gtkgui.widgets.sdstate import StateView  # pylint: disable=import-outside-toplevel
        empty = StateView("sd-fl-people-team-symbolic", is_large=True)
        empty.show_empty(
            _("You don't have any groups yet"),
            _("A group opens your locked items to several users at once."))
        empty = empty.widget
        self.list_box.set_placeholder(empty)

        self.widget = Gtk.ScrolledWindow(child=self.list_box, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)

    def refresh(self):

        # Only the rows, so the placeholder stays
        while (row := self.list_box.get_row_at_index(0)) is not None:
            self.list_box.remove(row)

        database = get_database()

        if database is None:
            return

        grants = database.get_grants()

        for group in database.get_groups():
            members = database.get_group_members(group["id"])
            group_grants = [grant for grant in grants if grant["group_id"] == group["id"]]
            self.list_box.append(self._create_group_row(group, members, group_grants))

    def _create_group_row(self, group, members, group_grants):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=12, margin_end=12,
                      margin_top=12, margin_bottom=12)

        # "👥 Amics · 4 people          Rename…  Delete"
        title_row = Gtk.Box(spacing=8)
        title_row.append(Gtk.Image(icon_name="sd-fl-people-team-symbolic"))
        title_row.append(_label(group["name"], css_classes=("heading",)))
        title_row.append(_label(
            ngettext("%(num)s user", "%(num)s users", len(members)) % {"num": humanize(len(members))},
            css_classes=("dim-label",), hexpand=True))

        rename_button = Gtk.Button(label=_("Rename…"), valign=Gtk.Align.CENTER)
        with_icon(rename_button, "sd-fl-rename-symbolic")
        rename_button.connect("clicked", self.on_rename, group["id"], group["name"])
        title_row.append(rename_button)

        delete_button = Gtk.Button(label=_("Delete"), valign=Gtk.Align.CENTER)
        with_icon(delete_button, "sd-fl-delete-symbolic")
        delete_button.connect("clicked", self.on_delete, group["id"], group["name"], len(members))
        title_row.append(delete_button)
        box.append(title_row)

        # What it opens: each thing with ✕ to take it away
        opens_row = FlowRow(column_spacing=6, row_spacing=6,
                            max_children_per_line=20)
        opens_label = _label(_("Opens"), css_classes=("dim-label",))
        opens_label.set_size_request(80, -1)
        opens_box = Gtk.Box(spacing=8)
        opens_box.append(opens_label)

        if group_grants:
            for grant in group_grants:
                opens_row.append(self._create_chip(
                    "sd-lock-symbolic", self.real_name(grant["path"]), _("Remove access"),
                    self.on_revoke, grant["id"]))
            opens_box.append(opens_row)
        else:
            opens_box.append(card_text(_label(
                _("Nothing yet. Lock something and choose this group."),
                css_classes=("dim-label",), wrap=True, hexpand=True)))

        box.append(opens_box)

        # Its people, each with ✕, and "Add Person…"
        people_row = FlowRow(column_spacing=6, row_spacing=6,
                             max_children_per_line=20, hexpand=True)
        people_label = _label(_("People"), css_classes=("dim-label",))
        people_label.set_size_request(80, -1)
        people_box = Gtk.Box(spacing=8)
        people_box.append(people_label)

        for username in members:
            chip = self._create_chip(
                "sd-person-symbolic", username, _("Remove from group"), self.on_remove_member, group["id"], username)
            add_person_menu(chip, self.window.application, lambda username=username: username)
            people_row.append(chip)

        add_button = Gtk.Button(label=_("Add person…"))
        with_icon(add_button, "sd-person-add-symbolic")
        add_css_class(add_button, "sd-chip")
        add_button.connect("clicked", self.on_add_member, group["id"], group["name"])
        people_row.append(add_button)
        people_box.append(people_row)
        box.append(people_box)

        row = Gtk.ListBoxRow(activatable=False, selectable=False, child=box)
        return row

    @staticmethod
    def _create_chip(icon_name, text, remove_tooltip, callback, *args):

        chip = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
        add_css_class(chip, "sd-group-chip")
        chip.append(Gtk.Image(icon_name=icon_name))
        chip.append(Gtk.Label(label=text, ellipsize=3, max_width_chars=28))

        remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", has_frame=False, tooltip_text=remove_tooltip,
                                   valign=Gtk.Align.CENTER)
        add_css_class(remove_button, "sd-group-chip-remove")
        remove_button.connect("clicked", lambda *_args: callback(*args))
        chip.append(remove_button)
        return chip

    def _changed(self):
        self.refresh()
        self.changed_callback()

    # Actions #

    def on_new_group(self, *_args):

        from pynicotine.gtkgui.widgets.dialogs import EntryDialog  # pylint: disable=import-outside-toplevel

        EntryDialog(
            application=self.window.application,
            title=_("New group"),
            message=_("Give the group a name, like “Friends” or “Vinyl club”:"),
            action_button_label=_("_Create"),
            callback=self.on_new_group_response
        ).present()

    def on_new_group_response(self, dialog, *_args):

        name = dialog.get_entry_value().strip()
        database = get_database()

        if name and database is not None:
            group_id = database.get_or_create_group(name)
            self._changed()
            self.created_callback(group_id)

    def on_rename(self, _button, group_id, name):

        from pynicotine.gtkgui.widgets.dialogs import EntryDialog  # pylint: disable=import-outside-toplevel

        EntryDialog(
            application=self.window.application,
            title=_("Rename group"),
            message=_("New name for “%s”:") % name,
            default=name,
            action_button_label=_("_Rename"),
            callback=self.on_rename_response,
            callback_data=group_id
        ).present()

    def on_rename_response(self, dialog, _response_id, group_id):

        name = dialog.get_entry_value().strip()
        database = get_database()

        if not name or database is None:
            return

        existing_id = database.get_group_id(name)

        if existing_id is None:
            database.rename_group(group_id, name)
            self._changed()

        elif existing_id != group_id:
            show_error_note(_("You already have a group called “%s”") % name)

    def on_delete(self, _button, group_id, name, num_members):

        from pynicotine.gtkgui.widgets.dialogs import OptionDialog  # pylint: disable=import-outside-toplevel

        def on_response(*_args):
            database = get_database()

            if database is not None:
                database.delete_group(group_id)
                self._changed()

        OptionDialog(
            application=self.window.application,
            title=_("Delete the Group?"),
            message=ngettext(
                "“%(group)s” will be deleted, and its %(num)s member loses what the group opened to them. Nothing "
                "else changes.",
                "“%(group)s” will be deleted, and its %(num)s members lose what the group opened to them. Nothing "
                "else changes.", num_members) % {"group": name, "num": num_members},
            buttons=[("cancel", _("_Cancel")), ("ok", _("Delete"))],
            destructive_response_id="ok",
            callback=on_response
        ).present()

    def on_add_member(self, _button, group_id, name):

        from pynicotine.gtkgui.widgets.dialogs import EntryDialog  # pylint: disable=import-outside-toplevel

        EntryDialog(
            application=self.window.application,
            title=_("Add person to “%s”") % name,
            message=_("Enter their username:"),
            action_button_label=_("_Add"),
            callback=self.on_add_member_response,
            callback_data=group_id
        ).present()

    def on_add_member_response(self, dialog, _response_id, group_id):

        username = dialog.get_entry_value().strip()
        database = get_database()

        if not username or database is None:
            return

        if not database.add_group_member(group_id, username):
            show_note(_("%s is already in the group") % username, INFO_ICON)
            return

        self._changed()

    def on_remove_member(self, group_id, username):

        database = get_database()

        if database is None:
            return

        name = next((group["name"] for group in database.get_groups() if group["id"] == group_id), "")
        deleted = database.remove_group_member(group_id, username)
        self._changed()

        def undo():
            database.put_back_group_member(deleted)
            self._changed()

        show_note(_("%(user)s is no longer in “%(group)s”") % {"user": username, "group": name}, undo=undo)

    def on_revoke(self, grant_id):

        remove_access([grant_id], self._changed)
