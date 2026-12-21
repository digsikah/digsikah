# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah: «Les meves comparticions» (W-Comparticions, W-Peticions).

Three views:
- Files and locks: your shared folders, and who can download each thing (D-010,
  D-015, D-020, D-028, D-032).
- Who has access (D-018).
- Access requests: pending, answered, and automatic rules (D-011, D-017, D-023
  to D-025, D-031, D-227).

The look follows the Digsikah theme; the lists will move to the new list
widgets of phase 4.
"""

import os
import time

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.accessrequests import GrantDuration
from pynicotine import sdspectrogram
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.widgets import sdkeyboard
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.columnview import add_unselect_on_empty_click
from pynicotine.gtkgui.widgets.dialogs import MessageDialog
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.filechooser import FolderChooser
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.sdteachingtip import TeachingTip
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sddb import Access
from pynicotine.sddb import PathMode
from pynicotine.sddb import path_is_inside
from pynicotine.shares import LOCK_LIMIT
from pynicotine.shares import count_personal_documents
from pynicotine.shares import PermissionLevel
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import encode_path
from pynicotine.utils import human_size
from pynicotine.utils import humanize
from pynicotine.utils import natural_sort_key
from pynicotine.utils import open_folder_path

# D-734: the details pane hides by itself when the list beside it would be narrower than this (D-572)
FILES_MIN_WIDTH = 480
DETAILS_PANE_WIDTH = 360  # as the side pane of Users and the people of a room (D-633)
ACCESS_HOW_WIDTH = 520  # «How access works», a reading width (D-519)
ACCESS_HOW_CHARS = 64
DETAILS_MAX_LOCKED_ROWS = 50

DURATION_LABELS = {
    GrantDuration.ONCE: _("Once"),
    GrantDuration.WEEK: _("7 days"),
    GrantDuration.MONTH: _("30 days"),
    GrantDuration.FOREVER: _("Forever")
}

# 19-12: the main part of the split button says the whole action as a sentence, as Windows does («Dona-li accés
# per sempre»), instead of «Dona-li accés · per sempre» (a middle dot reads as two pieces, not as one button)
GIVE_ACCESS_LABELS = {
    GrantDuration.ONCE: _("Give access once"),
    GrantDuration.WEEK: _("Give access for 7 days"),
    GrantDuration.MONTH: _("Give access for 30 days"),
    GrantDuration.FOREVER: _("Give access forever")
}


def _get_database():

    if core.souldigger is not None and core.souldigger.db is not None and core.souldigger.db.is_open:
        return core.souldigger.db

    return None


def _label(text="", css_classes=(), xalign=0, ellipsize=True, wrap=False):

    label = Gtk.Label(label=text, xalign=xalign, wrap=wrap)

    if ellipsize and not wrap:
        label.set_ellipsize(Pango.EllipsizeMode.END)
        sdlayout.full_text_when_cut(label)  # D-569

    for css_class in css_classes:
        label.add_css_class(css_class)

    return label


def _clear(box):

    if isinstance(box, Gtk.ListBox):
        # Only the rows: removing every child (or remove_all()) also takes away the placeholder,
        # and empty lists were blank (R3)
        while (row := box.get_row_at_index(0)) is not None:
            box.remove(row)

        return

    child = box.get_first_child()

    while child is not None:
        next_child = child.get_next_sibling()
        box.remove(child)
        child = next_child


def _format_when(timestamp):

    if not timestamp:
        return ""

    seconds = time.time() - timestamp

    if seconds < 60:
        return _("Just now")

    if seconds < 60 * 60:
        return _("%(minutes)s min ago") % {"minutes": max(int(seconds // 60), 1)}

    if seconds < 24 * 60 * 60:
        return time.strftime("%H:%M", time.localtime(timestamp))

    return time.strftime("%d/%m/%Y", time.localtime(timestamp))


def _format_day(timestamp):
    """«avui», or «3 nov.», as in the mockup's Origen column."""

    when = time.localtime(timestamp)

    if time.strftime("%Y-%m-%d", when) == time.strftime("%Y-%m-%d"):
        return _("today")

    months = (_("Jan"), _("Feb"), _("Mar"), _("Apr"), _("May"), _("Jun"), _("Jul"), _("Aug"), _("Sep"),
              _("Oct"), _("Nov"), _("Dec"))
    return f"{when.tm_mday} {months[when.tm_mon - 1]}"


def _format_expiry(grant):

    if grant["group_id"] is not None:
        return _("While in the group")

    if grant["single_use"]:
        return _("One download · not used yet")

    if grant["expires_at"] is None:
        return _("Forever")

    days = max(int((grant["expires_at"] - time.time()) // (24 * 60 * 60)), 0)

    if days < 1:
        return _("Expires today")

    return _("Expires in %(days)s days") % {"days": days}


def _real_name(path):
    """Paths are stored without case on Windows. Show the real name if the file
    or folder is still there."""

    database = _get_database()

    if database is None or not database.case_insensitive_paths:
        return os.path.basename(path.rstrip("\\/")) or path

    parent_path, _separator, name = path.rstrip("\\").rpartition("\\")

    try:
        with os.scandir(encode_path(parent_path + "\\", prefix=False)) as entries:
            for entry in entries:
                real_name = entry.name.decode("utf-8", "replace")

                if real_name.casefold() == name:
                    return real_name

    except OSError:
        pass

    return name


def lock_limit_reached(application, real_paths, permission_level):
    """D-806: at most LOCK_LIMIT of what you share can be locked. True, after saying so, if
    locking real_paths would go over it. Also used when locking from your own folders in Browse."""

    if not core.shares.lock_exceeds_limit(real_paths, permission_level):
        return False

    locked_bytes, total_bytes, _to_lock_bytes = core.shares.get_lock_usage()
    MessageDialog(
        application=application,
        title=_("You can't lock that much"),
        message=(_("At most %(limit)s%% of what you share can have a lock. Soulseek works because everyone "
                   "shares: keep your gems locked and leave the rest open to everyone.")
                 % {"limit": round(LOCK_LIMIT * 100)}
                 + "\n\n"
                 + _("Right now, %(percent)s%% of what you share is locked.")
                 % {"percent": round(100 * locked_bytes / total_bytes) if total_bytes else 0})
    ).present()
    return True


def check_personal_documents(application, folder_paths, callback):
    """D-810: before sharing folders, warn if they have documents that may be personal (ID scans,
    bills…), which some accounts look for by browsing everyone's shares. callback() runs once the
    folders can be added; if you cancel, nothing is added."""

    if not config.sections["souldigger"].get("share_documents", True):
        callback()
        return

    num_documents = sum(count_personal_documents(folder_path) for folder_path in folder_paths)

    if not num_documents:
        callback()
        return

    def on_response(_dialog, response_id, _data):
        if response_id == "ok":
            config.sections["souldigger"]["share_documents"] = False

        callback()

    OptionDialog(
        application=application,
        title=_("This folder has documents"),
        message=(ngettext("It has %(num)s document (PDF, Word, Excel…).",
                          "It has %(num)s documents (PDF, Word, Excel…).", num_documents) % {"num": num_documents}
                 + " "
                 + _("If any are personal, like ID scans or bills, anyone on Soulseek could see them. You can "
                     "change this later in Settings › Shared Folders.")),
        buttons=[
            ("cancel", _("_Cancel")),
            ("ok", _("Don't share documents")),
            ("share_all", _("Share them too"))
        ],
        callback=on_response
    ).present()


class MyShares:

    def __init__(self, window):

        self.window = window
        self.is_compact = False     # window under 1008 px (D-401)
        self._compact_changing = False
        self.compact_labels = []
        self.access_people = {}     # D-744: username: their grants (by group too)
        self.access_groups = []
        self.page = window.myshares_ui.page
        self.page.id = "myshares"
        self.toolbar = window.myshares_ui.toolbar
        self.toolbar_start_content = window.myshares_ui.title
        self.toolbar_end_content = window.myshares_ui.end
        self.toolbar_default_widget = None

        self.current_folder = None
        self.back_history = []        # D-379: folders you came from, for ← and Alt+←
        self._going_back = False
        # Víctor, 12-12: the tree starts folded, or as you left it (Settings › Shared Folders)
        if config.sections["souldigger"]["myshares_tree"] == "remember":
            self.expanded_paths = set(config.sections["souldigger"]["myshares_expanded"])
        else:
            self.expanded_paths = set()
        self.folder_expanders = {}
        self.folder_matches = {}      # D-564, while filtering: "match", "parent" (grey, on the way) or None
        self.filter_collapsed = set()
        self._subfolder_cache = {}
        self._match_cache = {}
        self.locked_only = False      # D-551 (5): the flat list of everything with a lock
        self.details_access_entry = None  # D-734: the field to give access, in the details pane
        self.health_view = None       # D-555: "untagged", "unrecognized" or "confusing": those folders, in one list
        self.health = None
        self.health_buttons = {}
        self.root_paths = []
        self.preview_as = None        # None: your own view; "": anyone; or a username
        self.preview_people = []
        self.current_request_id = None
        self.num_pending_requests = 0
        self.access_button_column = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self.request_item_switches = {}
        self.reply_view = None
        self.give_button = None
        self.duration_button = None
        self.grant_duration = GrantDuration.WEEK

        if GTK_API_VERSION < 4:
            window.myshares_ui.container.add(Gtk.Label(label=_("This page needs GTK 4")))  # pylint: disable=no-member
            return

        self.container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True, vexpand=True,
                                 margin_start=12, margin_end=12, margin_top=0, margin_bottom=12)
        self.container.add_css_class("sd-myshares")  # D-373: the first row 12 px under the tabs, as everywhere

        # Drag a folder from File Explorer here to share it (D-089, D-428)
        from pynicotine.gtkgui.sddropzone import FolderDropZone  # pylint: disable=import-outside-toplevel
        self.drop_zone = FolderDropZone(self.container, self._add_shared_folders)
        window.myshares_ui.container.append(self.drop_zone.widget)

        # Views
        self.stack = Gtk.Stack(hexpand=True, vexpand=True,
                               transition_type=Gtk.StackTransitionType.CROSSFADE)

        # Coherència 17-12 (9): no spacing between the strut and the tools: with 12 px, «Add folder» started 12 px
        # inside the box under it, and every first row starts on the edge of its box
        self.top_bar = top_bar = Gtk.Box(spacing=0)
        top_bar.add_css_class("sd-compact-bar")  # 26 px buttons, as in the mockup (PC test M3)

        # D-772 (Víctor, 17-12): «Files and locks | Access» is one screen. Access is under the folder tree, as
        # the navigation pane of File Explorer; the selector is gone (Access was empty almost always)
        self.access_view = None     # None: a folder; "requests", "people" or "groups": that list of Access
        self.access_nav_rows = {}

        # An empty strut with the selector's sizes (28 px buttons inside 2 px of padding), so the row is as tall as
        # the selector rows of the other sections also at 125 % and 175 % (D-622; as Social's first row, D-748)
        row_strut = Gtk.Box(can_target=False)
        add_css_class(row_strut, "sd-social-row-strut")
        top_bar.append(row_strut)

        self.files_tools = files_tools = Gtk.Box(spacing=12, hexpand=True)
        # D-401: the tools don't set the window's minimum width (Snap, half a screen)
        self.files_tools_holder = sdlayout.shrinkable(files_tools)
        top_bar.append(self.files_tools_holder)

        # W-Comparticions (D-301): the shared folder you're in, and «Add Folder». The folder button opens
        # a menu to open it or stop sharing it (Víctor, 12-12: «how do I remove a folder?», D-313)
        actions = Gio.SimpleActionGroup()

        for action_name, callback in (("open-folder", self.on_open_folder_action),
                                      ("stop-sharing", self.on_stop_sharing_action),
                                      ("go-to-folder", lambda _action, parameter: self.open_folder(
                                          parameter.get_string()))):
            action = Gio.SimpleAction(name=action_name, parameter_type=GLib.VariantType.new("s"))
            action.connect("activate", callback)
            actions.add_action(action)

        # The right-click menu of the list: on the selected rows, as the bar below
        for action_name, callback in (("lock", self.on_lock_with_permission),
                                      ("unlock", self.on_unlock),
                                      ("access-panel", lambda *_args: GLib.idle_add(self.show_access_panel)),
                                      ("invisible", self.on_make_invisible_action),
                                      ("visible", self.on_make_visible_action),
                                      ("note", self.on_note_clicked)):
            action = Gio.SimpleAction(name=action_name)
            action.connect("activate", callback)
            actions.add_action(action)

        self.container.insert_action_group("myshares", actions)

        root_content = self._icon_and_label("sd-folder-symbolic", "")
        self.root_label = root_content.get_last_child()
        self.root_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.root_label.set_max_width_chars(24)
        self.root_label.set_width_chars(10)
        root_content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic"))
        # D-551 (2): no folder button in the top bar. It didn't change folder, it only had «Open in File
        # Explorer» and «Stop sharing…», which are on the right click of the tree and of the path
        self.root_button = Gtk.MenuButton(child=root_content, tooltip_text=_("Shared folder"), visible=False)
        self.root_button.set_create_popup_func(self._update_root_menu)

        # D-838 (Víctor, 19-12: it is the call to action of the section, and he wants it in accent): «Add folder» is
        # an accent button again, as D-360 had it before the coherence review of 17-12 (D-780, 8). One accent button
        # per screen (D-360): while something is selected the accent passes to the lock, never both at once
        self.add_folder_button = add_folder_button = Gtk.Button(
            child=self._icon_and_label("sd-folder-add-symbolic", _("Add folder")))
        add_folder_button.add_css_class("suggested-action")
        add_folder_button.connect("clicked", self.on_add_folder)
        files_tools.append(add_folder_button)

        # D-499: «See it as…» is hidden for now (Víctor: «it doesn't add much»). The code stays, parked, to
        # check locks later: set it visible again to bring it back
        preview_button = Gtk.Button(child=self._icon_and_label("sd-eye-symbolic", _("See it as…")), visible=False)
        preview_button.connect("clicked", self.on_preview_clicked)
        files_tools.append(preview_button)
        self.compact_labels += [(add_folder_button, add_folder_button.get_child().get_last_child()),
                                (preview_button, preview_button.get_child().get_last_child())]

        watch_box = Gtk.Box(spacing=8, hexpand=True, halign=Gtk.Align.END)
        self.watch_dot = watch_dot = Gtk.Box(valign=Gtk.Align.CENTER)
        watch_dot.add_css_class("sd-status-dot")
        watch_box.append(watch_dot)
        # D-596: while it rescans, the progress ring in place of the dot, and the words say so
        self.watch_spinner = Gtk.Spinner(valign=Gtk.Align.CENTER, visible=False)
        self.watch_spinner.add_css_class("sd-inline-spinner")
        watch_box.append(self.watch_spinner)
        self.watch_label = _label(_("Automatic rescan"), css_classes=("dim-label",))
        watch_box.append(self.watch_label)

        # U-9: if the rescan fails, the dot turns red, the reason goes to the tooltip and «Try again» shows
        self.watch_retry = Gtk.Button(label=_("Try again"), visible=False, valign=Gtk.Align.CENTER)
        with_icon(self.watch_retry, "sd-retry-symbolic")  # D-521
        self.watch_retry.add_css_class("flat")
        self.watch_retry.add_css_class("sd-link")
        self.watch_retry.connect("clicked", lambda *_args: core.shares.rescan_shares())
        watch_box.append(self.watch_retry)
        self.watch_box = watch_box
        files_tools.append(watch_box)
        self.compact_labels.append((watch_box, self.watch_label))
        sdlayout.connect_compact(self.on_compact_changed)

        for container in (files_tools,):
            child = container.get_first_child()

            while child is not None:
                if not isinstance(child, Gtk.Separator):
                    child.set_valign(Gtk.Align.CENTER)

                child = child.get_next_sibling()

        self.container.append(top_bar)
        self.container.append(self.stack)

        # No shared folders yet: an empty page with «Add Folder» instead of two empty cards (D-332)
        self.files_stack = Gtk.Stack(vexpand=True)
        files_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        # D-622 (D-500): the health of your collection is a strip at the top of the folder's box (under its
        # path), so the boxes start at the same height as in every section
        self._build_health_banner()
        files_page.append(self._build_files_view())
        self.files_stack.add_named(files_page, "files")
        add_button = Gtk.Button(child=self._icon_and_label("sd-folder-add-symbolic", _("Add folder")))
        add_button.add_css_class("suggested-action")
        add_button.connect("clicked", self.on_add_folder)
        no_folders = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(no_folders, "sd-card")
        no_folders.append(self._create_empty_state(
            "sd-shared-folder-symbolic", _("You don't share any folders yet"),
            _("Share your music folders. You choose what's open to everyone and what's locked."), button=add_button))
        self.files_stack.add_named(no_folders, "empty")
        self.stack.add_named(self.files_stack, "files")

        for event_name, callback in (
            ("access-request-added", self._requests_changed),
            ("access-request-removed", self._requests_changed),
            ("shares-ready", self._shares_ready),
            ("shares-scanning", self._shares_scanning)
        ):
            events.connect(event_name, callback)

    def destroy(self):
        """The window calls it when the program closes. Without it, closing stopped halfway."""

    def show_files_view(self):
        """Back to the folder you were in (D-772): the tree marks it again and the list shows it."""

        if self.access_view is None:
            return

        self.access_view = None
        self.content_stack.set_visible_child_name("folder")
        self._mark_access_nav()

        for position, (_depth, folder_path, _is_locked) in enumerate(self.folder_paths):
            if folder_path == self.current_folder:
                self.folder_selection.set_selected(position)
                break

    def show_access_view(self, view_id):
        """D-772: Requests, Users or Groups, chosen under the folder tree. The list goes in the middle box and what
        you choose in it on the right, in the 360 px pane, as a folder and its details (D-734)."""

        self.access_view = view_id
        self.content_stack.set_visible_child_name("access")
        self._mark_access_nav()
        # As File Explorer: what you're looking at is marked in one place only
        self.folder_selection.set_selected(Gtk.INVALID_LIST_POSITION)
        self.new_group_button.set_visible(view_id == "groups")
        self.rules_button.set_visible(view_id == "requests")
        self._update_access_title()
        self._show_access_detail()

    def _mark_access_nav(self):

        for view_id, row in self.access_nav_rows.items():
            if view_id == self.access_view:
                row.add_css_class("sd-current")
            else:
                row.remove_css_class("sd-current")

    def on_access_nav_activated(self, _list_box, row):
        self.show_access_view(row.sd_view)

    def _set_access_nav_count(self, view_id, number):
        """The badge beside Requests, as Social's «Message requests», only when it's more than 0 (D-551 (6),
        D-787)."""

        row = self.access_nav_rows.get(view_id)

        if row is not None:
            row.sd_count.set_text(humanize(number))
            row.sd_count.set_visible(number > 0)

    def sd_get_place_state(self):
        """D-517: back comes to the same view (a folder, or Requests, Users or Groups)."""
        return self.access_view or "files"

    def sd_show_place_state(self, state):

        if state in self.access_nav_rows:
            self.show_access_view(state)
        else:
            self.show_files_view()

    def show_requests(self, request_page=None):

        if request_page == "rules":
            # D-708: the automatic rules are in Settings › Shared folders
            self.on_show_rules()
            return

        self.show_access_view("requests")

    def on_focus(self, *_args):

        self.refresh()
        return True

    def refresh(self):

        if GTK_API_VERSION < 4:
            return

        self.refresh_folders()
        self.refresh_files()
        self.refresh_access()
        self.refresh_requests()
        self.update_health()

    def _shares_ready(self, successful):

        self.update_watch_state(successful)

        if self.window.current_page_id == self.page.id:
            self.refresh()

    def _shares_scanning(self, folder_count=None):

        self.watch_dot.set_visible(False)
        self.watch_spinner.set_visible(True)
        self.watch_spinner.set_spinning(True)
        self.watch_retry.set_visible(False)
        self.watch_dot.remove_css_class("sd-status-error")
        self.watch_box.set_tooltip_text(None)
        self.watch_label.set_label(
            ngettext("Rescanning… %(num)s folder", "Rescanning… %(num)s folders", folder_count)
            % {"num": humanize(folder_count)} if folder_count else _("Rescanning…"))

    def update_watch_state(self, successful):
        """U-9: «● Automatic rescan» in green, or in red with the reason when the last rescan failed."""

        self.watch_spinner.set_spinning(False)
        self.watch_spinner.set_visible(False)
        self.watch_dot.set_visible(True)

        error = "" if successful else (core.shares.last_scan_error or _("We couldn't read your shared folders."))

        if successful:
            self.watch_dot.remove_css_class("sd-status-error")
            self.watch_label.set_label(_("Automatic rescan"))
            self.watch_box.set_tooltip_text(None)
        else:
            self.watch_dot.add_css_class("sd-status-error")
            self.watch_label.set_label(_("Rescan failed"))
            self.watch_box.set_tooltip_text(error)

        self.watch_retry.set_visible(not successful)

    def _requests_changed(self, *_args):
        self.refresh_requests()
        self.refresh_access()

    # Files and locks #

    def _build_files_view(self):

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, position=int(256 * get_ui_scale()),
                          wide_handle=True)
        paned.add_css_class("sd-myshares-paned")

        # Folder tree (shared folders and their subfolders)
        self.folder_store = Gtk.StringList()
        self.folder_selection = Gtk.SingleSelection(model=self.folder_store, autoselect=False,
                                                    can_unselect=True)  # D-772: nothing marked while in Access
        self.folder_selection.connect("notify::selected", self.on_folder_selected)

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._setup_folder_row)
        factory.connect("bind", self._bind_folder_row)

        folder_list = Gtk.ListView(model=self.folder_selection, factory=factory)
        # U-6: type to jump to a folder, as in File Explorer
        sdlayout.add_type_ahead(
            folder_list, lambda: len(self.folder_paths),
            lambda position: os.path.basename(self.folder_paths[position][1].rstrip(os.sep)),
            lambda position: folder_list.scroll_to(
                position, Gtk.ListScrollFlags.FOCUS | Gtk.ListScrollFlags.SELECT, None))
        folder_list.add_css_class("navigation-sidebar")
        folder_list.add_css_class("sd-folder-tree")
        folder_scroll = Gtk.ScrolledWindow(child=folder_list, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           vexpand=True)

        # «Cerca a les teves comparticions  Ctrl+F»
        # Repàs b3942a4: short enough for the 256 px column in every language (it was cut: «Cerca a les teves
        # carpetes co…»); the tooltip keeps the whole sentence
        self.folder_search_entry = Gtk.SearchEntry(placeholder_text=_("Search the folders"), hexpand=True)
        self.folder_search_entry.add_css_class("sd-panel-search")
        self.folder_search_entry.connect("search-changed", self.on_folder_search_changed)
        self.folder_search_entry.set_search_delay(250)  # D-564: the filter reads the disk; not at every key
        # D-625: the field sits in the 48 px header of the box (8 + 32 + 8), as the path bar beside it
        folder_search = Gtk.Overlay(child=self.folder_search_entry, margin_start=12, margin_end=12, margin_top=8)
        search_hint = Gtk.Label(label=_("Ctrl+F"), halign=Gtk.Align.END, valign=Gtk.Align.CENTER, margin_end=12,
                                can_target=False)
        search_hint.add_css_class("sd-shortcut-hint")
        folder_search.add_overlay(search_hint)
        # Coherència 17-12 (7): no «Ctrl+F» written inside any field (only this one, Transfers' and Browse's had it):
        # the shortcut is in the tooltip, as every shortcut of the program (U-2) and as File Explorer's field
        search_hint.set_visible(False)
        self.folder_search_entry.set_tooltip_text(sdlayout.with_shortcut(_("Search your shared folders"), "Ctrl+F"))
        Accelerator("<Primary>f", self.container, self.on_folder_search_accelerator)

        # D-554: no «ⓘ How do locks work?» line always there (D-502): a teaching tip explains it the first time
        # the lock bar shows, and the same words stay as the tooltip of «Hidden»
        help_text = _("Locked: everyone can see it and ask you for access. Hidden: only people with access "
                      "can see it.")

        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                           visible=config.sections["souldigger"].get("myshares_show_tree", True))
        add_css_class(left_box, "sd-card")
        self.tree_card = left_box
        # D-775: Requests · Users · Groups on top, as Social's list; then the field and the tree it filters, the
        # field 16 px under the line, as the title of a section of Social (D-514: in a side panel it stays open)
        left_box.append(self._build_access_nav())
        folder_search.set_margin_top(16)
        left_box.append(folder_search)
        folder_scroll.set_margin_top(8)
        left_box.append(folder_scroll)
        paned.set_start_child(left_box)
        paned.set_shrink_start_child(False)

        # Contents of the selected folder
        self.file_store = Gtk.StringList()
        self.file_selection = Gtk.MultiSelection(model=self.file_store)
        self.file_selection.connect("selection-changed", self.on_file_selection_changed)

        self.file_view = Gtk.ColumnView(model=self.file_selection, show_column_separators=False,
                                        show_row_separators=True, reorderable=False,
                                        enable_rubberband=True)

        # Checkboxes, as in the mockup: they follow the row selection
        self.bound_checks = {}
        check_factory = Gtk.SignalListItemFactory()
        check_factory.connect("setup", self._setup_check_cell)
        check_factory.connect("bind", self._bind_check_cell)
        check_factory.connect("unbind", self._unbind_check_cell)
        self.check_column = Gtk.ColumnViewColumn(factory=check_factory)
        self.file_view.append_column(self.check_column)

        self.file_columns = {}

        for title, key, expand in (
            (_("Name"), "name", True),
            (_("Size"), "size", False),
            (_("Origin"), "origin", False),
            (_("Who can download it"), "who", True),
            ("", "chevron", False)
        ):
            column_factory = Gtk.SignalListItemFactory()
            column_factory.connect("setup", self._setup_cell)
            column_factory.connect("bind", self._bind_file_cell, key)
            column = Gtk.ColumnViewColumn(title=title, factory=column_factory, expand=expand)
            self.file_view.append_column(column)
            self.file_columns[key] = column

        # D-566: a discreet «›» at the end of each folder row says you can go into it, as in Windows Settings
        self.file_columns["chevron"].set_fixed_width(36)

        self.file_view.connect("activate", self.on_file_activated)
        sdlayout.add_type_ahead(
            self.file_view, lambda: len(self.file_rows), lambda position: self.file_rows[position]["name"],
            lambda position: self.file_view.scroll_to(
                position, None, Gtk.ListScrollFlags.FOCUS | Gtk.ListScrollFlags.SELECT, None))
        file_scroll = Gtk.ScrolledWindow(child=self.file_view, vexpand=True)
        add_unselect_on_empty_click(file_scroll, self.file_selection)

        # Bottom bar: «Posa candau»
        self.selection_label = _label(css_classes=("heading",), ellipsize=False)
        # D-709 (Víctor, 15-12): «🔒 Lock ▾ · Who has access… N · ✎». One drop-down with the three degrees of
        # the lock, and the people and groups of what you chose in a panel of its own, as «Manage access» in
        # OneDrive. Gone: the trash («Remove all access», it looked like deleting files), the «Hidden» switch
        # (a third degree of the lock, not a separate thing), «A group…» and the open lock
        lock_content = Gtk.Box(spacing=6)
        self.lock_icon = Gtk.Image(icon_name="sd-lock-symbolic")
        self.lock_state_label = _label(_("Lock"), ellipsize=False)
        lock_content.append(self.lock_icon)
        lock_content.append(self.lock_state_label)
        lock_content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic"))
        self.lock_button = Gtk.MenuButton(child=lock_content, tooltip_text=help_text)
        self.lock_popover = Gtk.Popover(position=Gtk.PositionType.TOP)
        self.lock_popover.connect("show", self.on_lock_popover_show)
        self.lock_button.set_popover(self.lock_popover)
        self.lock_choices = {}
        self._build_lock_popover()
        TeachingTip("locks", self.lock_button, _("How do locks work?"), help_text).show_when_mapped()

        access_content = Gtk.Box(spacing=6)
        access_content.append(Gtk.Image(icon_name="sd-fl-people-team-symbolic"))
        access_label = _label(_("Who has access…"), ellipsize=False)
        access_content.append(access_label)
        self.access_count_label = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
        self.access_count_label.add_css_class("sd-subtab-count")
        access_content.append(self.access_count_label)
        self.access_button = Gtk.MenuButton(child=access_content)
        self.access_popover = Gtk.Popover(position=Gtk.PositionType.TOP)
        self.access_popover.connect("show", self.on_access_popover_show)
        self.access_button.set_popover(self.access_popover)

        # D-545: Narrator reads the names also in a narrow window, where the words are hidden
        sdkeyboard.set_name(self.lock_button, _("Lock"))
        sdkeyboard.set_name(self.access_button, _("Who has access…"))

        self.note_button = Gtk.Button(
            child=Gtk.Image(icon_name="sd-edit-symbolic"), css_classes=["flat"],
            tooltip_text=_("Public note…") + "\n" + _("Only people who use Digsikah can see it"))
        self.note_button.connect("clicked", self.on_note_clicked)
        self.note_popover = Gtk.Popover(position=Gtk.PositionType.TOP)
        self.note_popover.set_parent(self.note_button)

        self.action_bar = Gtk.Box(spacing=6)
        self.action_bar.add_css_class("toolbar")
        self.action_bar.add_css_class("sd-lock-bar")
        self.compact_labels += [(self.access_button, access_label)]
        spacer = Gtk.Box(hexpand=True)

        commands = (self.lock_button, self.access_button, self.note_button)

        for widget in (self.selection_label, spacer, *commands):
            self.action_bar.append(widget)

        # D-551 (4), D-553 (3): with nothing selected the bar says what's in the folder («11 folders») and the
        # commands are greyed out until you select something (coherència 17-12)
        self.contextual_commands = sdlayout.ContextualCommands(commands, self.selection_label)

        # «Mira-ho com…» (D-028): how someone else sees this folder. Only for looking.
        self.preview_bar = Gtk.Box(spacing=12, visible=False)
        self.preview_bar.add_css_class("sd-preview-bar")
        self.preview_bar.append(Gtk.Image(icon_name="sd-eye-symbolic"))
        self.preview_bar.append(_label(_("You're seeing it as"), ellipsize=False))
        self.preview_dropdown = Gtk.DropDown(model=Gtk.StringList())
        self.preview_dropdown.connect("notify::selected", self.on_preview_person_changed)
        self.preview_bar.append(self.preview_dropdown)
        self.preview_hint = _label(css_classes=("dim-label",))
        self.preview_hint.set_hexpand(True)
        self.preview_bar.append(self.preview_hint)
        back_button = Gtk.Button(label=_("Back to your view"))
        with_icon(back_button, "sd-arrow-left-symbolic")  # D-521
        add_css_class(back_button, "sd-back-arrow")  # D-825: the arrow narrows while pressed
        back_button.connect("clicked", self.on_preview_back)
        self.preview_bar.append(back_button)

        (path_box, self.tree_button, self.back_button, self.up_button, self.crumb_box,
         self.path_hint) = self._build_path_box(left_box.get_visible())
        sdlayout.add_header_reference(path_box)  # D-546: its bottom line is the line of the screen

        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        add_css_class(right_box, "sd-card")
        right_box.append(path_box)
        right_box.append(self.health_banner)
        right_box.append(self.preview_bar)
        # A folder with nothing inside: a short explanation instead of an empty table (D-360)
        self.file_list_stack = Gtk.Stack(vexpand=True)
        self.file_list_stack.add_named(file_scroll, "files")
        self.file_list_stack.add_named(self._create_empty_state(
            "sd-folder-symbolic", _("This folder is empty"),
            _("Put music in it and it will be shared on its own: rescanning is automatic.")), "empty")
        self.file_list_stack.add_named(self._create_empty_state(
            "sd-eye-off-symbolic", _("They don't see anything here"),
            _("Everything in this folder is hidden from this person.")), "empty-preview")
        right_box.append(self.file_list_stack)
        right_box.append(sdlayout.shrinkable(self.action_bar))
        right_box.set_hexpand(True)

        # D-734 (Víctor, 16-12): a details pane on the right, as File Explorer's. With nothing selected it
        # says where your locks are; with one thing selected, its details, its lock and who has access
        files_area = Gtk.Box(spacing=12, hexpand=True)
        files_area.append(right_box)
        files_area.append(sdlayout.side_column(self._build_details_pane(), FILES_MIN_WIDTH))

        # D-772: the folder, or the list of Access chosen under the tree, in the same place
        self.content_stack = Gtk.Stack(hexpand=True, vexpand=True, hhomogeneous=False, interpolate_size=False)
        self.content_stack.add_named(files_area, "folder")
        self.content_stack.add_named(self._build_access_page(), "access")
        paned.set_end_child(self.content_stack)

        self.folder_paths = []
        self.file_rows = []
        self._update_action_bar()
        return paned

    def _build_path_box(self, tree_visible):

        path_box = Gtk.Box(spacing=8)

        # As File Explorer and Browse (D-379): show or hide the tree, ← back, ↑ to the folder above,
        # and a path where each part opens that folder
        nav_box = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        tree_button = Gtk.ToggleButton(icon_name="sd-panel-left-symbolic", active=tree_visible,
                                       tooltip_text=_("Show the folder tree"))
        back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", tooltip_text=_("Back (Alt+Left)"),
                                 sensitive=False)
        add_css_class(back_button, "sd-back-arrow")  # D-825: the arrow narrows while pressed
        up_button = Gtk.Button(icon_name="sd-arrow-up-symbolic",
                               tooltip_text=_("Up to the folder above (Alt+Up)"), sensitive=False)

        for button in (tree_button, back_button, up_button):
            button.add_css_class("flat")
            button.add_css_class("sd-icon-button")
            nav_box.append(button)

        tree_button.connect("toggled", self.on_tree_toggled)
        back_button.connect("clicked", self.on_back)
        up_button.connect("clicked", self.on_up)
        Accelerator("<Alt>Left", self.container, self.on_back)
        Accelerator("<Alt>Up", self.container, self.on_up)
        Accelerator("BackSpace", self.file_view, self.on_up)
        path_box.append(nav_box)

        crumb_box = Gtk.Box(spacing=0, hexpand=True, valign=Gtk.Align.CENTER)
        add_css_class(crumb_box, "sd-path-bar")
        path_box.append(crumb_box)
        path_hint = _label(_("Select the checkboxes to choose more than one"), css_classes=("dim-label",))
        path_hint.set_xalign(1)
        path_box.append(path_hint)

        path_hint.set_visible(False)  # not in the mockup; the checkboxes say it

        # D-551 (5): a filter chip on the right of the path: a flat list of everything with a lock
        locked_content = Gtk.Box(spacing=6)
        locked_content.append(Gtk.Image(icon_name="sd-lock-symbolic"))
        locked_content.append(Gtk.Label(label=_("With a lock")))
        self.locked_count_label = Gtk.Label()
        self.locked_count_label.add_css_class("sd-t2")
        locked_content.append(self.locked_count_label)
        self.locked_button = Gtk.ToggleButton(child=locked_content, valign=Gtk.Align.CENTER, visible=False,
                                              tooltip_text=_("Everything you've locked, in one list"))
        self.locked_button.add_css_class("sd-chip")
        self.locked_button.connect("toggled", self.on_locked_toggled)
        # D-734: the chip is gone from sight (the details pane says it all and shows the flat list); the toggle
        # stays as the switch of that list
        path_box.append(self.locked_button)

        # D-734: show or hide the details pane, as the same button in File Explorer; a mirror of the tree's
        self.details_button = Gtk.ToggleButton(
            icon_name="sd-panel-right-symbolic", valign=Gtk.Align.CENTER,
            active=config.sections["souldigger"].get("myshares_show_details", True),
            tooltip_text=_("Show the details pane"))
        self.details_button.add_css_class("flat")
        self.details_button.add_css_class("sd-icon-button")
        sdkeyboard.set_name(self.details_button, _("Show the details pane"))
        self.details_button.connect("toggled", self.on_details_toggled)
        path_box.append(self.details_button)
        path_box.add_css_class("sd-breadcrumb-bar")
        return path_box, tree_button, back_button, up_button, crumb_box, path_hint

    def _setup_folder_row(self, _factory, list_item):

        box = Gtk.Box(spacing=6)
        expander = Gtk.Image(icon_name="sd-chevron-right-symbolic")
        expander.add_css_class("sd-tree-expander")
        expander_click = Gtk.GestureClick()
        expander.add_controller(expander_click)
        expander.sd_gesture = expander_click
        icon = Gtk.Image(icon_name="sd-folder-symbolic")
        label = _label()
        label.set_hexpand(True)
        label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)  # U-3: long paths are cut in the middle
        lock_icon = Gtk.Image(icon_name="sd-lock-symbolic")
        lock_icon.add_css_class("sd-tree-lock")
        box.append(expander)
        box.append(icon)
        box.append(label)
        box.append(lock_icon)

        right_click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        right_click.connect("pressed", self.on_folder_row_pressed, list_item)
        box.add_controller(right_click)
        list_item.set_child(box)

    def _bind_folder_row(self, _factory, list_item):

        depth, folder_path, mode = self.folder_paths[list_item.get_position()]
        box = list_item.get_child()
        expander, _icon, label, lock_icon = list(box)
        has_children, expanded = self.folder_expanders.get(folder_path, (False, False))
        expander.set_opacity(1 if has_children else 0)
        expander.set_from_icon_name("sd-chevron-down-symbolic" if expanded else "sd-chevron-right-symbolic")
        expander.sd_folder_path = folder_path

        if not getattr(expander, "sd_connected", False):
            expander.sd_gesture.connect("pressed", self.on_expander_clicked)
            expander.sd_connected = True

        box.set_margin_start(depth * 16)

        # D-551 (1): the short name («BASS»), and the whole path under the pointer
        name = os.path.basename(folder_path.rstrip(os.sep)) or folder_path
        box.set_tooltip_text(folder_path)

        # D-564: while filtering, the text that matches is highlighted, and the folders above it are grey
        query = self.folder_search_entry.get_text().strip()
        match = self.folder_matches.get(folder_path)

        if match == "match" and query:
            start = name.casefold().find(query.casefold())
            end = start + len(query)
            label.set_markup(GLib.markup_escape_text(name[:start]) + "<b>" + GLib.markup_escape_text(name[start:end])
                             + "</b>" + GLib.markup_escape_text(name[end:]))
        else:
            label.set_text(name)

        if match == "parent":
            label.add_css_class("dim-label")
        else:
            label.remove_css_class("dim-label")
        lock_icon.set_visible(mode != PathMode.PUBLIC)
        lock_icon.set_from_icon_name(
            "sd-eye-off-symbolic" if mode == PathMode.INVISIBLE else "sd-lock-symbolic")
        lock_icon.set_tooltip_text(_("Hidden") if mode == PathMode.INVISIBLE else _("Locked"))

    def _setup_check_cell(self, _factory, list_item):

        check = Gtk.CheckButton(valign=Gtk.Align.CENTER)
        check.add_css_class("sd-row-check")  # Víctor (16-12): 16 px, with air above and below in a 24 px row
        check.handler = check.connect("toggled", self.on_check_toggled, list_item)
        list_item.set_child(check)

    def _bind_check_cell(self, _factory, list_item):

        position = list_item.get_position()
        check = list_item.get_child()
        check.handler_block(check.handler)
        check.set_active(self.file_selection.is_selected(position))
        check.handler_unblock(check.handler)
        self.bound_checks[position] = check

    def _unbind_check_cell(self, _factory, list_item):

        position = list_item.get_position()

        if self.bound_checks.get(position) is list_item.get_child():
            del self.bound_checks[position]

    def on_check_toggled(self, check, list_item):

        position = list_item.get_position()

        if check.get_active():
            self.file_selection.select_item(position, False)
        else:
            self.file_selection.unselect_item(position)

    def _sync_checks(self):

        for position, check in self.bound_checks.items():
            check.handler_block(check.handler)
            check.set_active(self.file_selection.is_selected(position))
            check.handler_unblock(check.handler)

    def _setup_cell(self, _factory, list_item):

        box = Gtk.Box(spacing=6)

        # Right click: the same as the bar below, for that row (PC review of 2f251d1, R5)
        right_click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        right_click.connect("pressed", self.on_file_row_pressed, list_item)
        box.add_controller(right_click)
        # D-709: a click on «Who can download it» opens «Who has access…» for that row
        who_click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
        who_click.connect("released", self.on_who_cell_clicked, list_item)
        box.add_controller(who_click)
        box.sd_is_who = False
        box.append(Gtk.Image())
        box.append(_label())

        note_icon = Gtk.Image(icon_name="sd-edit-symbolic", visible=False)
        note_icon.add_css_class("accent")
        box.append(note_icon)

        chip = Gtk.Box(spacing=4, visible=False, valign=Gtk.Align.CENTER)
        chip.add_css_class("sd-chip")
        chip.append(Gtk.Image(icon_name="sd-eye-off-symbolic"))
        chip.append(Gtk.Label(label=_("hidden")))
        box.append(chip)
        list_item.set_child(box)

    def _bind_file_cell(self, _factory, list_item, key):

        row = self.file_rows[list_item.get_position()]
        box = list_item.get_child()
        icon, label, note_icon, chip = list(box)
        box.sd_is_who = key == "who" and self.preview_as is None
        box.set_cursor_from_name("pointer" if box.sd_is_who else None)
        box.set_tooltip_text(_("Who has access…") if box.sd_is_who else None)
        icon.set_visible(False)
        chip.set_visible(False)
        note_icon.set_visible(False)
        label.remove_css_class("accent")

        if key == "name":
            icon.set_from_icon_name("sd-folder-symbolic" if row["is_folder"] else "sd-document-symbolic")
            icon.set_visible(True)
            label.set_text(row["name"])

            if row["is_folder"]:
                label.add_css_class("sd-folder-name")
            else:
                label.remove_css_class("sd-folder-name")
            note_icon.set_visible(bool(row["note"]))
            note_icon.set_tooltip_text(row["note"])

        elif key == "size":
            label.set_text("—" if row["size"] is None else human_size(row["size"]))

        elif key == "origin":
            label.set_text(row["origin"])

        elif key == "chevron":
            # D-566: folders you can go into
            label.set_text("")
            icon.set_from_icon_name("sd-chevron-right-symbolic")
            icon.set_visible(row["is_folder"])
            icon.add_css_class("sd-row-chevron")

        elif key == "who":
            label.set_text(row["who"])

            if row.get("locked_inside") and self.preview_as is None:
                label.set_text(ngettext("Everyone · %(num)s with a lock inside",
                                        "Everyone · %(num)s with a lock inside", row["locked_inside"])
                               % {"num": humanize(row["locked_inside"])})

            if row["locked_look"]:
                icon.set_from_icon_name("sd-lock-symbolic")
                icon.set_visible(True)
                label.add_css_class("accent")
                chip.set_visible(row["mode"] == PathMode.INVISIBLE and self.preview_as is None)

    def refresh_folders(self):

        selected_path = self.current_folder
        database = _get_database()
        self.folder_paths = []
        self.root_paths = []
        self.folder_expanders = {}
        self.folder_matches = {}
        query = self.folder_search_entry.get_text().strip().casefold()

        if not query:
            self._subfolder_cache.clear()
            self._match_cache.clear()

        for shares in core.shares.get_shared_folders():
            for _virtual_name, root_path, *_unused in shares:
                self.root_paths.append(root_path)
                self._add_folder_rows(root_path, 0, database, query)

        self.folder_store.splice(0, self.folder_store.get_n_items(), [path for _depth, path, _l in self.folder_paths])
        self.files_stack.set_visible_child_name("files" if self.root_paths else "empty")

        if self.access_view is not None:
            # In Access nothing in the tree is marked; the folder comes back when you go back (D-772)
            self.folder_selection.set_selected(Gtk.INVALID_LIST_POSITION)

            if self.current_folder is None and self.folder_paths:
                self.current_folder = self.folder_paths[0][1]
            return

        for position, (_depth, folder_path, _is_locked) in enumerate(self.folder_paths):
            if folder_path == selected_path:
                self.folder_selection.set_selected(position)
                break
        else:
            if self.folder_paths and not query:
                self.folder_selection.set_selected(0)
                self.current_folder = self.folder_paths[0][1]

    def _is_expanded(self, folder_path):
        """Only what you opened yourself. Opening or closing a folder doesn't depend on which one is selected."""
        return folder_path in self.expanded_paths

    def _get_subfolders(self, folder_path, depth):
        """The subfolders of a folder (6 levels at most). While you filter, they're read from the disk once."""

        if depth >= 6:
            return []

        subfolders = self._subfolder_cache.get(folder_path)

        if subfolders is not None:
            return subfolders

        try:
            with os.scandir(encode_path(folder_path, prefix=False)) as entries:
                subfolders = sorted(
                    (entry.name.decode("utf-8", "replace") for entry in entries
                     if entry.is_dir() and not entry.name.startswith(b".")), key=natural_sort_key
                )

        except OSError:
            subfolders = []

        self._subfolder_cache[folder_path] = subfolders
        return subfolders

    def _has_match(self, folder_path, depth, query):
        """Whether the folder or any folder inside it has the text of the filter in its name."""

        key = (folder_path, query)
        found = self._match_cache.get(key)

        if found is None:
            found = (query in os.path.basename(folder_path.rstrip(os.sep)).casefold()
                     or any(self._has_match(os.path.join(folder_path, name), depth + 1, query)
                            for name in self._get_subfolders(folder_path, depth)))
            self._match_cache[key] = found

        return found

    def _add_folder_rows(self, folder_path, depth, database, query=""):
        """D-564 (as File Explorer and the tree of Browse): with a filter, a folder that matches shows with the
        folders above it (grey), and opens and closes as usual, whether its subfolders match or not; a folder
        that neither matches nor has anything inside that matches is hidden."""

        if query and not self._has_match(folder_path, depth, query):
            return

        mode = PathMode.PUBLIC

        if database is not None:
            mode = database.get_effective_rule(folder_path)[1]

        subfolders = self._get_subfolders(folder_path, depth)
        matches = bool(query) and query in os.path.basename(folder_path.rstrip(os.sep)).casefold()

        if query and not matches:
            # Only on the way to a match: open, unless you closed it
            expanded = folder_path not in self.filter_collapsed
            self.folder_matches[folder_path] = "parent"
        else:
            expanded = self._is_expanded(folder_path)
            self.folder_matches[folder_path] = "match" if matches else None

        self.folder_paths.append((depth, folder_path, mode))
        self.folder_expanders[folder_path] = (bool(subfolders), expanded)

        if not expanded:
            return

        # Inside a folder that matches, everything shows, as without a filter
        inner_query = "" if matches else query

        for name in subfolders:
            self._add_folder_rows(os.path.join(folder_path, name), depth + 1, database, inner_query)

    def on_folder_search_changed(self, *_args):
        self.filter_collapsed.clear()
        self.refresh_folders()

    def on_folder_search_accelerator(self, *_args):

        if self.stack.get_visible_child_name() != "files":
            return False

        # The search field is above the tree: show it again (D-379)
        self.tree_button.set_active(True)
        self.folder_search_entry.grab_focus()
        return True

    def on_expander_clicked(self, gesture, _num_p, _pos_x, _pos_y):

        folder_path = gesture.get_widget().sd_folder_path
        _has_children, expanded = self.folder_expanders.get(folder_path, (False, False))

        if self.folder_matches.get(folder_path) == "parent":
            # D-564: a grey folder on the way to a match closes and opens only while you filter
            if expanded:
                self.filter_collapsed.add(folder_path)
            else:
                self.filter_collapsed.discard(folder_path)

            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.refresh_folders()
            return

        if expanded:
            self.expanded_paths.discard(folder_path)
        else:
            self.expanded_paths.add(folder_path)

        if config.sections["souldigger"]["myshares_tree"] == "remember":
            config.sections["souldigger"]["myshares_expanded"] = sorted(self.expanded_paths)
            config.write_configuration()

        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.refresh_folders()

    @staticmethod
    def _create_folder_menu(folder_path):

        menu = Gio.Menu()

        for label, action_name in ((_("Open in File Manager"), "myshares.open-folder"),
                                   (_("Stop sharing this folder…"), "myshares.stop-sharing")):
            item = Gio.MenuItem.new(label, None)
            item.set_action_and_target_value(action_name, GLib.Variant("s", folder_path))
            menu.append_item(item)

        return menu

    def _update_root_menu(self, menu_button):

        root_path = self._get_root_path(self.current_folder)
        menu_button.set_menu_model(self._create_folder_menu(root_path) if root_path else None)

    def on_folder_row_pressed(self, gesture, _num_press, pos_x, pos_y, list_item):
        """Right click on a shared folder of the tree: the same menu as the folder button."""

        position = list_item.get_position()

        if position == Gtk.INVALID_LIST_POSITION or position >= len(self.folder_paths):
            return

        folder_path = self.folder_paths[position][1]

        if folder_path in self.root_paths:
            menu = self._create_folder_menu(folder_path)
        else:
            # A folder inside: open it; its lock is set in the list, as for files
            menu = Gio.Menu()
            item = Gio.MenuItem.new(_("Open in File Manager"), None)
            item.set_action_and_target_value("myshares.open-folder", GLib.Variant("s", folder_path))
            menu.append_item(item)

        widget = gesture.get_widget()
        popover = Gtk.PopoverMenu(menu_model=menu, has_arrow=False,
                                  halign=Gtk.Align.START)
        popover.set_parent(widget)
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = int(pos_x), int(pos_y), 1, 1
        popover.set_pointing_to(rectangle)
        popover.connect("closed", lambda *_args: GLib.idle_add(popover.unparent))
        popover.popup()

    def on_who_cell_clicked(self, gesture, _num_press, _pos_x, _pos_y, list_item):

        position = list_item.get_position()

        if (not gesture.get_widget().sd_is_who or position == Gtk.INVALID_LIST_POSITION
                or position >= len(self.file_rows)):
            return

        if not self.file_selection.is_selected(position):
            self.file_selection.select_item(position, True)

        GLib.idle_add(self.show_access_panel)

    def on_file_row_pressed(self, gesture, _num_press, pos_x, pos_y, list_item):

        position = list_item.get_position()

        if position == Gtk.INVALID_LIST_POSITION or position >= len(self.file_rows):
            return

        if not self.file_selection.is_selected(position):
            self.file_selection.select_item(position, True)

        database = _get_database()

        if database is None:
            return

        selected_paths = self._get_selected_paths()
        modes = [database.get_effective_rule(path)[1] for path in selected_paths]
        row = self.file_rows[position]

        menu = Gio.Menu()
        section = Gio.Menu()
        open_path = row["path"] if row["is_folder"] else os.path.dirname(row["path"])
        item = Gio.MenuItem.new(_("Open in File Manager"), None)
        item.set_action_and_target_value("myshares.open-folder", GLib.Variant("s", open_path))
        section.append_item(item)

        if self._is_playable(row):
            # The small player (D-092, D-420): only if it's on in Settings
            item = Gio.MenuItem.new(_("Play"), None)
            item.set_action_and_target_value("app.sd-play-file", GLib.Variant("s", row["path"]))
            item.set_attribute_value("accel", GLib.Variant("s", "<Primary>space"))
            section.append_item(item)

        if not row["is_folder"] and sdspectrogram.can_show(row["path"]):
            # With the FLAC Detective add-on (D-432)
            item = Gio.MenuItem.new(_("View spectrogram"), None)
            item.set_action_and_target_value("app.sd-spectrogram", GLib.Variant("s", row["path"]))
            section.append_item(item)

        menu.append_section(None, section)

        section = Gio.Menu()

        # D-709: the three degrees of the lock, as the drop-down of the bar, and the access panel
        uniform_mode = modes[0] if len(set(modes)) == 1 else None

        for mode, title, action_name in ((PathMode.PUBLIC, _("Open to everyone"), "myshares.unlock"),
                                         (PathMode.LOCKED, _("On request"), "myshares.lock"),
                                         (PathMode.INVISIBLE, _("Hidden"), "myshares.invisible")):
            if mode != uniform_mode:
                section.append(title, action_name)

        section.append(_("Who has access…"), "myshares.access-panel")
        menu.append_section(None, section)

        if len(selected_paths) == 1:
            section = Gio.Menu()
            section.append(_("Public note…"), "myshares.note")
            menu.append_section(None, section)

        widget = gesture.get_widget()
        popover = Gtk.PopoverMenu(menu_model=menu, has_arrow=False, halign=Gtk.Align.START)
        popover.set_parent(widget)
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = int(pos_x), int(pos_y), 1, 1
        popover.set_pointing_to(rectangle)
        popover.connect("closed", lambda *_args: GLib.idle_add(popover.unparent))
        popover.popup()

    def on_make_invisible_action(self, *_args):
        self._apply_lock(PermissionLevel.TRUSTED, keep_invisible=False)

    def on_make_visible_action(self, *_args):
        self._apply_lock(PermissionLevel.BUDDY, keep_invisible=False)

    @staticmethod
    def on_open_folder_action(_action, parameter):
        open_folder_path(parameter.get_string())

    def on_stop_sharing_action(self, _action, parameter):
        """Stop sharing a folder (D-313). Nothing is deleted from the computer, and the locks and accesses
        stay saved: if you share the folder again, they are back."""

        folder_path = parameter.get_string()

        def on_response(*_args):
            if core.shares.remove_share(folder_path):
                config.write_configuration()
                core.shares.rescan_shares()

        OptionDialog(
            application=self.window.application,
            title=_("Stop Sharing This Folder?"),
            message=_("People won't see “%s” anymore. Nothing is deleted from your computer, and if you share it "
                      "again, its locks and access permissions will still be there.") % folder_path,
            buttons=[("cancel", _("_Cancel")), ("ok", _("Stop sharing"))],
            destructive_response_id="ok",
            callback=on_response
        ).present()

    def _add_shared_folders(self, folder_paths):
        check_personal_documents(self.window.application, folder_paths,
                                 lambda: self._add_shared_folders_checked(folder_paths))

    @staticmethod
    def _add_shared_folders_checked(folder_paths):

        added = False

        for folder_path in folder_paths:
            added = bool(core.shares.add_share(folder_path)) or added

        if added:
            config.write_configuration()
            core.shares.rescan_shares()

    def on_add_folder(self, *_args):

        FolderChooser(
            application=self.window.application,
            title=_("Add folder"),
            callback=lambda selected, _data: self._add_shared_folders(selected),
            select_multiple=True
        ).present()

    def _get_root_path(self, folder_path):

        for root_path in getattr(self, "root_paths", ()):
            if folder_path and (folder_path == root_path or folder_path.startswith(root_path.rstrip(os.sep) + os.sep)):
                return root_path

        return None

    def on_folder_selected(self, selection, _param):

        position = selection.get_selected()

        if position == Gtk.INVALID_LIST_POSITION or position >= len(self.folder_paths):
            return

        folder_path = self.folder_paths[position][1]

        if self.access_view is not None:
            # A folder chosen in the tree while in Access: back to the folders (D-772)
            self.access_view = None
            self.content_stack.set_visible_child_name("folder")
            self._mark_access_nav()

        if self.current_folder and folder_path != self.current_folder and not self._going_back:
            self.back_history.append(self.current_folder)
            del self.back_history[:-50]

        self.current_folder = folder_path

        if self.locked_only:
            self.locked_button.set_active(False)
            return

        if self.health_view is not None:
            self.set_health_view(None)
            return

        self.refresh_files()

    def open_folder(self, folder_path):
        """Opens a folder from the list, the path or the buttons, and keeps the tree on it (D-379)."""

        if self.locked_only:
            self.locked_button.set_active(False)

        if self.health_view is not None:
            self.set_health_view(None, refresh=False)

        root_path = self._get_root_path(folder_path)

        if root_path is None:
            return

        # Unfold the tree down to it, so it can be selected there
        parent_path = os.path.dirname(folder_path)

        while parent_path and len(parent_path) >= len(root_path):
            self.expanded_paths.add(parent_path)

            if parent_path == root_path:
                break

            parent_path = os.path.dirname(parent_path)

        self.refresh_folders()

        for index, (_depth, path, _mode) in enumerate(self.folder_paths):
            if path == folder_path:
                self.folder_selection.set_selected(index)
                return

        if self.current_folder and folder_path != self.current_folder and not self._going_back:
            self.back_history.append(self.current_folder)

        self.current_folder = folder_path
        self.refresh_files()

    def on_back(self, *_args):

        while self.back_history:
            folder_path = self.back_history.pop()

            if self._get_root_path(folder_path) is not None and os.path.isdir(folder_path):
                self._going_back = True

                try:
                    self.open_folder(folder_path)
                finally:
                    self._going_back = False

                break
        else:
            # No folder to go back to: Alt+Left goes on to the back of the whole program (D-590)
            self._update_nav_buttons()
            return False

        self._update_nav_buttons()
        return True

    def sd_local_back(self):
        """The mouse's back button in Files: the folder you came from first, as Alt+Left (D-590)."""

        if self.access_view is None and self.back_history:
            self.on_back()
            return True

        return False

    def on_up(self, *_args):

        folder_path = self.current_folder
        root_path = self._get_root_path(folder_path)

        if folder_path and root_path is not None and folder_path != root_path:
            self.open_folder(os.path.dirname(folder_path))

        return True

    def on_tree_toggled(self, button):

        is_visible = button.get_active()

        if not self._compact_changing:
            config.sections["souldigger"]["myshares_show_tree"] = is_visible

        self.tree_card.set_visible(is_visible)

        if hasattr(self, "access_tree_button"):
            self.access_tree_button.set_active(is_visible)  # its mirror in the header of Access (D-772)

    def _update_nav_buttons(self):

        root_path = self._get_root_path(self.current_folder)
        self.back_button.set_sensitive(bool(self.back_history))
        self.up_button.set_sensitive(bool(self.current_folder and root_path and self.current_folder != root_path))

    def _populate_crumbs(self, folder_path):
        """«D:\\Música › Stereolab»: the shared folder, then the subfolders; the last one in bold."""

        child = self.crumb_box.get_first_child()

        while child is not None:
            next_child = child.get_next_sibling()
            self.crumb_box.remove(child)
            child = next_child

        if not folder_path:
            return

        root_path = self._get_root_path(folder_path) or folder_path
        parts = [part for part in folder_path[len(root_path):].split(os.sep) if part]
        paths = [root_path]

        for part in parts:
            paths.append(os.path.join(paths[-1], part))

        for index, path in enumerate(paths):
            if index:
                separator = Gtk.Image(icon_name="go-next-symbolic")
                separator.add_css_class("sd-crumb-sep")
                self.crumb_box.append(separator)

            # D-551 (1): the short name of the shared folder, the whole path under the pointer
            name = (os.path.basename(root_path.rstrip(os.sep)) or root_path) if index == 0 else parts[index - 1]
            button = Gtk.Button(label=name, valign=Gtk.Align.CENTER, tooltip_text=path if index == 0 else None)
            button.add_css_class("flat")
            button.add_css_class("sd-crumb")

            if index == len(paths) - 1:
                button.add_css_class("sd-crumb-current")

            if index == 0:
                # D-551 (2): the menu of the shared folder (and the others, to go to them) on its name, also
                # with the tree hidden; a click on it when you're already there opens the same menu
                right_click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
                right_click.connect("pressed", lambda *_args, widget=button: self._show_root_menu(widget))
                button.add_controller(right_click)

            button.connect("clicked", self.on_crumb_clicked, path)
            self.crumb_box.append(button)

    def on_crumb_clicked(self, button, path):

        if path == self.current_folder and path in self.root_paths and not self.locked_only:
            self._show_root_menu(button)
            return

        self.open_folder(path)

    def _show_root_menu(self, widget):

        root_path = self._get_root_path(self.current_folder)

        if root_path is None:
            return

        menu = self._create_folder_menu(root_path)
        others = [path for path in self.root_paths if path != root_path]

        if others:
            section = Gio.Menu()

            for path in others:
                item = Gio.MenuItem.new(os.path.basename(path.rstrip(os.sep)) or path, None)
                item.set_action_and_target_value("myshares.go-to-folder", GLib.Variant("s", path))
                section.append_item(item)

            menu.prepend_section(_("Shared folders"), section)

        popover = Gtk.PopoverMenu(menu_model=menu, has_arrow=False, halign=Gtk.Align.START)
        popover.set_parent(widget)
        popover.connect("closed", lambda *_args: GLib.idle_add(popover.unparent))
        popover.popup()

    def _describe_who(self, path, database):
        """The «Qui ho pot baixar» column: Tothom, N persones, Grup «x», Ningú encara."""

        if database is None:
            return PathMode.PUBLIC, _("Everyone")

        _rule_path, mode, _note = database.get_effective_rule(path)

        if mode == PathMode.PUBLIC:
            return mode, _("Everyone")

        grants = database.get_grants(path)
        groups = sorted({grant["group_name"] for grant in grants if grant["group_name"]})
        people = {grant["username"] for grant in grants if grant["username"]}

        if groups and not people:
            text = _("Group “%(group)s”") % {"group": ", ".join(groups)}
        elif people and not groups:
            text = ngettext("%(num)s user", "%(num)s users", len(people)) % {"num": len(people)}
        elif groups and people:
            text = ngettext("Group “%(group)s” and %(num)s person", "Group “%(group)s” and %(num)s people",
                            len(people)) % {"group": ", ".join(groups), "num": len(people)}
        else:
            text = _("Nobody yet")

        return mode, text

    def refresh_files(self):

        # D-709: what was selected stays selected after a change of lock or access (as in File Explorer), so
        # the bar and «Who has access…» keep working on it
        selected_paths = set(self._get_selected_paths()) if hasattr(self, "file_selection") else set()
        self.file_rows = []
        database = _get_database()
        origins = self._get_origins(database)

        if self.current_folder:
            folder_sizes = self._get_folder_sizes(self.current_folder)
            self._populate_crumbs(self.current_folder)
            root_path = self._get_root_path(self.current_folder) or self.current_folder
            self.root_label.set_text(root_path)

            try:
                with os.scandir(encode_path(self.current_folder, prefix=False)) as entries:
                    for entry in sorted(entries, key=lambda e: (not e.is_dir(), natural_sort_key(
                            e.name.decode("utf-8", "replace")))):
                        if entry.name.startswith(b"."):
                            continue

                        path = os.path.join(self.current_folder, entry.name.decode("utf-8", "replace"))

                        if self.preview_as is None:
                            mode, who = self._describe_who(path, database)
                            locked_look = (mode != PathMode.PUBLIC)
                        else:
                            mode, who, locked_look = self._describe_preview(path, database)

                            if who is None:
                                # Invisible for this person
                                continue

                        self.file_rows.append({
                            "path": path,
                            "name": os.path.basename(path),
                            "is_folder": entry.is_dir(),
                            "size": folder_sizes.get(entry.name.decode("utf-8", "replace"))
                            if entry.is_dir() else entry.stat().st_size,
                            "mode": mode,
                            "who": who,
                            "locked_look": locked_look,
                            "origin": self._describe_origin(path, entry.is_dir(), origins),
                            "note": database.get_public_note(path) if database is not None else None
                        })

            except OSError:
                pass
        else:
            self._populate_crumbs(None)

        self._update_nav_buttons()

        # Víctor (16-12): a folder open to everyone said «Everyone» even with locked things inside. Now it says
        # how many, as the details pane does (D-734)
        if database is not None and self.current_folder and not self.locked_only and self.health_view is None:
            locked_keys = [database.normalize_path(row["path"]) for row in self._get_locked_rows(database)]

            for row in self.file_rows:
                if row["is_folder"] and row["mode"] == PathMode.PUBLIC:
                    folder_key = database.normalize_path(row["path"])
                    row["locked_inside"] = sum(1 for key in locked_keys
                                               if key != folder_key and database.is_inside(key, folder_key))

        if self.locked_only:
            self.file_rows = self._get_locked_rows(database)
            self._populate_locked_crumb()

        elif self.health_view is not None:
            self.file_rows = self._get_health_rows(database)
            self._populate_locked_crumb(self.HEALTH_TITLES[self.health_view]())

        self._update_locked_chip(database)

        # D-551 (3): «Origin» only says something for what you downloaded with Digsikah; when nothing in the
        # folder has one, the column goes
        self.file_columns["origin"].set_visible(any(row["origin"] != "—" for row in self.file_rows))

        self.file_store.splice(0, self.file_store.get_n_items(), [row["path"] for row in self.file_rows])

        for index, row in enumerate(self.file_rows):
            if row["path"] in selected_paths:
                self.file_selection.select_item(index, False)

        if selected_paths:
            self._sync_checks()

        if self.file_rows or not self.current_folder:
            self.file_list_stack.set_visible_child_name("files")
        else:
            self.file_list_stack.set_visible_child_name("empty" if self.preview_as is None else "empty-preview")
        self._update_action_bar()

    def _get_locked_rows(self, database):
        """D-551 (5): everything with its own lock (or hidden), under the folders you share, in one list."""

        rows = []

        if database is None:
            return rows

        root_keys = [(root_path, database.normalize_path(root_path)) for root_path in self.root_paths]

        for rule in database.get_path_rules():
            if PathMode(rule["mode"]) == PathMode.PUBLIC:
                continue

            root_path = next((path for path, key in root_keys if database.is_inside(rule["path"], key)), None)

            if root_path is None:
                continue

            # On Windows the rules are kept without capitals: the real path is rebuilt from the shared folder
            relative = rule["path"][len(database.normalize_path(root_path)):].strip("\\/")
            path = root_path
            for part in [part for part in relative.replace("\\", "/").split("/") if part]:
                real_name = _real_name(os.path.join(path, part)) if database.case_insensitive_paths else part
                path = os.path.join(path, real_name)

            is_folder = os.path.isdir(encode_path(path, prefix=False))

            if not is_folder and not os.path.exists(encode_path(path, prefix=False)):
                continue

            mode, who = self._describe_who(path, database)
            parent_name = os.path.relpath(os.path.dirname(path), os.path.dirname(root_path.rstrip(os.sep)))
            rows.append({
                "path": path,
                "name": os.path.basename(path),
                "is_folder": is_folder,
                "size": None if is_folder else os.path.getsize(encode_path(path, prefix=False)),
                "mode": mode,
                "who": who,
                "locked_look": True,
                "origin": "—",
                "note": database.get_public_note(path),
                "where": parent_name
            })

        rows.sort(key=lambda row: natural_sort_key(row["path"]))
        return rows

    def _update_locked_chip(self, database):

        num_locked = 0

        if database is not None:
            num_locked = sum(1 for rule in database.get_path_rules() if PathMode(rule["mode"]) != PathMode.PUBLIC)

        self.locked_count_label.set_text(humanize(num_locked))
        # D-553 (2): no chip with a 0
        self.locked_button.set_visible(False)  # D-734: the details pane does its job

    def _populate_locked_crumb(self, title=None):

        child = self.crumb_box.get_first_child()

        while child is not None:
            next_child = child.get_next_sibling()
            self.crumb_box.remove(child)
            child = next_child

        label = Gtk.Label(label=title or _("Everything with a lock"), valign=Gtk.Align.CENTER)
        label.add_css_class("sd-crumb-current")
        label.add_css_class("sd-crumb")
        self.crumb_box.append(label)

    def on_locked_toggled(self, button):

        self.locked_only = button.get_active()

        if self.locked_only and self.health_view is not None:
            self.set_health_view(None, refresh=False)

        self.file_selection.unselect_all()
        self.refresh_files()

    # The health of your collection (D-555) #

    HEALTH_KINDS = ("unrecognized", "untagged", "confusing")
    HEALTH_TITLES = {
        "unrecognized": lambda: _("Folders we don't recognize"),
        "untagged": lambda: _("Folders without artist tags"),
        "confusing": lambda: _("Folders with a confusing name")
    }

    def _build_health_banner(self):
        """A card that only shows when some music folders can't be recognized: they don't count for your tastes
        in Discover and your profile (D-550). Each chip opens those folders in one list, as «With a lock»."""

        self.health_banner = Gtk.Box(spacing=12, visible=False)
        self.health_banner.add_css_class("sd-own-minimum")
        self.health_banner.add_css_class("sd-health")
        self.health_banner.add_css_class("sd-notice-strip")

        icon = Gtk.Image(icon_name="dialog-information-symbolic", valign=Gtk.Align.START)
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True, valign=Gtk.Align.CENTER)
        title = Gtk.Label(label=_("The health of your collection"), xalign=0, wrap=True)
        title.add_css_class("sd-banner-title")
        self.health_text = Gtk.Label(xalign=0, wrap=True)
        chips = Gtk.Box(spacing=8)

        for kind, label_text, tooltip in (
            ("unrecognized", _("Not recognized"),
             _("Without artist tags, and the folder names don't say the artist either (“Artist - Album” or "
               "“Artist\\Album”). They don't count for your tastes.")),
            ("untagged", _("No artist tags"), _("The files have no artist or album artist tags")),
            ("confusing", _("Confusing names"), _("“New folder”, “Untitled (2)”, “01”: nobody can tell what's inside"))
        ):
            content = Gtk.Box(spacing=6)
            content.append(Gtk.Label(label=label_text))
            count_label = Gtk.Label()
            count_label.add_css_class("sd-t2")
            content.append(count_label)
            button = Gtk.ToggleButton(child=content, tooltip_text=tooltip, valign=Gtk.Align.CENTER)
            button.add_css_class("sd-chip")
            button.connect("toggled", self.on_health_toggled, kind)
            self.health_buttons[kind] = (button, count_label)
            chips.append(button)

        text_box.append(title)
        text_box.append(self.health_text)
        text_box.append(chips)

        close_button = Gtk.Button(icon_name="sd-dismiss-symbolic", valign=Gtk.Align.START,
                                  tooltip_text=_("Hide until something changes"))
        close_button.add_css_class("flat")
        sdkeyboard.set_name(close_button, _("Hide until something changes"))
        close_button.connect("clicked", self.on_health_hidden)

        for widget in (icon, text_box, close_button):
            self.health_banner.append(widget)

        return self.health_banner

    def _health_signature(self):
        return "/".join(str(len(self.health[kind])) for kind in self.HEALTH_KINDS) if self.health else ""

    def update_health(self, *_args):

        from pynicotine.gtkgui.sdprofile import get_collection_health  # pylint: disable=import-outside-toplevel

        if GTK_API_VERSION < 4:
            return

        self.health = get_collection_health(on_read=self.update_health)

        if self.health is None:
            # Still reading the tags, or nothing shared: nothing to say yet
            self.health_banner.set_visible(self.health_view is not None)
            return

        counts = {kind: len(self.health[kind]) for kind in self.HEALTH_KINDS}

        for kind, (button, count_label) in self.health_buttons.items():
            count_label.set_text(humanize(counts[kind]))
            # D-553 (2): no chip with a 0
            button.set_visible(bool(counts[kind]) or self.health_view == kind)

        if counts["unrecognized"]:
            text = _("%(num)s of your %(total)s music folders don't count for your tastes in Discover and your "
                     "profile: we can't tell which artist they are. Adding tags, or naming them “Artist - Album”, "
                     "fixes it.") % {"num": humanize(counts["unrecognized"]), "total": humanize(self.health["total"])}
        else:
            text = _("All your music folders are recognized, but some could be clearer for whoever browses them.")

        self.health_text.set_text(text)
        hidden = config.sections["souldigger"].get("collection_health_hidden", "")
        has_problems = any(counts.values())
        self.health_banner.set_visible(
            self.health_view is not None or (has_problems and hidden != self._health_signature()))

    def on_health_hidden(self, *_args):

        config.sections["souldigger"]["collection_health_hidden"] = self._health_signature()
        self.set_health_view(None)
        self.health_banner.set_visible(False)

    def on_health_toggled(self, button, kind):

        if self._updating_health_buttons:
            return

        self.set_health_view(kind if button.get_active() else None)

    _updating_health_buttons = False

    def set_health_view(self, kind, refresh=True):

        self.health_view = kind
        self._updating_health_buttons = True

        try:
            for button_kind, (button, _count_label) in self.health_buttons.items():
                button.set_active(button_kind == kind)

            if kind is not None and self.locked_only:
                self.locked_only = False
                self.locked_button.set_active(False)
        finally:
            self._updating_health_buttons = False

        if refresh:
            self.file_selection.unselect_all()
            self.refresh_files()

    def _get_health_rows(self, database):
        """D-555: the folders of one kind, with where they are, in one list."""

        rows = []

        if not self.health:
            return rows

        for path in self.health.get(self.health_view, []):
            root_path = self._get_root_path(path)

            if root_path is None or not os.path.isdir(encode_path(path, prefix=False)):
                continue

            mode, who = self._describe_who(path, database) if database is not None else (PathMode.PUBLIC, "")
            rows.append({
                "path": path,
                "name": os.path.relpath(path, os.path.dirname(root_path.rstrip(os.sep))),
                "is_folder": True,
                "size": None,
                "mode": mode,
                "who": who,
                "locked_look": mode != PathMode.PUBLIC,
                "origin": "—",
                "note": database.get_public_note(path) if database is not None else None
            })

        return rows

    @staticmethod
    def _get_folder_sizes(folder_path):
        from pynicotine.sdsend import get_folder_sizes  # pylint: disable=import-outside-toplevel
        return get_folder_sizes(folder_path)

    def _get_origins(self, database):
        """Who each downloaded file came from (the Origen column): {local path: (user, when)}."""

        origins = {}

        if database is None or not self.current_folder:
            return origins

        folder_key = database.normalize_path(self.current_folder)

        for row in database.get_transfers(direction="down", limit=5000):
            if row["result"] != "done" or not row["local_path"]:
                continue

            key = database.normalize_path(row["local_path"])

            if key not in origins and database.is_inside(key, folder_key):
                origins[key] = (row["username"], row["finished_at"])

        return origins

    def _describe_origin(self, path, is_folder, origins):
        """«laia_m · 3 nov.»; «—» when we don't know (made by you, or downloaded with another program)."""

        database = _get_database()

        if database is None:
            return "—"

        key = database.normalize_path(path)
        found = origins.get(key)

        if found is None and is_folder:
            inside = [value for file_key, value in origins.items() if database.is_inside(file_key, key)]
            found = max(inside, key=lambda value: value[1] or 0) if inside else None

        if found is None:
            return "—"

        username, finished_at = found
        return f"{username} · {_format_day(finished_at)}" if finished_at else username

    def _describe_preview(self, path, database):
        """What someone else sees: (mode, text, shown with a lock). Text None: they
        don't see it."""

        if database is None:
            return PathMode.PUBLIC, _("Can download it"), False

        mode = database.get_effective_rule(path)[1]

        if self.preview_as:
            access = database.check_access(self.preview_as, path)

            if access == Access.ALLOWED:
                return mode, _("Can download it"), False

            if access == Access.BANNED:
                return mode, None, False

        if mode == PathMode.PUBLIC:
            return mode, _("Can download it"), False

        if mode == PathMode.INVISIBLE:
            return mode, None, False

        return mode, _("Locked"), True

    def on_preview_clicked(self, *_args):

        database = _get_database()
        people = set()

        if database is not None:
            for grant in database.get_grants():
                if grant["group_id"] is not None:
                    people.update(database.get_group_members(grant["group_id"]))
                elif grant["username"]:
                    people.add(grant["username"])

        self.preview_people = [""] + sorted(people, key=str.lower)
        self.preview_dropdown.set_model(Gtk.StringList(
            strings=[_("Anyone")] + self.preview_people[1:]))
        self.preview_dropdown.set_selected(0)
        self.preview_as = ""
        self.show_files_view()
        self._set_preview_mode(True)

    def on_preview_person_changed(self, dropdown, _param):

        if self.preview_as is None:
            return

        position = dropdown.get_selected()
        self.preview_as = self.preview_people[position] if position < len(self.preview_people) else ""
        self._set_preview_mode(True)

    def on_preview_back(self, *_args):
        self.preview_as = None
        self._set_preview_mode(False)

    def _set_preview_mode(self, active):

        self.preview_bar.set_visible(active)
        self.action_bar.set_visible(not active)
        self.check_column.set_visible(not active)
        self.file_selection.unselect_all()
        self.path_hint.set_text(_("View only: nothing can be changed here") if active
                                else _("Select the checkboxes to choose more than one"))

        database = _get_database()
        ban = database.get_ban(self.preview_as) if active and self.preview_as and database is not None else None

        if ban is not None and ban["block_downloads"]:
            self.preview_hint.set_text(_("Banned: they can't see or download anything"))
        elif active and self.preview_as:
            self.preview_hint.set_text(_("With the access you gave them"))
        else:
            self.preview_hint.set_text(_("Locked items can be seen; hidden ones can't"))

        self.refresh_files()

    def on_note_clicked(self, *_args):

        paths = self._get_selected_paths()

        if len(paths) != 1:
            return

        path = paths[0]
        database = _get_database()
        note = database.get_public_note(path) if database is not None else None

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=8, margin_end=8,
                      margin_top=8, margin_bottom=8)
        box.set_size_request(380, -1)
        box.append(_label(_("Public note of “%(item)s”") % {"item": os.path.basename(path)},
                          css_classes=("heading",)))
        entry = Gtk.Entry(text=note or "", max_length=80, activates_default=True)
        box.append(entry)
        note_help = _label(_("Shown next to the name to people who browse your folders. Only people who use "
                             "Digsikah see it. Up to 80 characters."), css_classes=("dim-label",), wrap=True)
        note_help.set_max_width_chars(48)
        box.append(note_help)

        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        remove_button = Gtk.Button(label=_("Remove note"), sensitive=bool(note))
        remove_button.add_css_class("flat")
        remove_button.connect("clicked", self.on_note_saved, path, None)
        save_button = Gtk.Button(label=_("Save"))
        save_button.add_css_class("suggested-action")
        save_button.connect("clicked", lambda *_a: self.on_note_saved(None, path, entry.get_text()))
        entry.connect("activate", lambda *_a: self.on_note_saved(None, path, entry.get_text()))
        buttons.append(remove_button)
        buttons.append(save_button)
        box.append(buttons)

        self.note_popover.set_child(box)
        self.note_popover.popup()
        entry.grab_focus()

    def on_note_saved(self, _button, path, note):

        database = _get_database()

        if database is not None:
            database.set_public_note(path, note)

        self.note_popover.popdown()
        self.refresh_files()

    def on_file_activated(self, _column_view, position):
        """Double click on a folder opens it."""

        if position >= len(self.file_rows) or not self.file_rows[position]["is_folder"]:
            return

        self.open_folder(self.file_rows[position]["path"])

    @staticmethod
    def _is_playable(row):

        from pynicotine.gtkgui import sdplayer  # pylint: disable=import-outside-toplevel
        return not row["is_folder"] and sdplayer.is_enabled() and sdplayer.sdaudio.is_audio_file(row["path"])

    def get_sd_playable_file(self):
        """The selected song, for Ctrl+Space when the small player has nothing loaded yet."""

        bitset = self.file_selection.get_selection() if hasattr(self, "file_selection") else None

        if bitset is None or bitset.get_size() != 1 or bitset.get_nth(0) >= len(self.file_rows):
            return None

        row = self.file_rows[bitset.get_nth(0)]
        return row["path"] if self._is_playable(row) else None

    def _get_selected_paths(self):

        bitset = self.file_selection.get_selection()
        return [self.file_rows[bitset.get_nth(index)]["path"] for index in range(bitset.get_size())
                if bitset.get_nth(index) < len(self.file_rows)]

    def on_file_selection_changed(self, *_args):
        self._sync_checks()
        self._update_action_bar()

    def _update_action_bar(self):

        if not hasattr(self, "file_selection"):
            return

        selected_paths = self._get_selected_paths()
        num_selected = len(selected_paths)
        self.action_bar.set_sensitive(_get_database() is not None)

        # D-551 (4): «11 folders», «3 folders · 5 files» with nothing selected; «2 selected» and the commands
        num_folders = sum(1 for row in self.file_rows if row["is_folder"])
        num_files = len(self.file_rows) - num_folders
        idle_parts = []

        if num_folders:
            idle_parts.append(
                ngettext("%(num)s folder", "%(num)s folders", num_folders) % {"num": humanize(num_folders)})

        if num_files:
            idle_parts.append(ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)})

        self.contextual_commands.update(num_selected, " · ".join(idle_parts),
                                        ngettext("%(num)s item selected", "%(num)s items selected", num_selected)
                                        % {"num": humanize(num_selected)})

        if num_selected:
            self.selection_label.add_css_class("heading")
        else:
            self.selection_label.remove_css_class("heading")

        self.lock_button.set_sensitive(num_selected > 0)
        self.access_button.set_sensitive(num_selected > 0)
        self.note_button.set_sensitive(num_selected == 1)

        # One accent button (D-360, D-838): the lock while something is selected, «Add folder» the rest of the time
        if num_selected:
            self.lock_button.add_css_class("suggested-action")
            self.add_folder_button.remove_css_class("suggested-action")
        else:
            self.lock_button.remove_css_class("suggested-action")
            self.add_folder_button.add_css_class("suggested-action")

        # D-709: the button says the lock of what you chose; «Lock» if they're different
        mode = self._selected_lock_mode(selected_paths)
        icon_name, text = {
            PathMode.PUBLIC: ("sd-lock-open-symbolic", _("Open to everyone")),
            PathMode.LOCKED: ("sd-lock-symbolic", _("On request")),
            PathMode.INVISIBLE: ("sd-eye-off-symbolic", _("Hidden"))
        }.get(mode, ("sd-lock-symbolic", _("Lock")))
        self.lock_icon.set_from_icon_name(icon_name)
        self.lock_state_label.set_text(text)

        grants = self._selected_grants(selected_paths)
        self.access_count_label.set_text(humanize(len(grants)))
        self.access_count_label.set_visible(bool(grants))

        # D-734: with one thing selected and the details pane on screen, who has access is there
        if num_selected == 1 and self._is_details_shown():
            self.access_button.set_visible(False)

        self.refresh_details()

    def _selected_lock_mode(self, selected_paths):
        """PathMode of everything selected, or None if they're different (or nothing is selected)."""

        database = _get_database()

        if database is None or not selected_paths:
            return None

        modes = {database.get_effective_rule(path)[1] for path in selected_paths}
        return modes.pop() if len(modes) == 1 else None

    @staticmethod
    def _selected_grants(selected_paths):
        """The grants that cover any of the selected things, once each."""

        database = _get_database()

        if database is None:
            return []

        grants = {}

        for path in selected_paths:
            for grant in database.get_grants(path):
                grants[grant["id"]] = grant

        return list(grants.values())

    # The lock drop-down (D-709) #

    def _build_lock_popover(self):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_start=6, margin_end=6,
                      margin_top=6, margin_bottom=6)
        group_check = None

        for mode, title, description in (
            (PathMode.PUBLIC, _("Open to everyone"), _("Anyone can see it and download it")),
            (PathMode.LOCKED, _("On request"), _("Everyone sees it; to download it, they ask you")),
            (PathMode.INVISIBLE, _("Hidden"), _("Only people with access see it"))
        ):
            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            text_box.append(_label(title, ellipsize=False))
            text_box.append(_label(description, css_classes=("sd-t2", "sd-small"), ellipsize=False))
            check = Gtk.CheckButton(child=text_box, group=group_check)
            check.set_margin_top(4)
            check.set_margin_bottom(4)
            check.handler = check.connect("toggled", self.on_lock_choice_toggled, mode)
            box.append(check)
            self.lock_choices[mode] = check
            group_check = group_check or check

        self.lock_popover.set_child(box)

    def on_lock_popover_show(self, _popover):

        mode = self._selected_lock_mode(self._get_selected_paths())

        for choice_mode, check in self.lock_choices.items():
            check.handler_block(check.handler)
            check.set_active(choice_mode == mode)
            check.handler_unblock(check.handler)

    def on_lock_choice_toggled(self, check, mode):

        if not check.get_active():
            return

        self.lock_popover.popdown()
        self._set_lock_mode(mode)

    def _set_lock_mode(self, mode):

        if mode == PathMode.PUBLIC:
            self._apply_lock(None, keep_invisible=False)
        elif mode == PathMode.INVISIBLE:
            self._apply_lock(PermissionLevel.TRUSTED, keep_invisible=False)
        else:
            self._apply_lock(PermissionLevel.BUDDY, keep_invisible=False)

    # «Who has access…» (D-709): the people and groups of what you chose #

    def on_access_popover_show(self, _popover):
        self._fill_access_popover()

    def show_access_panel(self):
        """From the right-click menu and from the «Who can download it» column."""

        if self._is_details_shown() and len(self._get_selected_paths()) == 1:
            if self.details_access_entry is not None:
                self.details_access_entry.grab_focus()
            return

        if self.access_button.get_mapped():
            self.access_button.popup()

    def _fill_access_popover(self):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=12, margin_end=12,
                      margin_top=12, margin_bottom=12, width_request=360)
        self.access_popover.set_child(box)
        self._fill_access_box(box, self._get_selected_paths())

    def _fill_access_box(self, box, selected_paths, in_details=False):
        """The people and groups of what you chose (D-709), in the popover of the bar or in the details
        pane (D-734). Returns the field to add someone."""

        database = _get_database()

        if database is None or not selected_paths:
            return None

        if not in_details:
            if len(selected_paths) == 1:
                subject = _real_name(selected_paths[0])
            else:
                subject = ngettext("%(num)s item selected", "%(num)s items selected", len(selected_paths)) % {
                    "num": humanize(len(selected_paths))}

            title = _label(_("Who has access"), css_classes=("sd-group-title",), ellipsize=False)
            box.append(title)
            box.append(_label(subject, css_classes=("dim-label",)))

        if self._selected_lock_mode(selected_paths) == PathMode.PUBLIC:
            box.append(_label(_("It's open to everyone. If you add someone, it gets the “On request” lock."),
                              css_classes=("sd-t2", "sd-small"), wrap=True))

        normalized = {database.normalize_path(path) for path in selected_paths}
        grants = self._selected_grants(selected_paths)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8 if in_details else 4)

        if not grants:
            rows.append(_label(_("Nobody yet"), css_classes=("dim-label",)))

        for grant in sorted(grants, key=lambda grant: (grant["group_id"] is None,
                                                       (grant["group_name"] or grant["username"] or "").lower())):
            row = Gtk.Box(spacing=8)

            if grant["group_id"] is not None:
                members = database.get_group_members(grant["group_id"])
                image = Gtk.Image(icon_name="sd-fl-people-team-symbolic", pixel_size=24)
                name = grant["group_name"]
                detail = ngettext("Group · %(num)s user", "Group · %(num)s users", len(members)) % {
                    "num": len(members)}
            else:
                image = self._avatar(grant["username"])
                name = grant["username"]
                detail = _format_expiry(grant)

            if grant["path"] not in normalized:
                # Given to a folder above: it's removed there
                detail = _("Through “%(folder)s”") % {"folder": _real_name(grant["path"])}

            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
            text_box.append(_label(name, css_classes=("heading",)))
            text_box.append(_label(detail, css_classes=("dim-label",)))
            row.append(image)
            row.append(text_box)

            if grant["path"] in normalized:
                remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", valign=Gtk.Align.CENTER,
                                           tooltip_text=_("Remove access"), css_classes=["flat"])
                sdkeyboard.set_name(remove_button, _("Remove access"))
                remove_button.connect("clicked", self.on_access_panel_remove, grant["id"])
                row.append(remove_button)

            rows.append(row)

        box.append(rows)

        if not in_details:
            box.append(Gtk.Separator())

        # Add a person, or one of your groups
        add_box = Gtk.Box(spacing=8)
        entry = Gtk.Entry(placeholder_text=_("Username or group"), hexpand=True)
        give_button = Gtk.Button(label=_("Give access"))
        give_button.add_css_class("suggested-action")
        entry.connect("activate", self.on_access_panel_add)
        give_button.connect("clicked", lambda *_args: self.on_access_panel_add(entry))
        add_box.append(entry)
        add_box.append(give_button)
        box.append(add_box)

        given_groups = {grant["group_id"] for grant in grants if grant["group_id"] is not None}
        groups = [group for group in database.get_groups() if group["id"] not in given_groups]

        if groups:
            chips = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                column_spacing=4, row_spacing=4)

            for group in groups:
                chip = Gtk.Button(child=self._icon_and_label("sd-add-symbolic", group["name"]))
                chip.add_css_class("sd-chip")
                chip.set_tooltip_text(ngettext("%(num)s user", "%(num)s users", group["num_members"]) % {
                    "num": group["num_members"]})
                chip.connect("clicked", lambda _button, group_id=group["id"]: self._give_access(group_id=group_id))
                chips.append(chip)

            groups_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8 if in_details else 4)
            groups_box.append(_label(_("Your groups"), css_classes=("dim-label",)))
            groups_box.append(chips)
            box.append(groups_box)

        if not in_details:
            GLib.idle_add(entry.grab_focus)

        return entry

    def on_access_panel_add(self, entry):

        name = entry.get_text().strip()
        database = _get_database()

        if not name or database is None:
            return

        group = next((group for group in database.get_groups()
                      if group["name"].casefold() == name.casefold()), None)

        if group is not None:
            self._give_access(group_id=group["id"])
        else:
            self._give_access(username=name)

    def _give_access(self, username=None, group_id=None):
        """Gives access to everything selected. Something open to everyone gets the «On request» lock first:
        giving access to something nobody needs access to would do nothing."""

        database = _get_database()
        selected_paths = self._get_selected_paths()

        if database is None or not selected_paths:
            return

        public_paths = [path for path in selected_paths if database.get_effective_rule(path)[1] == PathMode.PUBLIC]

        if lock_limit_reached(self.window.application, public_paths, PermissionLevel.BUDDY):
            return

        with database.transaction():
            for path in selected_paths:
                if path in public_paths:
                    core.shares.set_locked_paths([path], PermissionLevel.BUDDY, rescan=False)

                database.grant(path, username=username, group_id=group_id)

        core.shares.rescan_shares()
        self._after_access_changed()

    def on_access_panel_remove(self, _button, grant_id):

        database = _get_database()

        if database is not None:
            database.revoke_grant(grant_id)

        self._after_access_changed()

    def _after_access_changed(self):

        self.refresh_files()
        self.refresh_folders()
        self.refresh_access()
        self._update_action_bar()

        if self.access_popover.get_visible():
            self._fill_access_popover()

    def _apply_lock(self, level, group_id=None, keep_invisible=True):

        database = _get_database()
        selected_paths = self._get_selected_paths()

        if database is None or not selected_paths:
            return

        if lock_limit_reached(self.window.application, selected_paths, level):
            # The details pane's drop-down already shows the new lock: back to the real one
            self.refresh_files()
            return

        with database.transaction():
            for path in selected_paths:
                current_mode = database.get_effective_rule(path)[1]
                path_level = level

                if keep_invisible and level == PermissionLevel.BUDDY and current_mode == PathMode.INVISIBLE:
                    path_level = PermissionLevel.TRUSTED

                core.shares.set_locked_paths([path], path_level, rescan=False)

                if group_id is not None:
                    database.grant(path, group_id=group_id)

        core.shares.rescan_shares()
        self.refresh_files()
        self.refresh_folders()
        self.refresh_access()

    def on_lock_with_permission(self, *_args):
        self._set_lock_mode(PathMode.LOCKED)

    def on_unlock(self, *_args):
        self._apply_lock(None, keep_invisible=False)

    # The details pane (D-734) #

    def _build_details_pane(self):
        """As File Explorer's details pane: a card of its own on the right of the folder, with the same 48 px
        header (D-625) and line as the path bar beside it (D-546)."""

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True,
                       visible=config.sections["souldigger"].get("myshares_show_details", True))
        card.set_size_request(DETAILS_PANE_WIDTH, -1)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-details-pane")

        header = Gtk.Box(spacing=8, margin_start=16, margin_end=16, margin_top=8, height_request=32)
        self.details_icon = Gtk.Image(icon_name="sd-lock-symbolic", valign=Gtk.Align.CENTER)
        self.details_title = _label(css_classes=("sd-box-title",))
        self.details_title.set_valign(Gtk.Align.CENTER)
        self.details_count = _label(css_classes=("sd-t2",), ellipsize=False)
        self.details_count.set_valign(Gtk.Align.CENTER)
        self.details_count.set_hexpand(True)
        header.append(self.details_icon)
        header.append(self.details_title)
        header.append(self.details_count)
        card.append(header)
        sdlayout.add_header_line(card, header, min_space=8)

        # Víctor (16-12, «no respira bé»): sections 24 px apart, each a title with its content 8 px under it,
        # as the groups of Windows Settings; no separator lines
        self.details_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, margin_start=16,
                                       margin_end=16, margin_top=16, margin_bottom=16)
        scroll = Gtk.ScrolledWindow(child=self.details_content, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    vexpand=True)
        card.append(scroll)
        self.details_card = card
        return card

    def _details_section(self, title=None):

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        if title:
            section.append(_label(title, css_classes=("sd-body-strong",)))

        self.details_content.append(section)
        return section

    def _is_details_shown(self):
        card = getattr(self, "details_card", None)
        return card is not None and card.get_visible() and card.get_parent() is not None \
            and card.get_parent().get_visible()

    def on_details_toggled(self, button):

        is_visible = button.get_active()
        config.sections["souldigger"]["myshares_show_details"] = is_visible
        button.set_tooltip_text(_("Hide the details pane") if is_visible else _("Show the details pane"))
        self.details_card.set_visible(is_visible)
        self._update_action_bar()

    def refresh_details(self):

        if not hasattr(self, "details_content"):
            return

        _clear(self.details_content)
        self.details_access_entry = None
        selected_paths = self._get_selected_paths() if self.preview_as is None else []

        if len(selected_paths) == 1:
            self._fill_details_item(selected_paths[0])
        else:
            self._fill_details_summary()

    def _locked_rows_inside(self, database, folder_path=None):

        rows = self._get_locked_rows(database)

        if folder_path is None:
            return rows

        key = database.normalize_path(folder_path)
        return [row for row in rows if row["path"] != folder_path and database.is_inside(
            database.normalize_path(row["path"]), key)]

    @staticmethod
    def _mode_text(mode):
        return _("Hidden") if mode == PathMode.INVISIBLE else _("On request")

    def _details_locked_row(self, row, show_where=True):

        button = Gtk.Button(css_classes=["flat", "sd-details-row"])
        box = Gtk.Box(spacing=12)
        icon = Gtk.Image(icon_name="sd-eye-off-symbolic" if row["mode"] == PathMode.INVISIBLE else "sd-lock-symbolic",
                         valign=Gtk.Align.START)
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        text_box.append(_label(row["name"]))
        parts = []

        if show_where:
            parts.append(row["where"].replace(os.sep, " › ").replace("/", " › "))

        parts.append(self._mode_text(row["mode"]))

        if not show_where and row["who"] and row["who"] != _("Everyone"):
            # Inside a folder there's room for who has access; in the summary, where it is says more
            parts.append(row["who"])

        text_box.append(_label(" · ".join(parts), css_classes=("sd-t2",)))
        box.append(icon)
        box.append(text_box)
        button.set_child(box)
        button.set_tooltip_text(row["path"])
        button.connect("clicked", lambda *_args, path=row["path"]: self.go_to_path(path))
        return button

    def go_to_path(self, path):
        """Opens the folder where something is and selects it, as «Open file location» in Windows."""

        is_root = path in self.root_paths
        folder_path = path if is_root else os.path.dirname(path)

        if self.locked_only:
            self.locked_button.set_active(False)

        self.open_folder(folder_path)

        if is_root:
            return

        for index, row in enumerate(self.file_rows):
            if row["path"] == path:
                self.file_selection.select_item(index, True)
                self.file_view.scroll_to(index, None, Gtk.ListScrollFlags.FOCUS, None)
                break

    def _fill_details_summary(self):

        database = _get_database()
        rows = self._locked_rows_inside(database) if database is not None else []

        self.details_icon.set_from_icon_name("sd-lock-symbolic")
        self.details_title.set_text(_("Locks"))
        self.details_count.set_text(humanize(len(rows)) if rows else "")

        overview = self._details_section()

        if not rows:
            overview.append(_label(_("Nothing has a lock yet. Select a folder or a file and choose a lock in "
                                     "the bar below."), css_classes=("sd-t2",), wrap=True))
        else:
            tiles = Gtk.Box(spacing=8, homogeneous=True)

            for mode in (PathMode.LOCKED, PathMode.INVISIBLE):
                tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)  # as the tiles of a profile
                add_css_class(tile, "sd-stat-tile")
                tile.append(_label(humanize(sum(1 for row in rows if row["mode"] == mode)),
                                   css_classes=("sd-stat-value",)))
                tile.append(_label(self._mode_text(mode), css_classes=("sd-t2",)))
                tiles.append(tile)

            overview.append(tiles)

            # The number of the status bar (files), next to the number of things you locked (D-734). Recorregut
            # 16-12 (9): «11 locks» and «24 files» read as two numbers that don't add up; it says how they go
            # together, and that the 24 is the one next to the lock at the bottom
            num_files = len(core.shares.share_dbs.get("buddy_files", {})) if core.shares else 0

            if num_files:
                overview.append(_label(
                    ngettext("In all they lock %(num)s file: the number next to the lock in the status bar",
                             "In all they lock %(num)s files: the number next to the lock in the status bar",
                             num_files)
                    % {"num": humanize(num_files)}, css_classes=("sd-t2",), wrap=True))

        if self.num_pending_requests:
            requests_button = Gtk.Button(css_classes=["sd-details-requests"])
            requests_box = Gtk.Box(spacing=8)
            requests_label = _label(
                ngettext("%(num)s pending access request", "%(num)s pending access requests",
                         self.num_pending_requests) % {"num": humanize(self.num_pending_requests)})
            requests_label.set_hexpand(True)
            requests_box.append(requests_label)
            requests_box.append(Gtk.Image(icon_name="sd-chevron-right-symbolic"))
            requests_button.set_child(requests_box)
            requests_button.connect("clicked", lambda *_args: self.show_access_view("requests"))
            overview.append(requests_button)

        if not rows:
            return

        if self.locked_only:
            # The list on the left already is everything with a lock: the pane doesn't repeat it
            link = Gtk.Button(label=_("Back to the folder"), halign=Gtk.Align.START, css_classes=["flat", "sd-link"])
            link.connect("clicked", lambda *_args: self.locked_button.set_active(False))
            overview.append(link)
            return

        section = self._details_section(_("With a lock"))
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        for row in rows[:DETAILS_MAX_LOCKED_ROWS]:
            list_box.append(self._details_locked_row(row))

        section.append(list_box)

        link = Gtk.Button(label=_("Show it all in the list"), halign=Gtk.Align.START,
                          css_classes=["flat", "sd-link"])
        link.connect("clicked", lambda *_args: self.locked_button.set_active(True))
        section.append(link)

    def _fill_details_item(self, path):

        database = _get_database()
        is_folder = os.path.isdir(encode_path(path, prefix=False))

        self.details_icon.set_from_icon_name("sd-folder-symbolic" if is_folder else "sd-document-symbolic")
        self.details_title.set_text(_real_name(path))
        self.details_count.set_text("")

        # Properties, as File Explorer's details: a name on the left and the value beside it
        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        properties = []
        row = next((row for row in self.file_rows if row["path"] == path), None)

        if row is not None and row.get("size") is not None:
            properties.append((_("Size"), human_size(row["size"])))
        elif is_folder:
            folder_size = self._get_folder_sizes(os.path.dirname(path)).get(os.path.basename(path))

            if folder_size is not None:
                properties.append((_("Size"), human_size(folder_size)))

        if is_folder:
            num_folders = num_files = 0

            try:
                with os.scandir(encode_path(path, prefix=False)) as entries:
                    for entry in entries:
                        if entry.is_dir():
                            num_folders += 1
                        else:
                            num_files += 1
            except OSError:
                pass

            parts = []
            if num_folders:
                parts.append(ngettext("%(num)s folder", "%(num)s folders", num_folders) % {
                    "num": humanize(num_folders)})
            if num_files or not parts:
                parts.append(ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)})
            properties.append((_("Contents"), " · ".join(parts)))

        root_path = self._get_root_path(path)

        if root_path is not None:
            where = os.path.relpath(os.path.dirname(path), os.path.dirname(root_path.rstrip(os.sep)))
            if where not in (".", ""):
                properties.append((_("Location"), where.replace(os.sep, " › ").replace("/", " › ")))

        for index, (name, value) in enumerate(properties):
            grid.attach(_label(name, css_classes=("sd-t2",), ellipsize=False), 0, index, 1, 1)
            value_label = _label(value)
            value_label.set_hexpand(True)
            grid.attach(value_label, 1, index, 1, 1)

        self._details_section().append(grid)

        if database is None:
            return

        # Lock: the three degrees of D-709
        section = self._details_section(_("Lock"))
        modes = (PathMode.PUBLIC, PathMode.LOCKED, PathMode.INVISIBLE)
        dropdown = Gtk.DropDown.new_from_strings([_("Open to everyone"), _("On request"), _("Hidden")])
        current_mode = database.get_effective_rule(path)[1]
        dropdown.set_selected(modes.index(current_mode) if current_mode in modes else 0)
        dropdown.connect("notify::selected", self.on_details_lock_changed, modes)
        sdkeyboard.set_name(dropdown, _("Lock"))
        section.append(dropdown)

        # Who has access
        section = self._details_section(_("Who has access"))
        access_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.details_access_entry = self._fill_access_box(access_box, [path], in_details=True)
        section.append(access_box)

        # Public note (D-032)
        section = self._details_section(_("Public note"))
        note_entry = Gtk.Entry(text=database.get_public_note(path) or "", max_length=80,
                               placeholder_text=_("Add a public note…"),
                               tooltip_text=_("Only people who use Digsikah can see it"))
        note_entry.connect("activate", self.on_details_note_saved, path)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda *_args: self.on_details_note_saved(note_entry, path))
        note_entry.add_controller(focus)
        section.append(note_entry)

        if not is_folder:
            return

        inside = self._locked_rows_inside(database, path)

        if inside:
            section = self._details_section(_("Inside, with a lock"))
            list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

            for locked_row in inside[:DETAILS_MAX_LOCKED_ROWS]:
                list_box.append(self._details_locked_row(locked_row, show_where=False))

            section.append(list_box)

    def on_details_lock_changed(self, dropdown, _param, modes):

        mode = modes[dropdown.get_selected()]
        database = _get_database()
        paths = self._get_selected_paths()

        if database is None or len(paths) != 1 or database.get_effective_rule(paths[0])[1] == mode:
            return

        # After the drop-down has closed: changing the lock rebuilds the pane, the drop-down too
        GLib.idle_add(lambda: self._set_lock_mode(mode) and False)

    def on_details_note_saved(self, entry, path):

        database = _get_database()
        note = entry.get_text().strip() or None

        if database is None or note == database.get_public_note(path):
            return

        database.set_public_note(path, note)
        GLib.idle_add(lambda: self.refresh_files() and False)

    # Who has access #

    def _create_how_access_works(self, view_id):
        """D-744: with nobody (or no groups) yet, the box on the right says what Access is for, in three steps,
        and has the first thing to do, instead of a lone message in a big empty box."""

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, valign=Gtk.Align.CENTER,
                        halign=Gtk.Align.CENTER, vexpand=True, margin_start=24, margin_end=24, margin_top=24,
                        margin_bottom=24)
        outer.set_size_request(ACCESS_HOW_WIDTH, -1)
        add_css_class(outer, "sd-access-how")

        # Coherència 17-12 (17): it starts as every empty screen (StateView, D-404): the icon, the title and the
        # sentence centred, as Requests beside it; the steps under them, and the buttons centred at the end
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        head_icon = Gtk.Image(icon_name="sd-fl-people-team-symbolic" if view_id == "groups" else "sd-users-symbolic")
        add_css_class(head_icon, "sd-empty-icon")
        head.append(head_icon)
        head_title = _label(_("You don't have any groups yet") if view_id == "groups"
                            else _("Nobody has access to your locked files"),
                            # D-751: the title of an empty state is the same everywhere (14), also Requests'
                            css_classes=("sd-empty-title",), wrap=True)
        head.append(head_title)
        # Recorregut dd554e3 (new 3): with locks already on, the first step isn't «Lock something» any more, nor
        # the button: what's missing is that someone asks, or a group
        database = _get_database()
        has_locks = database is not None and any(
            PathMode(rule["mode"]) != PathMode.PUBLIC for rule in database.get_path_rules())
        head.append(_label(_("Nobody has asked you for your locked files yet. This is where you decide who can "
                             "download them.") if has_locks
                           else _("This is where you decide who can download what you've locked."),
                           css_classes=("sd-empty-text",), wrap=True))

        for label in (head_title, head.get_last_child()):
            label.set_xalign(0.5)
            label.set_justify(Gtk.Justification.CENTER)

        outer.append(head)

        steps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        lock_step = () if has_locks else (
            ("sd-lock-symbolic", _("Lock something"),
             _("Choose a folder on the left and give it a lock.")),)

        for icon_name, title, text in (
            *lock_step,
            ("sd-person-add-symbolic", _("They ask, you decide"),
             # D-808: no trades (r/Soulseek moderators' etiquette); a lock is sharing with trust
             _("Everyone sees what has a lock and can ask you for it in Requests. You decide who you "
               "trust.")),
            ("sd-fl-people-team-symbolic", _("Or open it to a group"),
             _("A group opens your locked items to several people at once, like your group of friends."))
        ):
            row = Gtk.Box(spacing=16)
            row.append(self._round_icon(icon_name, valign=Gtk.Align.START))
            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            text_box.append(_label(title, css_classes=("sd-body-strong",)))
            description = _label(text, css_classes=("sd-t2",), wrap=True)
            description.set_max_width_chars(ACCESS_HOW_CHARS)  # a reading width, not the whole box (D-519)
            text_box.append(description)
            row.append(text_box)
            steps.append(row)

        outer.append(steps)

        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        lock_button = Gtk.Button(child=self._icon_and_label("sd-lock-symbolic", _("Lock something…")))
        lock_button.connect("clicked", lambda *_args: self.show_files_view())
        group_button = Gtk.Button(child=self._icon_and_label("sd-users-symbolic", _("Create a group…")))
        group_button.connect("clicked", lambda *_args: self.groups_list.on_new_group())
        # The page's main action in the accent colour (D-360): locking in People, the group in Groups
        add_css_class(group_button if view_id == "groups" or has_locks else lock_button, "suggested-action")

        if not has_locks:
            buttons.append(lock_button)

        buttons.append(group_button)
        outer.append(buttons)
        return outer

    @staticmethod
    def _create_empty_state(icon_name, title_text, text, button=None):
        """As the other empty pages (W-Buides): icon, title, a short explanation and maybe a button
        (PC review E9, D-332)."""

        # D-404: the common StateView. A button of our own keeps its accent colour (the page's main action)
        state = StateView(icon_name)
        state.show_empty(title_text, text)

        if button is not None:
            button.set_halign(Gtk.Align.CENTER)
            button.set_margin_top(4)
            state.widget.append(button)

        return state.widget

    @staticmethod
    def _round_icon(icon_name, valign=Gtk.Align.CENTER):
        """A symbol in a grey circle of 32 px, the size of a small avatar: groups and the steps of Access."""

        holder = Gtk.CenterBox(valign=valign, halign=Gtk.Align.START, hexpand=False)
        add_css_class(holder, "sd-round-icon")
        holder.set_center_widget(Gtk.Image(icon_name=icon_name))
        holder.set_size_request(32, 32)
        return holder

    def _create_access_card(self):
        """The box on the right of Access (D-744): a 48 px header on the line of the list's header (D-546)
        and its content under it, 16 px from the edges, sections 24 px apart, as the details pane (D-734)."""

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        add_css_class(card, "sd-card")
        header = Gtk.Box(spacing=12)
        add_css_class(header, "sd-access-detail-header")
        card.append(header)
        sdlayout.add_header_line(card, header)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, margin_start=16, margin_end=16,
                          margin_top=16, margin_bottom=16)
        card.append(Gtk.ScrolledWindow(child=content, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        return card, header, content

    def _build_access_nav(self):
        """D-772, D-775: Requests · Users · Groups at the top of the box, without a title, a line, and the folder
        tree under it: the same place and the same piece as Following · Discover · Rooms at the top of Social's
        list (D-751, sdlayout.nav_list), each with its number."""

        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(column, "sd-social-list")
        nav_list, rows = sdlayout.nav_list((
            ("requests", "sd-lock-symbolic", _("Requests")),
            ("people", "sd-person-symbolic", _("Users")),
            ("groups", "sd-users-symbolic", _("Groups"))
        ), self.on_access_nav_activated)

        for view_id, row in rows.items():
            row.sd_view = view_id
            self.access_nav_rows[view_id] = row

        column.append(nav_list)
        separator = Gtk.Separator()
        add_css_class(separator, "sd-social-separator")
        column.append(separator)
        return column

    def _build_access_view(self):
        """D-772 (replaces the page of D-744): the list chosen under the tree in the middle box, with a 48 px header
        that says what there is, and what you choose in it on the right, in a 360 px pane as the details of a
        folder (D-734). Requests, Users and Groups keep their rows and details."""

        from pynicotine.gtkgui.sdgroups import GroupsList  # pylint: disable=import-outside-toplevel

        self.groups_list = GroupsList(self.window, changed_callback=self._groups_changed, real_name_func=_real_name)
        self.selected_person = None
        self.selected_group_id = None

        page = Gtk.Box(spacing=12, vexpand=True)

        # The list: the header has the tree's button (a mirror of the path bar's, so the tree comes back in a
        # narrow window), the title and the action of the view
        list_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        add_css_class(list_card, "sd-card")
        header = Gtk.Box(spacing=8)
        add_css_class(header, "sd-access-list-header")  # 12 px, as the path bar: ◫ doesn't move (D-772)
        self.access_tree_button = Gtk.ToggleButton(icon_name="sd-panel-left-symbolic", valign=Gtk.Align.CENTER,
                                                   tooltip_text=_("Show the folder tree"))
        self.access_tree_button.add_css_class("flat")
        self.access_tree_button.add_css_class("sd-icon-button")
        sdkeyboard.set_name(self.access_tree_button, _("Show the folder tree"))
        self.access_tree_button.set_active(self.tree_button.get_active())
        self.access_tree_button.connect(
            "toggled", lambda button: self.tree_button.set_active(button.get_active()))
        header.append(self.access_tree_button)
        self.access_title = _label(css_classes=("sd-box-title",))
        self.access_title.set_valign(Gtk.Align.CENTER)
        self.access_title.set_hexpand(True)
        header.append(self.access_title)

        self.new_group_button = Gtk.Button(child=self._icon_and_label("sd-add-symbolic", _("New group…")),
                                           valign=Gtk.Align.CENTER, visible=False)
        self.new_group_button.connect("clicked", self.groups_list.on_new_group)
        header.append(self.new_group_button)

        # D-708: the rules are in Settings; from Requests, the way there
        self.rules_button = Gtk.Button(child=self._icon_and_label("sd-fl-gavel-symbolic", _("Automatic rules")),
                                       valign=Gtk.Align.CENTER, visible=False,
                                       tooltip_text=_("Who is accepted without asking you and which repeated "
                                                      "requests are ignored"))
        self.rules_button.connect("clicked", self.on_show_rules)
        header.append(self.rules_button)
        self.compact_labels += [(self.new_group_button, self.new_group_button.get_child().get_last_child()),
                                (self.rules_button, self.rules_button.get_child().get_last_child())]
        list_card.append(header)
        sdlayout.add_header_line(list_card, header)

        self.access_list_stack = Gtk.Stack(vexpand=True, hhomogeneous=False)
        list_card.append(self.access_list_stack)
        # D-401: the list doesn't set the window's minimum width (Snap, half a screen)
        page.append(Gtk.ScrolledWindow(child=list_card, hexpand=True, vexpand=True,
                                       hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                       vscrollbar_policy=Gtk.PolicyType.NEVER))

        # Users: one row per person
        self.people_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.people_list.add_css_class("sd-request-list")
        self.people_list.connect("row-selected", self.on_person_selected)
        people_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        people_box.append(Gtk.ScrolledWindow(child=self.people_list, vexpand=True,
                                             hscrollbar_policy=Gtk.PolicyType.NEVER))
        # D-709: «Nobody can download N locked files» shows them, in the folders
        self.access_nobody = Gtk.Button(halign=Gtk.Align.START, margin_start=8, margin_end=8, margin_top=8,
                                        margin_bottom=8, visible=False,
                                        tooltip_text=_("Everything you've locked, in one list"))
        add_css_class(self.access_nobody, "sd-link")
        self.access_nobody.connect("clicked", self.on_show_locked_list)
        people_box.append(self.access_nobody)
        self.access_list_stack.add_named(people_box, "people")

        # Groups: one row per group
        self.group_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.group_list.add_css_class("sd-request-list")
        self.group_list.connect("row-selected", self.on_group_selected)
        self.access_list_stack.add_named(Gtk.ScrolledWindow(child=self.group_list, vexpand=True,
                                                            hscrollbar_policy=Gtk.PolicyType.NEVER), "groups")

        # Requests: the pending ones and the answers under them (D-708)
        self.access_list_stack.add_named(Gtk.ScrolledWindow(child=self.request_list_content, vexpand=True,
                                                            hscrollbar_policy=Gtk.PolicyType.NEVER), "requests")
        self.access_list_stack.add_named(self._create_empty_state(
            "sd-lock-symbolic", _("No pending requests"),
            _("When someone asks for one of your locked files, the request will show up here.")), "requests-empty")

        # With nobody or no groups yet: what Access is for, in three steps, in the middle box (D-744)
        self.access_how = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        self.access_list_stack.add_named(self.access_how, "how")

        # What you chose, in the 360 px pane on the right
        self.access_detail_stack = Gtk.Stack(vexpand=True, hexpand=False, hhomogeneous=False)
        self.access_detail_stack.set_size_request(DETAILS_PANE_WIDTH, -1)
        self.request_detail_card.set_hexpand(False)
        self.access_detail_stack.add_named(self.request_detail_card, "requests")
        card, self.person_header, self.person_content = self._create_access_card()
        card.set_hexpand(False)
        self.access_detail_stack.add_named(card, "people")
        card, self.group_header, self.group_content = self._create_access_card()
        card.set_hexpand(False)
        self.access_detail_stack.add_named(card, "groups")
        # As wide as it asks (360), never as wide as its longest line (D-746): what's long wraps or is cut
        self.access_detail_holder = Gtk.ScrolledWindow(
            child=self.access_detail_stack, hexpand=False, vexpand=True, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
            vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=False, width_request=DETAILS_PANE_WIDTH)
        page.append(self.access_detail_holder)
        return page

    def _current_access_view(self):
        return self.access_view or "people"

    def _update_access_title(self):
        """The title of the list says what there is, as «2 unread · 6 conversations» in the Chat (D-520)."""

        view_id = self._current_access_view()
        num_people = len(self.access_people)
        num_groups = len(self.access_groups)

        # D-751: with nothing, the number too («0 groups»): the empty state under it says what to do
        if view_id == "people":
            text = ngettext("%(num)s user has access", "%(num)s users have access", num_people) % {
                "num": humanize(num_people)}
        elif view_id == "groups":
            text = ngettext("%(num)s group", "%(num)s groups", num_groups) % {"num": humanize(num_groups)}
        else:
            text = ngettext("%(num)s pending request", "%(num)s pending requests", self.num_pending_requests) % {
                "num": humanize(self.num_pending_requests)}

        self.access_title.set_text(text)

    def _show_access_detail(self):

        view_id = self._current_access_view()

        if view_id == "requests":
            has_answers = self.answered_list.get_visible()
            self.access_list_stack.set_visible_child_name(
                "requests" if self.num_pending_requests or has_answers else "requests-empty")
            # The pane only with a request to answer: an empty pane says nothing (D-772)
            self.access_detail_holder.set_visible(bool(self.num_pending_requests))
            self.access_detail_stack.set_visible_child_name("requests")
            return

        items = self.access_people if view_id == "people" else self.access_groups

        if not items:
            _clear(self.access_how)
            self.access_how.append(self._create_how_access_works(view_id))
            self.access_list_stack.set_visible_child_name("how")
            self.access_detail_holder.set_visible(False)
            return

        self.access_list_stack.set_visible_child_name(view_id)

        if view_id == "people":
            self._fill_person_detail(self.selected_person)
        else:
            self._fill_group_detail(self.selected_group_id)

        self.access_detail_holder.set_visible(True)
        self.access_detail_stack.set_visible_child_name(view_id)

    def on_show_locked_list(self, *_args):

        self.show_files_view()
        self.locked_button.set_active(True)

    def on_show_rules(self, *_args):
        self.window.application.on_preferences(page_id="shares")

    def show_groups(self, group_id=None):
        """«Change…» in a person's card, in Users, comes here (D-331); a group's chip in a user's detail too."""

        if group_id is not None:
            self.selected_group_id = group_id
            self._select_access_row(self.group_list, group_id)

        self.show_access_view("groups")

    def _groups_changed(self):
        self.refresh_access()
        self.refresh_files()

    def on_compact_changed(self, is_compact):
        """D-401: under 1008 px the buttons keep their icon (the name goes to the tooltip), as a CommandBar."""

        self.is_compact = is_compact

        for button, label in self.compact_labels:
            label.set_visible(not is_compact)

            if button is not None:
                button.set_tooltip_text(label.get_label() if is_compact else None)

        # As File Explorer in a narrow window: the tree hides by itself (the button shows it again), and
        # comes back as you left it when there's room
        self._compact_changing = True
        self.tree_button.set_active(not is_compact and config.sections["souldigger"].get("myshares_show_tree", True))
        self._compact_changing = False

    @staticmethod
    def _avatar(username, large=False, valign=Gtk.Align.CENTER):
        """D-553 (5): the same picture as in the chat, in the person's colour and with their status."""

        from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar  # pylint: disable=import-outside-toplevel

        avatar = PersonAvatar(username, size="normal" if large else "small",
                              status=core.users.statuses.get(username)).widget
        avatar.set_valign(valign)
        return avatar

    @staticmethod
    def _icon_and_label(icon_name, text, css_classes=()):

        box = Gtk.Box(spacing=6)
        box.append(Gtk.Image(icon_name=icon_name))
        box.append(_label(text, css_classes=css_classes, ellipsize=False))
        return box

    def _collect_access(self, database):
        """Who has access to what: {username: [grant, …]} (by group too) and the groups with their members."""

        people = {}
        groups = []

        if database is None:
            return people, groups

        grants = database.get_grants()

        for grant in grants:
            if grant["group_id"] is not None:
                for username in database.get_group_members(grant["group_id"]):
                    people.setdefault(username, []).append(grant)
                continue

            people.setdefault(grant["username"], []).append(grant)

        for group in database.get_groups():
            groups.append({
                "id": group["id"], "name": group["name"], "members": database.get_group_members(group["id"]),
                "grants": [grant for grant in grants if grant["group_id"] == group["id"]]
            })

        people = dict(sorted(people.items(), key=lambda item: item[0].lower()))
        return people, groups

    def refresh_access(self):

        if not hasattr(self, "access_detail_stack"):
            return

        database = _get_database()
        self.access_people, self.access_groups = self._collect_access(database)
        self.groups_list.refresh()

        # Nobody can download them: locked files nobody has access to (counted in files, as the status bar)
        locked_without_access = []

        if database is not None:
            granted_paths = {grant["path"] for grant in database.get_grants()}
            locked_files = (core.shares.share_dbs.get("buddy_files") or {}) if core.shares is not None else {}

            for file_path in locked_files:
                if not any(path_is_inside(file_path, granted_path, database.case_insensitive_paths)
                           for granted_path in granted_paths):
                    locked_without_access.append(os.path.basename(file_path))

        if len(locked_without_access) == 1:
            self.access_nobody.set_label(
                _("Nobody can download “%(item)s”") % {"item": locked_without_access[0]})
        elif locked_without_access:
            self.access_nobody.set_label(
                ngettext("Nobody can download %(num)s locked file", "Nobody can download %(num)s locked files",
                         len(locked_without_access)) % {"num": humanize(len(locked_without_access))})

        self.access_nobody.set_visible(bool(locked_without_access) and bool(self.access_people))

        # D-787: Users and Groups carry no number in the list on the left: they're totals, which the header of
        # the middle box already says («4 users have access»); only Requests, which wait for you, has one

        # The lists. What was chosen stays chosen; the first one otherwise (as the requests)
        if self.selected_person not in self.access_people:
            self.selected_person = next(iter(self.access_people), None)

        group_ids = [group["id"] for group in self.access_groups]

        if self.selected_group_id not in group_ids:
            self.selected_group_id = group_ids[0] if group_ids else None

        self._refreshing_access = True
        _clear(self.people_list)

        for username, grants in self.access_people.items():
            self.people_list.append(self._create_person_row(username, grants))

        _clear(self.group_list)

        for group in self.access_groups:
            self.group_list.append(self._create_group_row(group))

        self._select_access_row(self.people_list, self.selected_person)
        self._select_access_row(self.group_list, self.selected_group_id)
        self._refreshing_access = False

        self._update_access_title()
        self._show_access_detail()

    @staticmethod
    def _select_access_row(list_box, key):

        index = 0

        while (row := list_box.get_row_at_index(index)) is not None:
            if row.sd_key == key:
                list_box.select_row(row)
                return

            index += 1

    def _create_person_row(self, username, grants):

        names = sorted({_real_name(grant["path"]) for grant in grants}, key=str.lower)
        item_text = names[0] if len(names) == 1 else _("%(item)s and %(num)s more") % {
            "item": names[0], "num": len(names) - 1}

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        top = Gtk.Box(spacing=6)
        top.append(_label(username, css_classes=("sd-request-name",)))
        top.append(Gtk.Box(hexpand=True))

        # The nearest end of access, when it ends (as the time of a request)
        expiries = [grant["expires_at"] for grant in grants if grant["expires_at"]]

        if expiries:
            top.append(_label(_format_expiry(min(grants, key=lambda grant: grant["expires_at"] or float("inf"))),
                              css_classes=("dim-label",)))

        text_box.append(top)
        text_box.append(self._icon_and_label("sd-lock-symbolic", item_text, css_classes=("dim-label",)))

        row_box = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        row_box.append(self._avatar(username))
        row_box.append(text_box)
        # The person's menu, the same everywhere (D-332, D-590)
        add_person_menu(row_box, self.window.application, lambda username=username: username)

        row = Gtk.ListBoxRow(child=row_box)
        row.sd_key = username
        return row

    def _create_group_row(self, group):

        num_members = len(group["members"])
        num_grants = len(group["grants"])
        text = ngettext("%(num)s user", "%(num)s users", num_members) % {"num": humanize(num_members)}
        text += " · " + (ngettext("opens %(num)s thing", "opens %(num)s things", num_grants) % {
            "num": humanize(num_grants)} if num_grants else _("opens nothing yet"))

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        text_box.append(_label(group["name"], css_classes=("sd-request-name",)))
        text_box.append(_label(text, css_classes=("dim-label",)))

        row_box = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        row_box.append(self._round_icon("sd-fl-people-team-symbolic"))
        row_box.append(text_box)

        row = Gtk.ListBoxRow(child=row_box)
        row.sd_key = group["id"]
        return row

    def on_person_selected(self, _list_box, row):

        if row is None or getattr(self, "_refreshing_access", False):
            return

        self.selected_person = row.sd_key
        self._fill_person_detail(row.sd_key)

    def on_group_selected(self, _list_box, row):

        if row is None or getattr(self, "_refreshing_access", False):
            return

        self.selected_group_id = row.sd_key
        self._fill_group_detail(row.sd_key)

    def _where(self, path):
        """«musica › Electrònica»: the folder where it is, from the shared folder (as the details pane)."""

        root_path = self._get_root_path(path)
        parent_path = os.path.dirname(path)

        if root_path is None or parent_path == os.path.dirname(root_path.rstrip(os.sep)):
            return ""

        relative = os.path.relpath(parent_path, os.path.dirname(root_path.rstrip(os.sep)))
        return relative.replace(os.sep, " › ").replace("/", " › ")

    def _access_thing_row(self, grant, sub_parts, remove_tooltip=None, remove_callback=None):
        """A locked thing in the detail: its lock, its name (a link to it, D-709), where it is and how."""

        database = _get_database()
        path = self._real_path(grant["path"])
        mode = database.get_path_mode(path) if database is not None else None

        row = Gtk.Box(spacing=12)
        add_css_class(row, "sd-access-row")
        row.append(Gtk.Image(icon_name="sd-eye-off-symbolic" if mode == PathMode.INVISIBLE else "sd-lock-symbolic",
                             valign=Gtk.Align.START, margin_top=4))
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, hexpand=True)
        link = Gtk.Button(label=_real_name(path), halign=Gtk.Align.START,
                          tooltip_text=_("Show it in its folder"))
        add_css_class(link, "sd-link")
        add_css_class(link, "sd-access-link")
        link.get_child().set_ellipsize(Pango.EllipsizeMode.END)
        link.connect("clicked", lambda *_args: self.show_item(grant["path"]))
        text_box.append(link)
        where = self._where(path)
        text_box.append(_label(" · ".join(part for part in [where] + sub_parts if part), css_classes=("sd-t2",)))
        row.append(text_box)

        if remove_callback is not None:
            remove_button = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=remove_tooltip,
                                       valign=Gtk.Align.CENTER)
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-icon-button")
            remove_button.connect("clicked", lambda *_args: remove_callback())
            row.append(remove_button)

        return row

    def _access_section(self, box, title):

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        section.append(_label(title, css_classes=("sd-body-strong",)))
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        section.append(content)
        box.append(section)
        return content

    def _give_more_box(self, box, granted_paths, username=None, group_id=None):
        """«Give access to something else»: one of your locked things they don't have yet, and «Give access»."""

        database = _get_database()
        rows = [row for row in self._get_locked_rows(database)
                if database is not None and database.normalize_path(row["path"]) not in granted_paths]
        content = self._access_section(box, _("Give access to something else"))

        if not rows:
            content.append(_label(_("They already have everything you've locked.") if username
                                  else _("The group already opens everything you've locked."),
                                  css_classes=("sd-t2",), wrap=True))
            return

        line = Gtk.Box(spacing=8)  # D-772: as wide as the 360 px pane
        dropdown = Gtk.DropDown(model=Gtk.StringList(strings=[row["name"] for row in rows]), enable_search=True,
                                tooltip_text=_("One of your locked folders or files"), hexpand=True)
        dropdown.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        give_button = Gtk.Button(label=_("Give access"))
        add_css_class(give_button, "suggested-action")

        def on_give(*_args):
            position = dropdown.get_selected()

            if position == Gtk.INVALID_LIST_POSITION or database is None:
                return

            database.grant(rows[position]["path"], username=username, group_id=group_id)
            core.shares.rescan_shares()
            self._after_access_changed()

        give_button.connect("clicked", on_give)
        line.append(dropdown)
        line.append(give_button)
        content.append(line)

    def _detail_header(self, header, picture, title, subtitle, buttons):

        _clear(header)
        header.append(picture)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        names.append(_label(title, css_classes=("sd-body-strong",)))

        if subtitle:
            names.append(_label(subtitle, css_classes=("sd-t2",)))

        header.append(names)

        header.append(self._pane_buttons(buttons))

    def _pane_buttons(self, buttons):
        """The buttons of a header of the pane, 8 px apart (as the buttons of a CommandBar)."""

        box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)

        for icon_name, label, callback in buttons:
            box.append(self._pane_button(icon_name, label, callback))

        return box

    @staticmethod
    def _pane_button(icon_name, label, callback):
        """D-772: in the 360 px pane the buttons of the header keep only their icon, with the name in the tooltip,
        as the labels of a CommandBar that don't fit (D-401, D-760)."""

        button = Gtk.Button(icon_name=icon_name, tooltip_text=label, valign=Gtk.Align.CENTER)
        add_css_class(button, "sd-pane-icon-button")  # 32 × 32, as a Fluent button with only an icon
        sdkeyboard.set_name(button, label)
        button.connect("clicked", callback)
        return button

    def _fill_person_detail(self, username):

        _clear(self.person_content)
        grants = self.access_people.get(username)

        if not grants:
            _clear(self.person_header)
            return

        status = core.users.statuses.get(username)
        status_text = {UserStatus.ONLINE: _("Online"), UserStatus.AWAY: _("Away")}.get(status, _("Offline"))
        self._detail_header(self.person_header, self._avatar(username), username, status_text, (
            ("sd-person-symbolic", _("Profile"), lambda *_args: core.userinfo.show_user(username)),
            ("sd-chat-symbolic", _("Message"), lambda *_args: core.privatechat.show_user(username))
        ))

        content = self._access_section(self.person_content, _("What they can access"))

        for grant in sorted(grants, key=lambda grant: _real_name(grant["path"]).lower()):
            if grant["group_id"] is not None:
                content.append(self._access_thing_row(
                    grant, [_("Group: %(group)s") % {"group": grant["group_name"]}, _format_expiry(grant)]))
                continue

            how = _("Individual · request accepted") if grant["request_id"] else _("Individual")
            content.append(self._access_thing_row(
                grant, [how, _format_expiry(grant)], remove_tooltip=_("Remove access"),
                remove_callback=lambda grant_id=grant["id"]: self.on_remove_access(None, [grant_id])))

        # Their groups: each one takes you to it
        content = self._access_section(self.person_content, _("Groups"))
        groups = [group for group in self.access_groups if username in group["members"]]

        if groups:
            chips = Gtk.Box(spacing=6)

            for group in groups:
                chip = Gtk.Button(child=self._icon_and_label("sd-fl-people-team-symbolic", group["name"]))
                add_css_class(chip, "sd-chip")
                chip.connect("clicked", lambda *_args, group_id=group["id"]: self.show_groups(group_id))
                chips.append(chip)

            content.append(chips)
        else:
            content.append(_label(_("Not in any of your groups"), css_classes=("sd-t2",)))

        self._give_more_box(self.person_content,
                            {grant["path"] for grant in grants if grant["group_id"] is None}, username=username)

        self.person_content.append(_label(
            _("If you remove someone's access, they aren't told. What they already downloaded can't be removed from "
              "their computer, but they won't be able to download anything else."), css_classes=("sd-t2",), wrap=True))

    def _fill_group_detail(self, group_id):

        _clear(self.group_content)
        group = next((group for group in self.access_groups if group["id"] == group_id), None)

        if group is None:
            _clear(self.group_header)
            return

        num_members = len(group["members"])
        self._detail_header(
            self.group_header, self._round_icon("sd-fl-people-team-symbolic"), group["name"],
            ngettext("%(num)s user", "%(num)s users", num_members) % {"num": humanize(num_members)}, (
                ("sd-fl-rename-symbolic", _("Rename…"),
                 lambda *_args: self.groups_list.on_rename(None, group["id"], group["name"])),
                ("sd-fl-delete-symbolic", _("Delete"),
                 lambda *_args: self.groups_list.on_delete(None, group["id"], group["name"], num_members))
            ))

        content = self._access_section(self.group_content, _("Opens"))

        for grant in group["grants"]:
            content.append(self._access_thing_row(
                grant, [], remove_tooltip=_("Stop opening it to the group"),
                remove_callback=lambda grant_id=grant["id"]: self.groups_list.on_revoke(grant_id)))

        if not group["grants"]:
            content.append(_label(_("Nothing yet. Lock something and choose this group."),
                                  css_classes=("sd-t2",), wrap=True))

        content = self._access_section(self.group_content, _("Users"))

        for username in group["members"]:
            row = Gtk.Box(spacing=12)
            add_css_class(row, "sd-access-row")
            row.append(self._avatar(username))
            row.append(_label(username, css_classes=("sd-request-name",)))
            row.get_last_child().set_hexpand(True)
            add_person_menu(row, self.window.application, lambda username=username: username)
            remove_button = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=_("Remove from group"),
                                       valign=Gtk.Align.CENTER)
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-icon-button")
            remove_button.connect("clicked", lambda *_args, username=username: self.groups_list.on_remove_member(
                group["id"], username))
            row.append(remove_button)
            content.append(row)

        line = Gtk.Box(spacing=8, margin_top=4)  # D-772: as wide as the 360 px pane
        entry = Gtk.Entry(placeholder_text=_("Username"), hexpand=True, width_chars=8)
        add_button = Gtk.Button(label=_("Add"))  # «Give access» under it has the accent (D-360: only one)

        def on_add(*_args):
            username = entry.get_text().strip()
            database = _get_database()

            if username and database is not None:
                database.add_group_member(group["id"], username)
                self.groups_list._changed()  # pylint: disable=protected-access

        entry.connect("activate", on_add)
        add_button.connect("clicked", on_add)
        line.append(entry)
        line.append(add_button)
        content.append(line)

        self._give_more_box(self.group_content, {grant["path"] for grant in group["grants"]}, group_id=group["id"])

    def _real_path(self, path):
        """Grants keep paths without case on Windows: the real path, from the shared folders down."""

        database = _get_database()

        if database is None:
            return path

        for root_path in self.root_paths:
            normalized_root = database.normalize_path(root_path)

            if path == normalized_root:
                return root_path

            if not database.is_inside(path, root_path):
                continue

            real_path = root_path

            for part in path[len(normalized_root):].strip("\\/").replace("\\", "/").split("/"):
                try:
                    with os.scandir(real_path) as entries:
                        real_name = next((entry.name for entry in entries
                                          if database.normalize_path(entry.name) == part), part)
                except OSError:
                    real_name = part

                real_path = os.path.join(real_path, real_name)

            return real_path

        return path

    def show_item(self, path):
        """Opens the folder where it is, in «Files and locks», and selects it (D-709)."""

        real_path = self._real_path(path)
        self.show_files_view()
        parent_path = os.path.dirname(real_path)

        if self._get_root_path(parent_path) is None:
            self.open_folder(real_path)
            return

        self.open_folder(parent_path)

        def select():
            for index, file_row in enumerate(self.file_rows):
                if file_row["path"] == real_path:
                    self.file_view.scroll_to(index, None, Gtk.ListScrollFlags.FOCUS | Gtk.ListScrollFlags.SELECT,
                                             None)
                    self.file_selection.select_item(index, True)
                    break

            return False

        GLib.idle_add(select)

    def on_remove_access(self, _button, grant_ids):

        database = _get_database()

        if database is not None:
            for grant_id in grant_ids:
                database.revoke_grant(grant_id)

        self.refresh_access()
        self.refresh_files()

    def on_remove_from_group(self, _button, group_id, username):

        database = _get_database()

        if database is not None:
            database.remove_group_member(group_id, username)

        self.refresh_access()
        self.refresh_files()

    # Access requests #

    def _build_requests_view(self):

        # D-772: the pending requests and the answers are the list in the middle box; the request, in the pane on
        # the right. Their library (D-744) is gone: «Folders» opens it in Social, where a person's folders are (D-728)
        self.request_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.request_list.add_css_class("sd-request-list")
        self.request_list.connect("row-selected", self.on_request_selected)

        # D-708: the answers under the pending requests, in grey, as the read mail under the unread
        self.answered_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.answered_list.add_css_class("sd-request-list")
        self.answered_list.add_css_class("sd-answered-list")
        self.answered_title = _label(_("Answers"), css_classes=("sd-t2",), ellipsize=False)
        self.answered_title.set_margin_start(12)
        self.answered_title.set_margin_top(16)
        self.answered_title.set_margin_bottom(4)
        list_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        list_content.append(self.request_list)
        list_content.append(self.answered_title)
        list_content.append(self.answered_list)
        self.request_list_content = list_content

        # The request: who on the 48 px header line (D-546, as a user or a group beside it), the rest under it
        detail_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        add_css_class(detail_card, "sd-card")
        self.request_header = Gtk.Box(spacing=12)
        add_css_class(self.request_header, "sd-access-detail-header")
        detail_card.append(self.request_header)
        sdlayout.add_header_line(detail_card, self.request_header)
        self.request_detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=16,
                                      margin_end=16, margin_top=16, margin_bottom=16)
        self.request_detail.add_css_class("sd-request-detail")
        detail_card.append(Gtk.ScrolledWindow(child=self.request_detail, vexpand=True,
                                              hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.request_detail_card = detail_card

    def _build_access_page(self):
        """D-772: Requests · Users · Groups, chosen under the folder tree (replaces the views of D-708)."""

        self._build_requests_view()
        return self._build_access_view()

    def refresh_requests(self):

        if not hasattr(self, "request_list"):
            return

        database = _get_database()
        pending = database.get_access_requests("pending") if database is not None else []

        _clear(self.request_list)
        selected_row = None

        for request in pending:
            items = database.get_access_request_items(request["id"])
            names = [item["name"] or _real_name(item["path"]) for item in items]
            item_text = names[0] if len(names) == 1 else _("%(item)s and %(num)s more") % {
                "item": names[0], "num": len(names) - 1}

            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            top = Gtk.Box(spacing=6)
            top.append(_label(request["username"], css_classes=("sd-request-name",)))

            if core.souldigger.uses_souldigger(request["username"]):
                top.append(self._souldigger_mark())

            top.append(Gtk.Box(hexpand=True))
            top.append(_label(_format_when(request["created_at"]), css_classes=("dim-label",)))
            text_box.append(top)
            text_box.append(self._icon_and_label("sd-lock-symbolic", item_text))

            row_box = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
            row_box.append(self._avatar(request["username"], valign=Gtk.Align.START))
            row_box.append(text_box)

            row = Gtk.ListBoxRow(child=row_box)
            row.request_id = request["id"]
            self.request_list.append(row)

            if request["id"] == self.current_request_id:
                selected_row = row

        if selected_row is None:
            selected_row = self.request_list.get_row_at_index(0)

        self.request_list.select_row(selected_row)

        if selected_row is None:
            self.current_request_id = None
            self._show_request_detail(None)

        # Answers (D-708): under the pending ones, in grey, newest first
        _clear(self.answered_list)
        num_answered = 0

        for request in database.get_access_requests("answered")[:200] if database is not None else []:
            for item in database.get_access_request_items(request["id"]):
                result = _("Access given") if item["result"] == "granted" else _("Denied")
                text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
                top = Gtk.Box(spacing=6)
                top.append(_label(request["username"], css_classes=("sd-request-name",)))
                top.append(Gtk.Box(hexpand=True))
                top.append(_label(_format_when(request["answered_at"]), css_classes=("dim-label",)))
                text_box.append(top)
                text_box.append(_label(f"{result} · {item['name'] or _real_name(item['path'])}",
                                       css_classes=("dim-label",)))

                row_box = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
                row_box.append(self._avatar(request["username"], valign=Gtk.Align.START))
                row_box.append(text_box)
                add_person_menu(row_box, self.window.application, lambda username=request["username"]: username)
                self.answered_list.append(row_box)
                num_answered += 1

        self.answered_title.set_visible(bool(num_answered))
        # The answers right under the pending ones
        self.answered_list.set_visible(bool(num_answered))

        self.num_pending_requests = len(pending)
        self.refresh_details()  # D-734: the pending requests show in the details pane

        # Number of pending requests beside «Requests», under the tree; the list's title says it too (D-772)
        self._set_access_nav_count("requests", len(pending))

        if hasattr(self, "access_detail_stack"):
            self._update_access_title()

            if self._current_access_view() == "requests":
                self._show_access_detail()

    def on_request_selected(self, _list_box, row):

        if row is None:
            return

        self.current_request_id = row.request_id
        self._show_request_detail(row.request_id)

    def _show_request_detail(self, request_id):

        _clear(self.request_detail)
        _clear(self.request_header)
        self.request_item_switches = {}
        database = _get_database()

        if request_id is None or database is None:
            return

        request = database.get_access_request(request_id)

        if request is None:
            return

        username = request["username"]
        person = database.get_person(username)
        is_following = person is not None and bool(person["following"])
        relation = [_("You follow them")] if is_following else []  # D-189: no «You don't follow them» label

        if core.souldigger.uses_souldigger(username):
            relation.append(_("uses Digsikah") if relation else _("Uses Digsikah"))

        # Who: avatar, name, Profile / Follow / Message, on the header line (D-744)
        header = self.request_header
        header.append(self._avatar(username))
        name_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        name_row = Gtk.Box(spacing=6)
        name_row.append(_label(username, css_classes=("sd-body-strong",)))

        if core.souldigger.uses_souldigger(username):
            name_row.append(self._souldigger_mark())

        name_box.append(name_row)

        if relation:
            name_box.append(_label(" · ".join(relation), css_classes=("dim-label",), wrap=True))
        header.append(name_box)

        buttons = [
            ("sd-person-symbolic", _("Profile"), lambda *_a: core.userinfo.show_user(username))
        ]

        if not is_following:
            buttons.append(("sd-person-add-symbolic", _("Follow"),
                            lambda *_a: self.on_follow(username, request_id)))

        buttons.append(("sd-chat-symbolic", _("Message"), lambda *_a: core.privatechat.show_user(username)))
        # D-523: as the button that opens someone's folders in Discover and Users
        buttons.append(("sd-browse-symbolic", _("Folders"), lambda *_a: core.userbrowse.browse_user(username)))

        header.append(self._pane_buttons(buttons))

        # What we know about them, from our own history
        stats = self._create_request_stats(username, database, person)
        self.request_detail.append(stats)
        self.request_detail.append(Gtk.Separator(margin_top=4, margin_bottom=4))

        # What they ask for: one switch per thing when there's more than one (D-024)
        items = database.get_access_request_items(request_id)
        self.request_detail.append(_label(_("Asks for access to"), css_classes=("dim-label",)))

        for item in items:
            row = Gtk.Box(spacing=8)
            row.append(Gtk.Image(icon_name="sd-lock-symbolic"))
            row.append(_label(item["name"] or _real_name(item["path"]), css_classes=("sd-request-item",)))
            row.append(_label(self._describe_item(item["path"]), css_classes=("dim-label",)))

            if len(items) > 1:
                switch = Gtk.Switch(active=True, valign=Gtk.Align.CENTER, halign=Gtk.Align.END, hexpand=True)
                self.request_item_switches[item["path"]] = switch
                row.append(switch)

            self.request_detail.append(row)

        if len(items) == 1:
            mode = database.get_effective_rule(items[0]["path"])[1]
            current = {PathMode.LOCKED: _("On request"), PathMode.INVISIBLE: _("Hidden")}.get(
                mode, _("No lock"))
            self.request_detail.append(_label(_("Current lock: %(lock)s") % {"lock": current},
                                              css_classes=("dim-label",)))

        if request["message"]:
            self.request_detail.append(_label(_("Their message"), css_classes=("dim-label",)))
            message = _label(request["message"], wrap=True)
            message.add_css_class("sd-quote")
            self.request_detail.append(message)

        self.request_detail.append(_label(_("Your reply · optional"), css_classes=("dim-label",)))
        self.reply_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False,
                                       top_margin=8, bottom_margin=8, left_margin=10, right_margin=10)
        self.reply_view.add_css_class("sd-reply")
        self.reply_view.set_size_request(-1, 64)
        reply_placeholder = _label(
            _("For example: “I'll give it to you if you send me Haha Sound” · it's sent as a private message, "
              "whether you accept or not"), css_classes=("dim-label",), wrap=True)
        reply_placeholder.set_can_target(False)
        reply_placeholder.set_valign(Gtk.Align.START)
        reply_placeholder.set_margin_start(10)
        reply_placeholder.set_margin_end(10)  # D-772: in the 360 px pane its end was cut
        reply_placeholder.set_margin_top(8)
        reply_overlay = Gtk.Overlay(child=self.reply_view)
        reply_overlay.add_overlay(reply_placeholder)
        self.reply_view.get_buffer().connect(
            "changed", lambda buffer: reply_placeholder.set_visible(buffer.get_char_count() == 0))
        self.request_detail.append(reply_overlay)

        # «Dona-li accés 7 dies» with the duration menu (Windows 11 SplitButton, the same piece as «Clear finished»
        # in Transfers, D-751), and Deny
        last_duration = config.sections["souldigger"]["last_grant_duration"]
        self.grant_duration = last_duration if last_duration in DURATION_LABELS else GrantDuration.WEEK

        self.give_button = Gtk.Button()
        self.give_button.add_css_class("suggested-action")
        self.give_button.connect("clicked", self.on_give_access, request_id, items)

        # 19-12: the ⌄ opens a Windows menu with the four durations as radio items, the current one marked (as the
        # MenuFlyout of a WinUI SplitButton), instead of four centred flat buttons that didn't say which one was on
        duration_menu = Gio.Menu()

        for duration, duration_label in DURATION_LABELS.items():
            item = Gio.MenuItem.new(duration_label, None)
            item.set_action_and_target_value("sdgrant.duration", GLib.Variant("s", duration))
            duration_menu.append_item(item)

        duration_action = Gio.SimpleAction.new_stateful(
            "duration", GLib.VariantType.new("s"), GLib.Variant("s", self.grant_duration))
        duration_action.connect("change-state", self.on_duration_chosen)
        duration_actions = Gio.SimpleActionGroup()
        duration_actions.add_action(duration_action)

        duration_button = Gtk.MenuButton(menu_model=duration_menu, icon_name="sd-chevron-down-symbolic")
        duration_button.add_css_class("suggested-action")
        duration_button.add_css_class("sd-chevron-menu")  # D-825: the ˅ nudges down while pressed
        self.duration_button = duration_button

        split_button = Gtk.Box()
        split_button.add_css_class("linked")
        split_button.add_css_class("sd-split-button")
        split_button.insert_action_group("sdgrant", duration_actions)
        split_button.append(self.give_button)
        split_button.append(duration_button)
        self._update_give_button()

        deny_button = Gtk.Button(child=self._icon_and_label("sd-prohibited-symbolic", _("Deny")))
        deny_button.connect("clicked", self.on_deny, request_id)

        # The buttons stay at the bottom of the card, below a line
        self.request_detail.append(Gtk.Box(vexpand=True))
        self.request_detail.append(Gtk.Separator(margin_top=8))

        buttons = Gtk.Box(spacing=12, margin_top=4)
        buttons.append(split_button)
        # D-772: in the 360 px pane «We remember the last duration» goes to the tooltip of the arrow
        duration_button.set_tooltip_text(_("We remember the last duration"))
        buttons.append(Gtk.Box(hexpand=True))
        buttons.append(deny_button)
        self.request_detail.append(buttons)

    @classmethod
    def _create_request_stats(cls, username, database, person):

        # D-772: in the 360 px pane, two columns; a title that doesn't fit goes on two lines (as D-760)
        stats = Gtk.Grid(column_spacing=16, row_spacing=12, column_homogeneous=True)
        watched_user = core.users.watched.get(username)
        browsed_user = core.userbrowse.users.get(username)
        num_shared = browsed_user.num_files if browsed_user is not None else None

        if num_shared is None and watched_user is not None:
            num_shared = watched_user.stats.num_files or None

        stat_rows = [
            (_("Shares"), cls._files_text(num_shared)) if num_shared is not None else None,
            (_("Downloaded from you"), cls._files_text(database.count_finished_transfers(username, "up"))),
            (_("You downloaded from them"), cls._files_text(database.count_finished_transfers(username, "down"))),
            (_("Your rating"), None)
        ]

        for index, stat_row in enumerate(row for row in stat_rows if row is not None):
            title, value = stat_row
            stat = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title_label = _label(title, css_classes=("dim-label",), wrap=True)
            title_label.set_natural_wrap_mode(Gtk.NaturalWrapMode.WORD)
            stat.append(title_label)
            stat.append(_label(value, css_classes=("heading",)) if value is not None
                        else cls._stars(person["stars"] if person is not None else None))
            stats.attach(stat, index % 2, index // 2, 1, 1)

        return stats

    @staticmethod
    def _souldigger_mark():

        mark = Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah"))
        add_css_class(mark, "sd-accent-icon")
        return mark

    @staticmethod
    def _stars(stars):
        """Five stars, the given ones in the accent colour (W-Peticions)."""

        box = Gtk.Box(spacing=2, tooltip_text=_("Not rated") if stars is None else None)

        for index in range(5):
            # The same star icons as the rating in Users, not a ★ character (it was smaller and grey)
            is_on = stars is not None and index < stars
            star = Gtk.Image(icon_name="sd-star-filled-symbolic" if is_on else "sd-star-symbolic")
            add_css_class(star, "sd-star-on" if is_on else "sd-star-off")
            box.append(star)

        return box

    @staticmethod
    def _files_text(num):
        return ngettext("%(num)s file", "%(num)s files", num) % {"num": num}

    @staticmethod
    def _describe_item(path):
        """« · carpeta · 14 fitxers · 612 MB» or « · 18 MB»."""

        encoded_path = encode_path(path, prefix=False)

        try:
            if not os.path.isdir(encoded_path):
                return "· " + human_size(os.path.getsize(encoded_path))

            num_files = total_size = 0

            for folder_path, _folders, files in os.walk(encoded_path):
                for file_name in files:
                    num_files += 1
                    total_size += os.path.getsize(os.path.join(folder_path, file_name))

        except OSError:
            return ""

        return " · ".join(("", _("folder"), ngettext("%(num)s file", "%(num)s files", num_files) % {
            "num": num_files}, human_size(total_size))).strip()

    def _update_give_button(self):
        self.give_button.set_label(GIVE_ACCESS_LABELS[self.grant_duration])

    def on_duration_chosen(self, action, state):

        action.set_state(state)
        self.grant_duration = state.get_string()
        self._update_give_button()

    def on_follow(self, username, request_id):

        database = _get_database()

        if database is not None:
            database.follow(username)

        self._show_request_detail(request_id)

    def _get_reply(self):

        buffer = self.reply_view.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip() or None

    def on_give_access(self, _button, request_id, items):

        duration = self.grant_duration
        granted_paths = [
            item["path"] for item in items
            if item["path"] not in self.request_item_switches or self.request_item_switches[item["path"]].get_active()
        ]
        core.accessrequests.answer(request_id, granted_paths, duration=duration,
                                   reply=self._get_reply())

    def on_deny(self, _button, request_id):
        core.accessrequests.deny(request_id, reply=self._get_reply())
