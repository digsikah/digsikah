# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared folders: your folders and their locks, who has access, and access requests."""

import os

from bisect import bisect_left
from datetime import date
from random import randrange
from weakref import WeakSet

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
from pynicotine.gtkgui import sdflaccheck
from pynicotine.gtkgui import sdtagsdialog
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui import sdopen
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.sdrequestcard import MAX_QUALITY_SONGS
from pynicotine.gtkgui.sdcollectionpage import format_duration
from pynicotine.gtkgui.sdcollectionpage import get_artist_text
from pynicotine.gtkgui.sddetails import DetailsCover
from pynicotine.gtkgui.sddetails import FolderAlbums
from pynicotine.gtkgui.sddetails import FolderContents
from pynicotine.gtkgui.sddetails import SharedSongs
from pynicotine.gtkgui.sddetails import create_album_row
from pynicotine.gtkgui.sddetails import create_song_row
from pynicotine.gtkgui.sddetails import get_pictured_artist
from pynicotine.gtkgui.sddetails import read_full_title
from pynicotine.gtkgui.sddetails import read_song
from pynicotine.gtkgui.sdrequestcard import BackgroundReader
from pynicotine.gtkgui.sdrequestcard import COMPILATIONS_ICON
from pynicotine.gtkgui.sdrequestcard import RequestedCard
from pynicotine.gtkgui.sdrequestcard import RequestedItems
from pynicotine.gtkgui.sdrequestcard import get_facts
from pynicotine.gtkgui.sdrequestcard import get_full_title
from pynicotine.gtkgui.dialogs.fileproperties import FileProperties
from pynicotine.gtkgui.sdgroups import remove_access
from pynicotine.gtkgui.widgets import sdkeyboard
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.columnview import add_unselect_on_empty_click
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.dialogs import MessageDialog
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.filechooser import FolderChooser
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdnote import open_folder
from pynicotine.gtkgui.widgets.sdnote import show_file_in_folder
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdrelease import release_children
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.sdchecklist import CheckList
from pynicotine.gtkgui.widgets.sdclamp import form_field
from pynicotine.gtkgui.widgets.sdclamp import pane_text
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdlinebreaks import add_no_hyphens
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.sdteachingtip import TeachingTip
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled
from pynicotine.sddates import as_line_start
from pynicotine.sddates import format_date_ago
from pynicotine.sddates import format_time_ago
from pynicotine.sddb import Access
from pynicotine.sddb import AccessSnapshot
from pynicotine.sddb import PathMode
from pynicotine.sdfind import strip_accents
from pynicotine.sdfoldersizes import FolderSizes
from pynicotine.sdquality import get_shared_file
from pynicotine.sdcheck import is_flac
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsongs import is_song
from pynicotine.sdtastes import is_compilations_name
from pynicotine.sdtitles import split_disc_folder
from pynicotine.shares import LOCK_LIMIT
from pynicotine.shares import count_personal_documents
from pynicotine.shares import PermissionLevel
from pynicotine.slskmessages import FileAttributes
from pynicotine.utils import encode_path
from pynicotine.utils import human_length
from pynicotine.utils import human_percent
from pynicotine.utils import human_size
from pynicotine.utils import folder_sort_key
from pynicotine.utils import humanize
from pynicotine.utils import natural_sort_key

# The note of a folder or a file isn't sent to anyone until two copies of Digsikah can talk to each other: until then
# it's not offered or shown. What was written stays in the database
PUBLIC_NOTES_SHOWN = False
# The details pane hides by itself when the list beside it would be narrower than this
FILES_MIN_WIDTH = 480
# At most this many results of a search: what's in each row is read from the disk and the database
MAX_SEARCH_RESULTS = 500
DETAILS_PANE_WIDTH = 360  # as the side pane of Social and the people of a room
ACCESS_MAX_ROWS = 5  # of each list of the pane; the rest, with "Show N more"
DETAILS_MAX_LOCKED_ROWS = 50
DETAILS_MAX_DOWNLOADERS = 200  # the latest ones
DETAILS_MAX_DOWNLOADED = 3  # files of each one, until you ask for the rest
DETAILS_MAX_SONGS = 5  # of an album, and the albums of a folder: a taste, what's inside is in the list beside it
DETAILS_MAX_ALBUMS = 4
DETAILS_MORE_INSIDE = 50
MAX_NAMES_IN_NOTICE = 3

DURATION_LABELS = {
    GrantDuration.ONCE: _("Once"),
    GrantDuration.WEEK: _("7 days"),
    GrantDuration.MONTH: _("30 days"),
    GrantDuration.FOREVER: _("Forever")
}

# The main part of the split button says the whole action as one sentence, as Windows does ("Give access forever"); a
# middle dot made it read as two pieces
GIVE_ACCESS_LABELS = {
    GrantDuration.ONCE: _("Give access once"),
    GrantDuration.WEEK: _("Give access for 7 days"),
    GrantDuration.MONTH: _("Give access for 30 days"),
    GrantDuration.FOREVER: _("Give access forever")
}


def _label(text="", css_classes=(), xalign=0, ellipsize=True, wrap=False):

    label = Gtk.Label(label=text, xalign=xalign, wrap=wrap)

    if ellipsize and not wrap:
        label.set_ellipsize(Pango.EllipsizeMode.END)
        sdlayout.full_text_when_cut(label)

    if wrap:
        tie_label_words(label)

    for css_class in css_classes:
        label.add_css_class(css_class)

    return label


def _has_accent(widget):
    """Whether it has an accent button that shows."""

    if not widget.get_visible():
        return False

    if widget.has_css_class("suggested-action"):
        return True

    child = widget.get_first_child()

    while child is not None:
        if _has_accent(child):
            return True

        child = child.get_next_sibling()

    return False


def _fold(text):
    """Without case or accents, to look for it."""
    return strip_accents(text).casefold()


def _clear(box):

    if isinstance(box, Gtk.ListBox):
        # Only the rows: removing every child (or remove_all()) also takes away the placeholder, and empty lists would
        # be blank
        while (row := box.get_row_at_index(0)) is not None:
            box.remove(row)

        return

    child = box.get_first_child()

    while child is not None:
        next_child = child.get_next_sibling()
        box.remove(child)
        child = next_child


def _format_expiry(grant):

    if grant["group_id"] is not None:
        return _("While in the group")

    if grant["single_use"]:
        return _("One download · not used yet")

    if grant["expires_at"] is None:
        return _("Forever")

    # Days of the calendar: access for 7 days says 7 from the start, and the last day says today
    days = max((date.fromtimestamp(grant["expires_at"]) - date.today()).days, 0)

    if days < 1:
        return _("Expires today")

    return ngettext("Expires in %(days)s day", "Expires in %(days)s days", days) % {"days": humanize(days)}


def _get_first_to_end(grants):
    """Of access to several things, the first one that ends, if any does."""
    return min(grants, key=lambda grant: grant["expires_at"] or float("inf"))


def _get_last_to_end(grants):
    """Of access to the same thing in more than one way (the folder and a song in it), what lasts longest."""

    return max(grants, key=lambda grant: (
        not grant["single_use"], grant["expires_at"] or float("inf")))


def get_missing_shares_text():
    """Which shared folder is in a disk that isn't there, or None."""

    unavailable_shares = core.shares.unavailable_shares

    if not unavailable_shares:
        return None

    if len(unavailable_shares) == 1:
        return _("“%s” is missing") % unavailable_shares[0][0]

    return _("%s folders are missing") % len(unavailable_shares)


def _real_name(path):
    """Paths are stored without case on Windows. Show the real name if the file
    or folder is still there."""

    database = get_database()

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
    """At most LOCK_LIMIT of what you share can be locked. True, after saying so, if locking real_paths would go over
    it. Also used when locking from your own folders in Browse."""

    if not core.shares.lock_exceeds_limit(real_paths, permission_level):
        return False

    locked_bytes, total_bytes, _to_lock_bytes = core.shares.get_lock_usage()
    MessageDialog(
        application=application,
        title=_("You can't lock that much"),
        message=(_("At most %(limit)s of what you share can have a lock. Soulseek works because everyone "
                   "shares, so the rest stays open to everyone.")
                 % {"limit": human_percent(round(LOCK_LIMIT * 100))}
                 + "\n\n"
                 + _("Right now, %(percent)s of what you share is locked.")
                 % {"percent": human_percent(round(100 * locked_bytes / total_bytes) if total_bytes else 0)})
    ).present()
    return True


def check_personal_documents(application, folder_paths, callback):
    """Before sharing folders, warn if they hold documents that may be personal (ID scans, bills…), which some users
    look for by browsing everyone's shares. callback() runs once the folders can be added; if you cancel, nothing is
    added."""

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
                          "It has %(num)s documents (PDF, Word, Excel…).", num_documents) % {
                              "num": humanize(num_documents)}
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


def check_inner_shares(application, folder_paths, callback):
    """Before sharing folders that contain others you already share, say that those will be shown inside, and not
    apart. callback() runs once the folders can be added; if you cancel, nothing is added."""

    inner_shares = [(shared_path, folder_path) for folder_path in folder_paths
                    for _virtual_name, shared_path in core.shares.get_inner_shares(folder_path)]

    if not inner_shares:
        callback()
        return

    if len(inner_shares) == 1:
        (shared_path, folder_path), = inner_shares
        title = _("“%s” contains one you already share") % _get_folder_name(folder_path)
        message = _("“%(folder)s” will be shown inside “%(shared_folder)s”, and not apart. Its locks and "
                    "access permissions stay the same.") % {
                        "folder": _get_folder_name(shared_path), "shared_folder": _get_folder_name(folder_path)}
    else:
        title = _("You already share folders inside")
        message = _("These will be shown inside, and not apart: %s. Their locks and access permissions stay the "
                    "same.") % _join_folder_names(shared_path for shared_path, _folder_path in inner_shares)

    OptionDialog(
        application=application,
        title=title,
        message=message,
        buttons=[
            ("cancel", _("_Cancel")),
            ("ok", _("Add it") if len(folder_paths) == 1 else _("Add them"))
        ],
        callback=lambda *_args: callback()
    ).present()


def _get_folder_name(path):
    return os.path.basename(path.rstrip("\\/")) or path


def _join_folder_names(paths):

    names = [_("“%s”") % _get_folder_name(path) for path in paths]
    return ", ".join(names[:MAX_NAMES_IN_NOTICE]) + ("…" if len(names) > MAX_NAMES_IN_NOTICE else "")


def tell_already_shared(application, shared_folders, num_added, show_callback=None):
    """Say which of the chosen folders weren't added, because you share them already: twice in the list, they'd also
    be twice for whoever browses your shares. shared_folders: (folder path, shared folder it's in)."""

    if not shared_folders:
        return

    buttons = [("cancel", _("Close"))]
    folder_path, shared_path = shared_folders[0]

    if len(shared_folders) == 1:
        title = _("You already share it")

        if len(folder_path) == len(shared_path):  # the same one: one inside it has a longer path
            message = _("“%s” is already in your shared folders.") % _get_folder_name(folder_path)
        else:
            message = _("“%(folder)s” is inside “%(shared_folder)s”, which you already share with everything in "
                        "it.") % {
                            "folder": _get_folder_name(folder_path), "shared_folder": _get_folder_name(shared_path)}

        if show_callback is not None:
            buttons.append(("ok", _("Show the folder")))
    else:
        title = _("You already share them")
        message = _("These are already in your shared folders: %s.") % _join_folder_names(
            path for path, _shared_path in shared_folders)

    if num_added:
        message += " " + ngettext(
            "The other folder has been added.", "The other %(num)s folders have been added.", num_added) % {
                "num": humanize(num_added)}

    def on_response(*_args):
        # The same folder with the letters as they're saved, which is how the tree has it
        show_callback(os.path.normpath(shared_path + folder_path[len(shared_path):]))

    OptionDialog(application=application, title=title, message=message, buttons=buttons,
                 callback=on_response).present()


class MyShares:

    def __init__(self, window):

        self.window = window
        self.is_compact = False  # window under 1008 px
        self.num_locked = 0
        self.num_locked_here = 0         # files with a lock in the folder on screen
        self.crumbs = []  # the parts of the path: (folder, separator, button)
        self.compact_labels = []
        self._avatars = WeakSet()  # on screen, for the dot of each one to follow their status
        self.access_people = {}  # username: their grants, through groups too
        self.access_groups = []
        self.page = window.myshares_ui.page
        self.page.id = "myshares"
        self.toolbar = window.myshares_ui.toolbar
        self.toolbar_start_content = window.myshares_ui.title
        self.toolbar_end_content = window.myshares_ui.end
        self.toolbar_default_widget = None

        self.current_folder = None
        self.back_history = []  # folders you came from, for back and Alt+Left
        self.pane_origins = []  # where you clicked something in the pane that opened its folder, for the ← of the pane
        # Selected from somewhere else (an album of Statistics…): back goes there, not to its folder
        self.shown_path = None
        self._going_back = False
        self._is_opening_from_pane = False
        # The tree starts folded, or as you left it (Settings › Shared Folders)
        if config.sections["souldigger"]["myshares_tree"] == "remember":
            self.expanded_paths = set(config.sections["souldigger"]["myshares_expanded"])
        else:
            self.expanded_paths = set()
        self._is_marking_folder = False  # the tree marks the folder on screen: nothing opens
        self._shown_folders = self._shown_files = None  # what the lists were filled with
        self.folder_expanders = {}
        self.search_query = ""  # what you're looking for in your files: its results take the place of the folder
        self.num_search_results = 0
        self._search_index = None  # what's shared, ready to look in: (path, name, folder), without case or accents
        self._num_root_files = None  # {shared folder: how many files it has}, from the last scan
        self.folder_sizes = FolderSizes()
        self.is_search_from_locked = False  # where you were when you started to search
        self.locked_only = False  # the flat list of everything with a lock
        self.is_locked_from_folder = False  # opened with its line of the tree, not from another section
        # What you're writing in the details pane ("access" or "note": the text), and about what. The fields only show
        # once you ask for them, and what's in them stays while the rest refreshes
        self.details_writing = {}
        self.details_entries = {}
        self.details_paths = []
        self.is_showing_downloaders = False  # who downloaded what you selected, in the place of its details
        self.details_downloaders_button = None
        self.open_downloaders = set()  # the users with all their files shown
        self.details_cover = None
        self.details_check_line = None
        self.name_cells = {}  # {box of a name on screen: path}, for the mark of a FLAC with a problem
        self.cover_seed = randrange(1000000)  # which covers a folder with many albums shows
        self.known_files = {}
        self._is_filling_details = False
        self.file_properties = None
        self.health_view = None  # "untagged", "unrecognized" or "confusing": those folders, in one list
        self.health = None
        self.health_buttons = {}
        self.root_paths = []
        self.preview_as = None        # None: your own view; "": anyone; or a username
        self.preview_people = []
        # What the pane on the right shows with nothing selected: None (the folder you're in or, in "With a lock", who
        # asks and who has access), or
        # ("request", id), ("person", username), ("group", id) or ("answers", None)
        self.pane_view = None
        self.is_pane_view_from_pane = False  # chosen in the pane itself: Back goes to the pane's first screen
        self.group_member_entry = None
        self.give_choices = {}  # {(user, group): the locked thing chosen in "Give access to something else"}
        self.is_pane_view_of_locked = False  # opened from "With a lock": closing it goes back there
        self.is_pane_view_kept = False       # you're looking at what a request asks for: it stays beside the folders
        self.is_pane_alone = False           # a window with no room for both: the pane takes the place of the folder
        self.expanded_sections = set()       # the lists of the pane shown whole
        self.shown_request_id = None         # what you're writing in its reply stays while everything refreshes
        self.num_pending_requests = 0
        self.access_people = {}
        self.access_groups = []
        self.pending_requests = []
        self.access_lists = {}  # the lists of the pane, by their section
        self.access_button_column = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self.request_item_switches = {}
        self.requested_items = RequestedItems()
        self.song_titles = BackgroundReader(read_full_title)
        self.song_tags = BackgroundReader(read_song)
        self.shared_songs = SharedSongs()
        self.folder_albums = FolderAlbums()
        self.folder_contents = FolderContents()
        self.num_shown_inside = 0  # how many songs or albums of a folder you asked to see, over the first ones
        self.reply_view = None
        self.give_button = None
        self.duration_button = None
        self.grant_duration = GrantDuration.WEEK

        if GTK_API_VERSION < 4:
            window.myshares_ui.container.add(Gtk.Label(label=_("This page needs GTK 4")))  # pylint: disable=no-member
            return

        self.container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True, vexpand=True,
                                 margin_start=12, margin_end=12, margin_top=0, margin_bottom=12)
        self.container.add_css_class("sd-myshares")  # the first row 12 px under the tabs, as everywhere

        # Drag a folder from File Explorer here to share it
        from pynicotine.gtkgui.sddropzone import FolderDropZone  # pylint: disable=import-outside-toplevel
        self.drop_zone = FolderDropZone(self.container, self._add_shared_folders)
        window.myshares_ui.container.append(self.drop_zone.widget)

        # Views
        self.stack = Gtk.Stack(hexpand=True, vexpand=True,
                               transition_type=Gtk.StackTransitionType.CROSSFADE)

        # No spacing between the strut and the tools: every first row starts on the edge of its box
        self.top_bar = top_bar = Gtk.Box(spacing=0)
        top_bar.add_css_class("sd-compact-bar")  # 26 px buttons

        # What you look at is chosen in the first row, as in every section: here, a search in your files
        # An empty strut with the sizes of a selector (28 px buttons inside 2 px of padding), so this row is as tall as
        # the first row of the other sections, also at 125 % and 175 %
        row_strut = Gtk.Box(can_target=False)
        add_css_class(row_strut, "sd-social-row-strut")
        top_bar.append(row_strut)

        top_bar.append(self._build_file_search())
        self._build_path_title()

        # The shared folder you're in, and "Add Folder"
        actions = Gio.SimpleActionGroup()

        for action_name, callback in (("open-folder", self.on_open_folder_action),
                                      ("show-file", lambda _action, parameter: show_file_in_folder(
                                          parameter.get_string())),
                                      ("stop-sharing", self.on_stop_sharing_action),
                                      ("go-to-folder", lambda _action, parameter: self.open_folder(
                                          parameter.get_string())),
                                      ("go-to-path", lambda _action, parameter: self.go_to_path(
                                          parameter.get_string()))):
            action = Gio.SimpleAction(name=action_name, parameter_type=GLib.VariantType.new("s"))
            action.connect("activate", callback)
            actions.add_action(action)

        # The right-click menu of the list: on the selected rows, as the bar below
        for action_name, callback in (("collapse-all", self.on_collapse_all),
                                      ("open-files", self.on_open_files_action),
                                      ("check-flacs", self.on_check_flacs_action),
                                      ("clean-tags", self.on_clean_tags_action),
                                      ("restore-tags", self.on_restore_tags_action),
                                      ("lock", self.on_lock_with_permission),
                                      ("unlock", self.on_unlock),
                                      ("access-panel", lambda *_args: idle_add(self.show_access_panel)),
                                      ("invisible", self.on_make_invisible_action),
                                      ("visible", self.on_make_visible_action),
                                      ("note", self.on_note_clicked),
                                      ("details-note", lambda *_args: idle_add(
                                          lambda: self._write_in_details("note") and False)),
                                      ("properties", self.on_file_properties)):
            action = Gio.SimpleAction(name=action_name)
            action.connect("activate", callback)
            actions.add_action(action)

        self.container.insert_action_group("myshares", actions)

        root_content = self._icon_and_label("sd-folder-symbolic", "")
        self.root_label = root_content.get_last_child()
        self.root_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.root_label.set_max_width_chars(24)
        self.root_label.set_width_chars(10)
        root_content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic", css_classes=["sd-field-arrow"]))
        # Opening a shared folder in File Explorer and stopping sharing it are on the right click of the tree and of the
        # path
        self.root_button = Gtk.MenuButton(child=root_content, tooltip_text=_("Shared folder"), visible=False)
        self.root_button.set_create_popup_func(self._update_root_menu)

        # "See it as…" is hidden for now; set it visible to bring it back
        preview_button = Gtk.Button(child=self._icon_and_label("sd-eye-symbolic", _("See it as…")), visible=False)
        preview_button.connect("clicked", self.on_preview_clicked)
        self.compact_labels += [(preview_button, preview_button.get_child().get_last_child())]
        top_bar.append(preview_button)
        preview_button.set_valign(Gtk.Align.CENTER)

        # Rescanning is automatic, and the status bar tells it while it goes on. Here it only says so when it failed or
        # when a shared folder is in a disk that isn't there, with the reason in the tooltip, "It's
        # moved…" and "Try again"
        self._has_scan_failed = False
        self.scan_failed_box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER, visible=False)
        self.scan_failed_dot = Gtk.Box(valign=Gtk.Align.CENTER)
        self.scan_failed_dot.add_css_class("sd-status-dot")
        self.scan_failed_box.append(self.scan_failed_dot)
        self.scan_failed_label = _label(_("Rescan failed"), css_classes=("dim-label",))
        self.scan_failed_label.set_hexpand(True)
        self.scan_failed_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.scan_failed_box.append(self.scan_failed_label)
        buttons = Gtk.Box(spacing=4)
        self.locate_share_button = Gtk.Button(
            icon_name="sd-fl-folder-arrow-right-symbolic", tooltip_text=_("It's moved…"))
        self.locate_share_button.connect("clicked", self.on_locate_share)
        retry_button = Gtk.Button(icon_name="sd-retry-symbolic", tooltip_text=_("Try again"))
        retry_button.connect("clicked", self.window.application.on_rescan_shares)

        for button in (self.locate_share_button, retry_button):
            sdkeyboard.set_name(button, button.get_tooltip_text())
            button.set_valign(Gtk.Align.CENTER)
            button.add_css_class("flat")
            button.add_css_class("sd-pane-icon-button")
            buttons.append(button)

        self.scan_failed_box.append(buttons)
        sdlayout.connect_compact(self.on_compact_changed)

        self.container.append(top_bar)
        self.container.append(self.stack)
        self.container.connect("unmap", self.on_section_left)

        # No shared folders yet: one empty page with "Add Folder" instead of two empty cards
        self.files_stack = Gtk.Stack(vexpand=True)
        files_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        # The health of your collection is a strip at the top of the folder's box, under its path, so the boxes start at
        # the same height as in every section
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
            ("start", self.refresh_requests),  # the number of the tab, before you come here
            ("access-request-added", self._requests_changed),
            ("access-request-removed", self._requests_changed),
            ("shares-ready", self._shares_ready),
            ("shares-scanning", self._shares_scanning),
            ("shares-unavailable", self._shares_unavailable),
            ("souldigger-check-changed", self._check_changed),
            ("souldigger-file-checked", self._check_changed),
            ("server-login", self._watch_people),
            ("server-disconnect", self._update_statuses),
            ("user-status", self._on_user_status)
        ):
            events.connect(event_name, callback)

    def destroy(self):
        """The window calls it when the program closes. Without it, closing stopped halfway."""

    def show_files_view(self):
        """Back to the folder you were in: the tree marks it again and the list shows it."""

        self.is_search_from_locked = False
        self.leave_search()
        self.set_locked_only(False)

    def set_locked_only(self, is_locked_only):
        """"With a lock", over the folders: everything with a lock, in one list, in place of the folder."""

        if is_locked_only and not self.root_paths:
            is_locked_only = False  # nothing shared yet: no line to choose it with

        if is_locked_only == self.locked_only:
            self._mark_view()  # a click on the chosen one doesn't turn it off
            return

        self.locked_only = is_locked_only
        self.is_locked_from_folder = False

        if is_locked_only:
            self._leave_preview()
            self.leave_search(refresh=False)

        if is_locked_only and self.health_view is not None:
            self.set_health_view(None, refresh=False)

        self._mark_view()
        self._mark_folder()
        self._update_pane_count()
        self.file_selection.unselect_all()
        self.refresh_files()
        self._update_health_banner()

    def _mark_folder(self):
        """The folder on screen is marked in the tree; with the list of everything with a lock, or the results of a
        search, none is."""

        self._is_marking_folder = True  # marking isn't choosing: nothing opens

        try:
            self._select_folder_row()
        finally:
            self._is_marking_folder = False

    def _select_folder_row(self):

        if self.locked_only or self.search_query:
            self.folder_selection.set_selected(Gtk.INVALID_LIST_POSITION)
            return

        for position, (_depth, folder_path, _is_locked) in enumerate(self.folder_paths):
            if folder_path == self.current_folder:
                self.folder_selection.set_selected(position)
                self.folder_list.scroll_to(position, Gtk.ListScrollFlags.NONE, None)
                break

    def _mark_view(self):
        """"With a lock" is there with nothing locked too, as requests and access are always in it, and looks chosen
        while its list is on screen."""

        self.locked_button.set_visible(bool(self.root_paths))
        self.locked_divider.set_visible(self.locked_button.get_visible())
        self.locked_button.set_active(self.locked_only)

    def show_locked(self, *_args):

        self._set_pane_alone(False)
        is_from_folder = not self.locked_only
        self.set_locked_only(True)

        if is_from_folder:
            self.is_locked_from_folder = True

    def sd_get_place_state(self):
        """Back returns to the same view, with the same request, user or group in the pane."""

        view_id = "locked" if self.locked_only else "files"
        return view_id if self.pane_view is None else (view_id, self.pane_view)

    def sd_show_place_state(self, state):

        view_id, pane_view = (state, None) if isinstance(state, str) else state
        self.set_locked_only(view_id == "locked")

        if pane_view is None:
            self.is_pane_view_of_locked = False
            self.close_pane_view()
        else:
            self._open_pane_view(pane_view)

    def sd_go_to_start(self):
        """The first folder, with nothing else open. Returns what opens again what was on screen, or None if it was
        already there, and its name, for the back button."""

        if not self.folder_paths:
            return None

        folder_path, first_path = self.current_folder, self.folder_paths[0][1]
        is_locked_only, is_locked_from_folder = self.locked_only, self.is_locked_from_folder
        query, health_view, pane_view = self.search_query, self.health_view, self.pane_view
        back_history = self.back_history[:]

        if folder_path == first_path and not (
                is_locked_only or query or health_view or pane_view or self.is_pane_alone or self.is_showing_downloaders
                or self.preview_as is not None):
            self.back_history.clear()
            return None

        self._leave_preview()
        self.is_showing_downloaders = False
        self._leave_pane_view()
        self._open_without_history(first_path)
        self.back_history.clear()
        self.folder_list.scroll_to(0, Gtk.ListScrollFlags.NONE, None)

        def restore():

            if folder_path is not None and os.path.isdir(folder_path):
                self._open_without_history(folder_path)

            if is_locked_only:
                self.set_locked_only(True)
                self.is_locked_from_folder = is_locked_from_folder

            elif health_view is not None:
                self.set_health_view(health_view)

            if query:
                self.search_entry.set_text(query)

            if pane_view is not None:
                self._open_pane_view(pane_view)

            self.back_history[:] = back_history

        if query:
            return restore, f"“{query}”"

        return restore, _("With a lock") if is_locked_only else os.path.basename(folder_path or "")

    def _open_without_history(self, folder_path):

        self._going_back = True

        try:
            self.open_folder(folder_path)
        finally:
            self._going_back = False

    def show_requests(self, request_page=None):
        """From the notifications: the request itself when there's only one."""

        if request_page == "rules":
            # The automatic rules are in Settings › Shared folders
            self.on_show_rules()
            return

        database = get_database()
        pending = database.get_access_requests("pending") if database is not None else []
        self.show_access(("request", pending[0]["id"]) if len(pending) == 1 else None)

    def show_access(self, pane_view=None):
        """Who asks and who has access, in the pane on the right of "With a lock", or one of them."""

        self.set_locked_only(True)
        self._open_pane_view(pane_view)

    def _open_pane_view(self, pane_view):
        """What the pane shows with nothing selected. With no room for it beside the folder it takes the folder's
        place."""

        if pane_view != self.pane_view:
            self.is_pane_view_of_locked = self.locked_only

        self.is_pane_view_from_pane = self.is_pane_view_kept = False
        self.pane_view = pane_view

        if hasattr(self, "file_selection"):
            self.file_selection.unselect_all()  # with something selected the pane is about it

        self._update_action_bar()
        self.container.add_tick_callback(self._make_room_for_pane, {"frames": 0})

    def _make_room_for_pane(self, container, _clock, state):

        # The holder looks at the width in the first frame that has one
        if container.get_width() > 0:
            state["frames"] += 1

        if state["frames"] < 2:
            return True

        if self.details_holder.sd_hidden_by_width:
            self._set_pane_alone(True)

        return False

    def _set_pane_alone(self, is_alone):

        if is_alone == self.is_pane_alone:
            return

        self.is_pane_alone = is_alone
        self.details_holder.sd_is_alone = is_alone
        self.files_card.set_visible(not is_alone)
        self.details_holder.set_hexpand(is_alone)
        self.refresh_details()

    def on_pane_fits_changed(self, is_hidden):

        if not is_hidden:
            self._set_pane_alone(False)

        self._update_pane_count()
        self._update_action_bar()

    def _update_pane_count(self):
        """With no room for the pane, the button that opens it is in the header. The requests that wait are beside "With
        a lock"; while the tree is folded away, on the button that opens it, and in that list on the one of the pane."""

        num_requests = self.num_pending_requests
        self.details_button.set_visible(self.details_holder.sd_hidden_by_width)

        for label, is_shown in ((self.locked_badge, True), (self.tree_count_label, not self.tree_button.get_active()),
                                (self.details_count_label, self.locked_only)):
            label.set_text(humanize(num_requests))
            label.set_visible(bool(num_requests) and is_shown)

        self.locked_badge.set_tooltip_text(ngettext(
            "%(num)s request waiting for an answer", "%(num)s requests waiting for an answer", num_requests)
            % {"num": humanize(num_requests)})

    def _open_in_pane(self, kind, key=None):
        """A click on a row of the pane."""

        self._open_pane_view((kind, key))
        self.is_pane_view_from_pane = True

    def close_pane_view(self, *_args):
        """← in the pane: who asks and who has access, or the folder if you opened it from there."""

        goes_to_locked = self.pane_view is not None and self.is_pane_view_of_locked
        self._leave_pane_view()

        if goes_to_locked:
            self.set_locked_only(True)

        self.refresh_details()

    def _leave_pane_view(self):
        self.pane_view = None
        self.is_pane_view_from_pane = self.is_pane_view_of_locked = self.is_pane_view_kept = False

    def on_focus(self, *_args):

        if self.folder_paths:
            # Back to the section: it shows as you left it, and it's brought up to date right after
            sdlayout.after_first_frame(self.container, self.refresh, key=(self, "refresh"))
        else:
            self.refresh()

        return True

    def refresh(self):

        if GTK_API_VERSION < 4:
            return

        self._is_marking_folder = True

        try:
            self.refresh_folders()
        finally:
            self._is_marking_folder = False

        self.refresh_files()
        self.refresh_access()
        self.refresh_requests()
        self.update_health()

    def _shares_ready(self, successful):

        self._has_scan_failed = not successful
        self._show_scan_failed()
        self.requested_items.forget()
        self.song_titles.forget()
        self.shared_songs.forget()
        self.folder_albums.forget()
        self.folder_contents.forget()
        self.song_tags.forget()
        self.folder_sizes.forget()
        self._search_index = self._num_root_files = None

        if self.window.current_page_id == self.page.id:
            self.refresh()

        from pynicotine.gtkgui.sdprofile import look_for_new_tags  # pylint: disable=import-outside-toplevel
        look_for_new_tags(self.update_health)

    def _shares_scanning(self, *_args):
        self._has_scan_failed = False
        self._show_scan_failed()

    def _shares_unavailable(self, *_args):
        self._show_scan_failed()

    def _show_scan_failed(self):

        unavailable_shares = core.shares.unavailable_shares
        text = tooltip = None

        if self._has_scan_failed:
            text = _("Rescan failed")
            tooltip = core.shares.last_scan_error or _("We couldn't read your shared folders.")

        elif unavailable_shares:
            text = get_missing_shares_text()
            # In a narrow panel the line under the tree is cut
            tooltip = text + "\n\n" + _(
                "Others can't download it until it's back. Its locks and access are the same. If you've moved it, tell "
                "us where it is now and they go with it.")
            tooltip += "\n\n" + "\n".join(folder_path for _virtual_name, folder_path in unavailable_shares)

        for css_class, is_used in (("sd-status-error", self._has_scan_failed),
                                   ("sd-status-caution", not self._has_scan_failed)):
            if is_used:
                self.scan_failed_dot.add_css_class(css_class)
            else:
                self.scan_failed_dot.remove_css_class(css_class)

        self.scan_failed_label.set_label(text or "")
        self.scan_failed_box.set_tooltip_text(tooltip)
        self.scan_failed_box.set_visible(text is not None)
        self.locate_share_button.set_visible(bool(unavailable_shares) and not self._has_scan_failed)
        self._place_scan_failed()

    def _requests_changed(self, *_args):
        self.refresh_requests()
        self.refresh_access()

    # Files and locks #

    def _build_file_search(self):
        """The field that looks in everything you share, as wide as the box of the folders under it."""

        self.search_entry = Gtk.SearchEntry(
            placeholder_text=_("Search your files"), valign=Gtk.Align.CENTER, width_chars=8)
        self.search_entry.add_css_class("sd-panel-search")
        self.search_entry.set_search_delay(250)
        self.search_entry.connect("search-changed", self.on_search_changed)
        self.search_entry.connect("stop-search", lambda *_args: self.leave_search())  # Esc
        self.search_entry.connect("activate", lambda *_args: self.file_view.grab_focus())
        # No tooltip: it would only say the placeholder again. Ctrl+F is in Help
        sdkeyboard.set_name(self.search_entry, _("Search your shared folders"))
        Accelerator("<Primary>f", self.container, self.on_search_accelerator)
        return self.search_entry

    def _fit_search(self, paned, *_args):
        """The field ends where the box of the folders ends, also when you make it wider."""
        set_size_request_unscaled(self.search_entry, paned.get_position(), -1)

    def on_search_accelerator(self, *_args):

        self._set_pane_alone(False)
        self.search_entry.grab_focus()
        return True

    def on_search_changed(self, *_args):

        query = self.search_entry.get_text().strip()

        if query == self.search_query:
            return

        if not query:
            self.leave_search()
            return

        if not self.search_query:
            self.is_search_from_locked = self.locked_only

        self.search_query = query
        self._leave_preview()

        if self.is_pane_view_of_locked:
            self._leave_pane_view()  # it belongs to the list that goes away

        self.locked_only = False

        if self.health_view is not None:
            self.set_health_view(None, refresh=False)

        self._update_health_banner()
        self._set_pane_alone(False)
        self._mark_view()
        self._mark_folder()
        self.refresh_files()

        if self.file_rows:
            # The list stays at the row it had at the top, now further down
            self.file_view.scroll_to(0, None, Gtk.ListScrollFlags.NONE, None)

    def leave_search(self, refresh=True):
        """Back to the folder you were in, or to "With a lock", with the field empty, as in File Explorer."""

        is_searching = bool(self.search_query)
        is_from_locked = self.is_search_from_locked
        self.is_search_from_locked = False
        self.search_query = ""

        if self.search_entry.get_text():
            self.search_entry.set_text("")

        if not is_searching:
            return

        if refresh and is_from_locked and self.root_paths:
            is_locked_from_folder = self.is_locked_from_folder
            self.set_locked_only(True)
            self.is_locked_from_folder = is_locked_from_folder
            return

        self._mark_folder()

        if refresh:
            self.file_selection.unselect_all()
            self.refresh_files()

    def _get_search_index(self):
        """Everything shared, from the last scan, with its folders: [(path, name, where it is, is a folder)], the name
        and the place without case or accents."""

        if self._search_index is not None:
            return self._search_index

        folders = {}  # {folder: its path from the shared folder, folded}
        self._search_index = []

        def add_folder(folder_path):

            if folder_path in folders:
                return folders[folder_path]

            name = _fold(os.path.basename(folder_path.rstrip(os.sep)) or folder_path)
            place = "" if folder_path in self.root_paths else add_folder(os.path.dirname(folder_path))
            folders[folder_path] = f"{place}/{name}"
            self._search_index.append((folder_path, name, place, True))
            return folders[folder_path]

        for destination in ("public_files", "buddy_files", "trusted_files"):
            for path in core.shares.share_dbs.get(destination) or ():
                if self._get_root_path(path) is not None:
                    folder_path, name = os.path.split(path)
                    self._search_index.append((path, _fold(name), add_folder(folder_path), False))

        return self._search_index

    def _get_search_rows(self, database):
        """What has every word you wrote in its name or in the folders above it, and at least one in its name: "pulp
        disco" finds the song inside the folder of Pulp. Folders first."""

        words = _fold(self.search_query).split()
        found = [(path, name, is_folder) for path, name, place, is_folder in self._get_search_index()
                 if any(word in name for word in words) and all(word in name or word in place for word in words)]
        found.sort(key=lambda item: (not item[2], not is_song(item[1]), natural_sort_key(item[1])))
        self.num_search_results = len(found)
        rows = []
        access = AccessSnapshot(database) if database is not None else None

        for path, _name, is_folder in found[:MAX_SEARCH_RESULTS]:
            try:
                size = (self.folder_sizes.get(path) if is_folder
                        else os.path.getsize(encode_path(path, prefix=False)))
            except OSError:
                continue  # gone since the last scan

            mode, who = self._describe_who(path, access)
            rows.append({
                "path": path,
                "name": os.path.basename(path.rstrip(os.sep)) or path,
                "is_folder": is_folder,
                "size": size,
                "mode": mode,
                "who": who,
                "locked_look": mode != PathMode.PUBLIC,
                "origin": "—",
                "note": database.get_public_note(path) if database is not None else None,
                "where": self._where(path)
            })

        return rows

    def _build_tree_header(self, box):
        """The title of the folder tree and "Add", the main button of the page while there's no other."""

        header = Gtk.Box(spacing=8)
        add_css_class(header, "sd-access-list-header")
        add_css_class(header, "sd-tree-header")
        title = _label(_("Folders"), css_classes=("sd-box-title",))
        title.set_valign(Gtk.Align.CENTER)
        title.set_hexpand(True)
        header.append(title)

        # Only while there is something to fold: between the title and "Add", which stay where they are
        self.collapse_button = Gtk.Button(icon_name="sd-collapse-all-symbolic", tooltip_text=_("Collapse all"),
                                          valign=Gtk.Align.CENTER, visible=False)
        add_css_class(self.collapse_button, "sd-icon-button")
        sdkeyboard.set_name(self.collapse_button, _("Collapse all"))
        self.collapse_button.connect("clicked", self.on_collapse_all)
        header.append(self.collapse_button)

        self.add_folder_button = Gtk.Button(child=self._icon_and_label("sd-folder-add-symbolic", _("Add")),
                                            valign=Gtk.Align.CENTER)
        sdkeyboard.set_name(self.add_folder_button, _("Add folder"))
        self.add_folder_button.connect("clicked", self.on_add_folder)
        header.append(self.add_folder_button)
        box.append(header)
        sdlayout.add_header_line(box, header)

    def on_locate_share(self, *_args):

        unavailable_shares = core.shares.unavailable_shares

        if unavailable_shares:
            self.window.application.on_locate_share(*unavailable_shares[0])

    def _place_scan_failed(self):
        """"● Rescan failed" is under the folder tree. With no room for the tree, in the header of the folder's box."""

        parent = self.tree_footer if self.tree_button.get_active() else self.files_header
        old_parent = self.scan_failed_box.get_parent()
        self.tree_footer.set_visible(self.scan_failed_box.get_visible())

        if old_parent is parent:
            return

        if old_parent is not None:
            old_parent.remove(self.scan_failed_box)

        self.scan_failed_box.set_hexpand(parent is self.tree_footer)  # "Try again" at the end of its line

        if parent is self.files_header:
            parent.insert_child_after(self.scan_failed_box, self.path_holder)
        else:
            parent.append(self.scan_failed_box)

    def _get_num_root_files(self):
        """How many files each shared folder has, as the number of the status bar: those of the last scan."""

        if self._num_root_files is None:
            self._num_root_files = dict.fromkeys(self.root_paths, 0)

            for destination in ("public_files", "buddy_files", "trusted_files"):
                for path in core.shares.share_dbs.get(destination) or ():
                    root_path = self._get_root_path(path)

                    if root_path is not None:
                        self._num_root_files[root_path] = self._num_root_files.get(root_path, 0) + 1

        return self._num_root_files

    def _build_files_view(self):

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, position=int(256 * get_ui_scale()),
                          wide_handle=True)
        paned.add_css_class("sd-myshares-paned")

        # Folder tree (shared folders and their subfolders)
        self.folder_store = Gtk.StringList()
        self.folder_selection = Gtk.SingleSelection(model=self.folder_store, autoselect=False,
                                                    can_unselect=True)  # nothing marked while in Access
        self.folder_selection.connect("notify::selected", self.on_folder_selected)

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._setup_folder_row)
        factory.connect("bind", self._bind_folder_row)

        folder_list = self.folder_list = Gtk.ListView(model=self.folder_selection, factory=factory)
        # Type to jump to a folder, as in File Explorer
        sdlayout.add_type_ahead(
            folder_list, lambda: len(self.folder_paths),
            lambda position: os.path.basename(self.folder_paths[position][1].rstrip(os.sep)),
            lambda position: folder_list.scroll_to(
                position, Gtk.ListScrollFlags.FOCUS | Gtk.ListScrollFlags.SELECT, None))
        folder_list.add_css_class("navigation-sidebar")
        folder_list.add_css_class("sd-folder-tree")
        folder_scroll = self.folder_scroll = Gtk.ScrolledWindow(
            child=folder_list, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)

        # No permanent "How do locks work?" line: a teaching tip explains it the first time a lock can be chosen, and
        # the same words stay as the tooltip of the lock
        help_text = _("On request: everyone can see it and ask you for access. Hidden: only people with access "
                      "can see it.")
        self.locks_help_text = help_text

        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(left_box, "sd-card")
        add_css_class(left_box, "sd-side")
        self.tree_card = left_box
        self._build_tree_header(left_box)
        left_box.append(self._build_locked_line())
        # "With a lock" is a list of things from every folder, not one of them: a line apart, as in a NavigationView
        self.locked_divider = Gtk.Box(visible=False)
        self.locked_divider.add_css_class("sd-tree-divider")
        left_box.append(self.locked_divider)
        left_box.append(folder_scroll)

        self.tree_footer = Gtk.Box()
        self.tree_footer.add_css_class("toolbar")
        self.tree_footer.add_css_class("sd-lock-bar")
        self.tree_footer.add_css_class("sd-tree-footer")
        left_box.append(self.tree_footer)
        paned.set_start_child(left_box)
        paned.set_shrink_start_child(False)
        # In a narrower window the files get narrower, not the tree: its title and field were cut
        paned.set_resize_start_child(False)
        paned.connect("notify::position", self._fit_search)
        self._fit_search(paned)

        # Contents of the selected folder
        self.file_store = Gtk.StringList()
        self.file_selection = Gtk.MultiSelection(model=self.file_store)
        self.file_selection.connect("selection-changed", self.on_file_selection_changed)

        self.file_view = Gtk.ColumnView(model=self.file_selection, show_column_separators=False,
                                        show_row_separators=False, reorderable=False,
                                        enable_rubberband=True)
        self.file_view.add_css_class("sd-unsorted")

        # Check boxes: with some ticked, a click on a row adds it
        self.check_column = Gtk.ColumnViewColumn()
        self.file_checks = CheckList(
            self.file_view, self.file_selection, self.check_column, self.on_file_activated)
        self.file_view.append_column(self.check_column)

        self.file_columns = {}

        for title, key, expand in (
            (_("Name"), "name", True),
            (_("Size"), "size", False),
            (_("Folder"), "where", False),
            (_("Origin"), "origin", False),
            (_("Who can download it"), "who", True),
            ("", "chevron", False)
        ):
            column_factory = Gtk.SignalListItemFactory()
            column_factory.connect("setup", self._setup_cell)
            column_factory.connect("bind", self._bind_file_cell, key)
            column_factory.connect("unbind", self._unbind_file_cell)
            column = Gtk.ColumnViewColumn(title=title, factory=column_factory, expand=expand)
            self.file_view.append_column(column)
            self.file_columns[key] = column

        # A discreet "›" at the end of each folder row says you can go into it, as in Windows Settings
        self.file_columns["chevron"].set_fixed_width(36)

        self.file_view.connect("activate", self.on_file_activated)
        Accelerator("<Alt>Left", self.container, self.on_back_accelerator)
        Accelerator("<Alt>Up", self.container, self.on_up)
        Accelerator("BackSpace", self.file_view, self.on_up)
        Accelerator("<Alt>Return", self.file_view, self.on_file_properties)
        sdlayout.add_type_ahead(
            self.file_view, lambda: len(self.file_rows), lambda position: self.file_rows[position]["name"],
            self.file_checks.pick)
        file_scroll = Gtk.ScrolledWindow(child=self.file_view, vexpand=True)
        add_unselect_on_empty_click(file_scroll, self.file_selection, lambda: not self.file_checks.is_marking)
        cell_click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        cell_click.connect("pressed", self.on_file_cell_context_click)
        self.file_view.add_controller(cell_click)

        # Bottom bar: "Posa candau"
        self.selection_label = _label(css_classes=("heading",), ellipsize=False)
        # One drop-down with the three levels of the lock, and the people and groups of what you chose in a panel of its
        # own, as "Manage access" in OneDrive
        lock_content = Gtk.Box(spacing=8)
        self.lock_icon = Gtk.Image(icon_name="sd-lock-symbolic")
        self.lock_state_label = _label(_("Lock"), ellipsize=False)
        lock_content.append(self.lock_icon)
        lock_content.append(self.lock_state_label)
        lock_content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic", css_classes=["sd-field-arrow"]))
        self.lock_button = Gtk.MenuButton(child=lock_content, tooltip_text=help_text, css_classes=["sd-lock-button"])
        self.lock_popover = Gtk.Popover(position=Gtk.PositionType.TOP)
        self.lock_popover.connect("show", self.on_lock_popover_show)
        self.lock_button.set_popover(self.lock_popover)
        self.lock_choices = {}
        self._build_lock_popover()
        TeachingTip("locks", self.lock_button, _("How do locks work?"), help_text).show_when_mapped()

        access_content = Gtk.Box(spacing=6)
        access_content.append(Gtk.Image(icon_name="sd-key-symbolic"))
        access_label = _label(_("Who has access…"), ellipsize=False)
        access_content.append(access_label)
        self.access_count_label = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
        self.access_count_label.add_css_class("sd-subtab-count")
        access_content.append(self.access_count_label)
        self.access_button = Gtk.MenuButton(child=access_content)
        self.access_popover_box = None
        self.access_popover = Gtk.Popover(child=Gtk.Box(), position=Gtk.PositionType.TOP)
        self.access_popover.connect("show", self.on_access_popover_show)
        self.access_button.set_popover(self.access_popover)

        # Narrator reads the names also in a narrow window, where the text is hidden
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

        commands = (self.lock_button, self.access_button) + ((self.note_button,) if PUBLIC_NOTES_SHOWN else ())

        for widget in (self.selection_label, spacer, *commands):
            self.action_bar.append(widget)

        # The commands are greyed out until you select something
        self.contextual_commands = sdlayout.ContextualCommands(commands, self.selection_label)

        # "See it as…": how someone else sees this folder. Only for looking.
        self.preview_bar = Gtk.Box(spacing=12, visible=False)
        self.preview_bar.add_css_class("sd-preview-bar")
        self.preview_bar.append(Gtk.Image(icon_name="sd-eye-symbolic"))
        self.preview_bar.append(_label(_("You're seeing it as"), ellipsize=False))
        self.preview_dropdown = create_dropdown()
        self.preview_dropdown.connect("notify::selected", self.on_preview_person_changed)
        self.preview_bar.append(self.preview_dropdown)
        self.preview_hint = _label(css_classes=("dim-label",))
        self.preview_hint.set_hexpand(True)
        self.preview_bar.append(self.preview_hint)
        back_button = Gtk.Button(label=_("Back to your view"))
        with_icon(back_button, "sd-arrow-left-symbolic")
        add_css_class(back_button, "sd-back-arrow")  # the arrow narrows while pressed
        back_button.connect("clicked", self.on_preview_back)
        self.preview_bar.append(back_button)

        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        add_css_class(right_box, "sd-card")

        # The path of the folder is the title of its box, with what's in it, on the line of the other boxes' headers
        self.files_header = Gtk.Box(spacing=8, margin_start=12, margin_end=16)  # the text of the path, 16 px in
        self.files_header.add_css_class("sd-card-header")
        self.files_header.add_css_class("sd-path-header")
        self.files_header.append(self.tree_button)
        self.files_header.append(self.path_holder)
        self.files_header.append(self.details_button)
        right_box.append(self.files_header)
        sdlayout.add_header_line(right_box, self.files_header)
        sdlayout.add_header_reference(self.files_header)

        right_box.append(self.health_banner)
        right_box.append(self.preview_bar)
        # A folder with nothing inside: a short explanation instead of an empty table
        self.file_list_stack = Gtk.Stack(vexpand=True)
        self.file_list_stack.add_named(file_scroll, "files")
        self.file_list_stack.add_named(self._create_empty_state(
            "sd-folder-symbolic", _("This folder is empty"),
            _("Put music in it and it will be shared on its own: rescanning is automatic.")), "empty")
        add_button = Gtk.Button(child=self._icon_and_label("sd-folder-add-symbolic", _("Add folder")))
        add_button.add_css_class("suggested-action")
        add_button.connect("clicked", self.on_add_folder)
        self.file_list_stack.add_named(self._create_empty_state(
            "sd-shared-folder-symbolic", _("You don't share anything yet"),
            _("Share your music folders. You choose what's open to everyone and what's locked."), button=add_button),
            "nothing-shared")
        self.file_list_stack.add_named(self._create_empty_state(
            "sd-search-symbolic", _("No results"), ""), "not-found")
        self.file_list_stack.add_named(self._create_empty_state(
            "sd-lock-symbolic", _("Nothing is locked"),
            _("Everyone can download everything you share.")), "nothing-locked")
        self.file_list_stack.add_named(self._create_empty_state(
            "sd-folder-symbolic", _("We can't open this folder"),
            _("It may have been moved or deleted, or its drive may not be connected.")), "unreadable")
        self.file_list_stack.add_named(self._create_empty_state(
            "sd-eye-off-symbolic", _("They don't see anything here"),
            _("Everything in this folder is hidden from this person.")), "empty-preview")
        right_box.append(self.file_list_stack)
        self.action_bar_holder = sdlayout.shrinkable(self.action_bar)
        right_box.append(self.action_bar_holder)
        right_box.set_hexpand(True)

        # A details pane on the right, as in File Explorer. With nothing selected it says who asks you for access and
        # who has it; with one thing selected, its details, its lock and who has access to it
        files_area = Gtk.Box(spacing=12, hexpand=True)
        files_area.append(right_box)
        self.files_card = right_box
        self.details_holder = sdlayout.side_column(
            self._build_details_pane(), FILES_MIN_WIDTH, on_change=self.on_pane_fits_changed, fixed_width=True)
        self.details_holder.connect("notify::visible", self._show_action_bar)
        files_area.append(self.details_holder)
        paned.set_end_child(files_area)

        self.folder_paths = []
        self.file_rows = []
        self._update_action_bar()
        self._place_scan_failed()
        return paned

    def _build_locked_line(self):
        """"With a lock · 3" over the folders: another place to look at, not a section of its own."""

        content = Gtk.Box(spacing=6)
        space = Gtk.Image(icon_name="sd-chevron-right-symbolic", opacity=0)  # its icon under the folders' icons
        space.add_css_class("sd-tree-expander")
        content.append(space)
        content.append(Gtk.Image(icon_name="sd-lock-symbolic"))
        content.append(_label(_("With a lock")))
        self.locked_badge = _label(css_classes=("sd-badge",), xalign=0.5, ellipsize=False)
        self.locked_badge.set_valign(Gtk.Align.CENTER)
        self.locked_badge.set_visible(False)
        content.append(self.locked_badge)
        content.append(Gtk.Box(hexpand=True))
        self.locked_count_label = _label(css_classes=("sd-t2",), ellipsize=False)
        content.append(self.locked_count_label)

        self.locked_button = Gtk.ToggleButton(child=content, visible=False)
        self.locked_button.add_css_class("flat")
        self.locked_button.add_css_class("sd-tree-line")
        self.locked_button.connect("clicked", self.show_locked)
        return self.locked_button

    def _build_path_title(self):
        """The path of the folder, as the title of its box: each part opens that folder, and the last one, which is
        where you are, looks as the title of any box. The lists that aren't of one folder have a title in its place.
        With no room for the tree or for the pane, the buttons that open them are at its ends."""

        tree_content = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER)
        tree_content.append(Gtk.Image(icon_name="sd-panel-left-symbolic"))
        self.tree_count_label = Gtk.Label(visible=False)
        tree_content.append(self.tree_count_label)
        self.tree_button = Gtk.ToggleButton(
            child=tree_content, tooltip_text=_("Show the folder tree"), active=True, visible=False)
        sdkeyboard.set_name(self.tree_button, _("Show the folder tree"))
        self.tree_button.connect("toggled", self.on_tree_toggled)

        self.crumb_box = Gtk.Box(spacing=0, valign=Gtk.Align.CENTER)
        add_css_class(self.crumb_box, "sd-path-title")
        self.files_title = _label(css_classes=("sd-box-title",))
        self.files_title.set_margin_start(4)  # where the text of the path starts
        self.files_facts = _label(css_classes=("sd-t2",), ellipsize=False)
        path_row = Gtk.Box(spacing=8, hexpand=True)

        for widget in (self.crumb_box, self.files_title, self.files_facts):
            path_row.append(widget)

        self.path_holder = sdlayout.shrinkable(path_row)
        self.path_holder.get_hadjustment().connect(
            "notify::page-size", lambda *_args: after_layout(self.path_holder, self._fit_crumbs))

        # As the details button of File Explorer; it mirrors the tree's button
        details_content = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER)
        details_content.append(Gtk.Image(icon_name="sd-panel-right-symbolic"))
        self.details_count_label = Gtk.Label(visible=False)
        details_content.append(self.details_count_label)
        self.details_button = Gtk.Button(child=details_content, tooltip_text=_("Show the details pane"), visible=False)
        sdkeyboard.set_name(self.details_button, _("Show the details pane"))
        self.details_button.connect("clicked", lambda *_args: self._open_pane_view(self.pane_view))

        for button in (self.tree_button, self.details_button):
            button.add_css_class("flat")
            button.add_css_class("sd-icon-button")
            button.set_valign(Gtk.Align.CENTER)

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
        label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)  # long paths are cut in the middle
        lock_icon = Gtk.Image(icon_name="sd-lock-symbolic")
        lock_icon.add_css_class("sd-tree-lock")
        box.append(expander)
        box.append(icon)
        box.append(label)
        box.append(lock_icon)
        box.append(_label(css_classes=("sd-t2",), ellipsize=False))  # how many files, in the shared folders

        add_context_click(box, lambda pos_x, pos_y: self._popup_folder_row_menu(box, list_item, pos_x, pos_y))
        list_item.set_child(box)

    @staticmethod
    def _folder_name(folder_path):
        return os.path.basename(folder_path.rstrip(os.sep)) or folder_path

    def _bind_folder_row(self, _factory, list_item):

        depth, folder_path, mode = self.folder_paths[list_item.get_position()]
        box = list_item.get_child()
        expander, _icon, label, lock_icon, count_label = list(box)
        has_children, expanded = self.folder_expanders.get(folder_path, (False, False))
        expander.set_opacity(1 if has_children else 0)
        expander.set_from_icon_name("sd-chevron-down-symbolic" if expanded else "sd-chevron-right-symbolic")
        expander.sd_folder_path = folder_path

        if not getattr(expander, "sd_connected", False):
            expander.sd_gesture.connect("pressed", self.on_expander_clicked)
            expander.sd_connected = True

        box.set_margin_start(depth * 16)

        # The short name ("BASS"). A tooltip would cover the next folder, so the path only shows where the name isn't
        # enough: two shared folders called the same. A name that is cut shows whole on its own
        name = self._folder_name(folder_path)
        is_repeated = depth == 0 and sum(
            other_depth == 0 and self._folder_name(other_path).lower() == name.lower()
            for other_depth, other_path, _other_mode in self.folder_paths) > 1
        box.set_tooltip_text(folder_path if is_repeated else None)

        label.set_text(name)
        (label.add_css_class if depth == 0 else label.remove_css_class)("sd-tree-root")
        num_files = self._get_num_root_files().get(folder_path, 0) if depth == 0 else 0
        count_label.set_text(humanize(num_files))
        count_label.set_visible(num_files > 0)
        lock_icon.set_visible(mode != PathMode.PUBLIC)
        lock_icon.set_from_icon_name(
            "sd-eye-off-symbolic" if mode == PathMode.INVISIBLE else "sd-lock-symbolic")
        lock_icon.set_tooltip_text(_("Hidden") if mode == PathMode.INVISIBLE else _("Locked"))

    def _setup_cell(self, _factory, list_item):

        box = Gtk.Box(spacing=6)

        # Right click: the same commands as the bar below, for that row
        add_context_click(
            box, lambda pos_x, pos_y: self._popup_file_row_menu(box, list_item.get_position(), pos_x, pos_y))
        # A click on the text of "Who can download it" opens "Who has access…" for that row
        who_click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
        who_click.connect("pressed", self.on_who_cell_pressed)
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

        inside = Gtk.Box(spacing=6, visible=False)
        inside.append(Gtk.Image(icon_name="sd-lock-symbolic"))
        inside.append(_label())
        box.append(inside)

        # Last, since the others are taken in order
        box.sd_check_image = Gtk.Image(visible=False)
        box.append(box.sd_check_image)
        list_item.set_child(box)
        self.file_checks.add_cell(list_item)

    def _unbind_file_cell(self, _factory, list_item):
        self.name_cells.pop(list_item.get_child(), None)

    def _bind_file_cell(self, _factory, list_item, key):

        row = self.file_rows[list_item.get_position()]
        box = list_item.get_child()
        icon, label, note_icon, chip, inside, check_image = list(box)
        box.sd_is_who = key == "who" and self.preview_as is None

        if box.sd_is_who:
            box.add_css_class("sd-who")  # it lights up under the pointer: a click opens who has access
        else:
            box.remove_css_class("sd-who")

        # Only its text: the empty part of such a wide column is like the rest of the row
        box.set_halign(Gtk.Align.START if box.sd_is_who else Gtk.Align.FILL)
        box.set_tooltip_text(_("Who has access…") if box.sd_is_who else None)
        icon.set_visible(False)
        chip.set_visible(False)
        note_icon.set_visible(False)
        inside.set_visible(False)
        check_image.set_visible(False)
        label.remove_css_class("sd-t2")

        if key == "name":
            icon.set_from_icon_name(
                "sd-folder-symbolic" if row["is_folder"] else sdlayout.get_file_icon_name(row["name"]))
            icon.set_visible(True)
            label.set_text(row["name"])

            if row["is_folder"]:
                label.add_css_class("sd-folder-name")
            else:
                label.remove_css_class("sd-folder-name")
            note_icon.set_visible(PUBLIC_NOTES_SHOWN and bool(row["note"]))
            note_icon.set_tooltip_text(row["note"])

            if not row["is_folder"]:
                self.name_cells[box] = row["path"]
                self._update_check_mark(box, row["path"])
            else:
                self.name_cells.pop(box, None)

        elif key == "size":
            label.set_text("—" if row["size"] is None else human_size(row["size"]))

        elif key == "where":
            # The folder it's in, with the whole path under the pointer
            label.set_text(self._get_folder_name(row["path"]) if row.get("where") else "")
            label.add_css_class("sd-t2")
            box.set_tooltip_text(row.get("where") or None)

        elif key == "origin":
            label.set_text(row["origin"])

        elif key == "chevron":
            # Folders you can go into
            label.set_text("")
            icon.set_from_icon_name("sd-chevron-right-symbolic")
            icon.set_visible(row["is_folder"])
            icon.add_css_class("sd-row-chevron")

        elif key == "who":
            label.set_text(row["who"])

            if row.get("locked_inside"):
                # The lock goes with the number, as in the status bar: the folder itself is open
                label.set_text(f"{row['who']} ·")
                inside.get_last_child().set_text(self._get_locked_text(row["locked_inside"]))
                inside.set_visible(True)

            if row["locked_look"]:
                icon.set_from_icon_name("sd-lock-symbolic")
                icon.set_visible(True)
                chip.set_visible(row["mode"] == PathMode.INVISIBLE and self.preview_as is None)

            label.add_css_class("sd-t2")

    def refresh_folders(self):

        selected_path = self.current_folder
        database = get_database()
        self.folder_paths = []
        self.root_paths = []
        self.folder_expanders = {}

        for shares in core.shares.get_shared_folders():
            for _virtual_name, root_path, *_unused in shares:
                self.root_paths.append(root_path)

        # In the order you added them they're hard to find; the order they're saved in doesn't change
        for root_path in sorted(self.root_paths, key=folder_sort_key):
            self._add_folder_rows(root_path, 0, database)

        shown_folders = (self.folder_paths, self.folder_expanders, self._get_num_root_files())

        if shown_folders != self._shown_folders:
            self._shown_folders = shown_folders
            self.folder_store.splice(
                0, self.folder_store.get_n_items(), [path for _depth, path, _l in self.folder_paths])

        self.files_stack.set_visible_child_name("files" if self.root_paths else "empty")
        self.search_entry.set_visible(bool(self.root_paths))  # nothing to look in without folders
        self._mark_view()
        self._update_collapse_button()

        if self.locked_only or self.search_query:
            # With everything that has a lock, or the results of a search, nothing in the tree is marked; the folder
            # comes back when you go back
            self.folder_selection.set_selected(Gtk.INVALID_LIST_POSITION)

            if self.current_folder is None and self.folder_paths:
                self.current_folder = self.folder_paths[0][1]
            return

        for position, (_depth, folder_path, _is_locked) in enumerate(self.folder_paths):
            if folder_path == selected_path:
                self.folder_selection.set_selected(position)
                break
        else:
            if selected_path is not None and self._get_root_path(selected_path) is not None:
                # Deeper than what the tree shows, or inside one you closed: it stays open, and nothing in the tree is
                # marked
                self.folder_selection.set_selected(Gtk.INVALID_LIST_POSITION)

            elif self.folder_paths:
                self.folder_selection.set_selected(0)
                self.current_folder = self.folder_paths[0][1]

    def _is_expanded(self, folder_path):
        """Only what you opened yourself. Opening or closing a folder doesn't depend on which one is selected."""
        return folder_path in self.expanded_paths

    @staticmethod
    def _get_subfolders(folder_path, depth):
        """The subfolders of a folder (6 levels at most)."""

        if depth >= 6:
            return []

        try:
            with os.scandir(encode_path(folder_path, prefix=False)) as entries:
                return sorted(
                    (entry.name.decode("utf-8", "replace") for entry in entries
                     if entry.is_dir() and not entry.name.startswith(b".")), key=natural_sort_key
                )

        except OSError:
            return []

    def _add_folder_rows(self, folder_path, depth, database):

        mode = PathMode.PUBLIC

        if database is not None:
            mode = database.get_effective_rule(folder_path)[1]

        subfolders = self._get_subfolders(folder_path, depth)
        expanded = self._is_expanded(folder_path)
        self.folder_paths.append((depth, folder_path, mode))
        self.folder_expanders[folder_path] = (bool(subfolders), expanded)

        if not expanded:
            return

        for name in subfolders:
            self._add_folder_rows(os.path.join(folder_path, name), depth + 1, database)

    def on_expander_clicked(self, gesture, _num_p, _pos_x, _pos_y):

        folder_path = gesture.get_widget().sd_folder_path
        _has_children, expanded = self.folder_expanders.get(folder_path, (False, False))

        # Closing a folder with the one you're in inside goes to it, as in File Explorer
        goes_to_folder = (expanded and not self.locked_only and not self.search_query
                          and (self.current_folder or "").startswith(folder_path.rstrip(os.sep) + os.sep))

        if expanded:
            self.expanded_paths.discard(folder_path)
        else:
            self.expanded_paths.add(folder_path)

        self._save_expanded()
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)

        if goes_to_folder:
            self.open_folder(folder_path)
        else:
            self.refresh_folders()

    def _save_expanded(self):

        if config.sections["souldigger"]["myshares_tree"] == "remember":
            config.sections["souldigger"]["myshares_expanded"] = sorted(self.expanded_paths)
            config.write_configuration()

    def _is_any_folder_expanded(self):
        return any(has_children and is_expanded for has_children, is_expanded in self.folder_expanders.values())

    def _update_collapse_button(self):

        can_collapse = self._is_any_folder_expanded()

        if not can_collapse and self.collapse_button.has_focus():
            # Pressed with the keyboard: it goes away, and the focus stays beside it
            self.folder_list.grab_focus()

        self.collapse_button.set_visible(can_collapse)

    def on_collapse_all(self, *_args):
        """Only the shared folders stay in sight. As when closing one, you go to the one you were inside of."""

        root_path = self._get_root_path(self.current_folder)
        self.expanded_paths.clear()
        self._save_expanded()

        if root_path in (None, self.current_folder) or self.locked_only or self.search_query:
            self.refresh_folders()
        else:
            self.open_folder(root_path)

    @staticmethod
    def _menu_item(label, action_name, path=None):
        """A menu item with its icon, the same as in the other menus."""

        item = Gio.MenuItem.new(label, None)
        item.set_action_and_target_value(action_name, GLib.Variant("s", path) if path is not None else None)
        icon_name = get_menu_icon(label)

        if icon_name is not None:
            item.set_icon(Gio.ThemedIcon.new(icon_name))

        return item

    def _create_folder_menu(self, folder_path):

        menu = Gio.Menu()

        for label, action_name in ((_("Open in File Manager"), "myshares.open-folder"),
                                   (_("Stop sharing this folder…"), "myshares.stop-sharing")):
            menu.append_item(self._menu_item(label, action_name, folder_path))

        return menu

    def _update_root_menu(self, menu_button):

        root_path = self._get_root_path(self.current_folder)
        menu_button.set_menu_model(self._create_folder_menu(root_path) if root_path else None)

    def _popup_folder_row_menu(self, widget, list_item, pos_x, pos_y):
        """Right click on a shared folder of the tree: the same menu as the folder button."""

        position = list_item.get_position()

        if position == Gtk.INVALID_LIST_POSITION or position >= len(self.folder_paths):
            return False

        folder_path = self.folder_paths[position][1]

        if folder_path in self.root_paths:
            menu = self._create_folder_menu(folder_path)
        else:
            # A folder inside: open it; its lock is set in the list, as for files
            menu = Gio.Menu()
            menu.append_item(self._menu_item(_("Open in File Manager"), "myshares.open-folder", folder_path))

        if self._is_any_folder_expanded():
            section = Gio.Menu()
            section.append_item(self._menu_item(_("Collapse All"), "myshares.collapse-all"))
            menu.append_section(None, section)

        popup_menu_at(widget, menu, pos_x, pos_y)
        return True

    def on_who_cell_pressed(self, gesture, num_press, _pos_x, _pos_y):
        """A double click here opens the access too, not the song or the folder."""

        if num_press > 1 and gesture.get_widget().sd_is_who:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def on_who_cell_clicked(self, gesture, _num_press, _pos_x, _pos_y, list_item):

        position = list_item.get_position()

        if (not gesture.get_widget().sd_is_who or position == Gtk.INVALID_LIST_POSITION
                or position >= len(self.file_rows)):
            return

        if gesture.get_current_event_state() & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK):
            # Adding rows to the selection, as in the rest of the row
            return

        if not self.file_selection.is_selected(position):
            self.file_selection.select_item(position, True)

        idle_add(self.show_access_panel)

    def on_file_cell_context_click(self, _gesture, _num_press, pos_x, pos_y):
        """On the check box, and on the empty part of the cells."""

        position, _is_check_cell = self.file_checks.get_position_at(pos_x, pos_y)

        if position is not None:
            self._popup_file_row_menu(self.file_view, position, pos_x, pos_y)

    def _popup_file_row_menu(self, widget, position, pos_x, pos_y):

        if position == Gtk.INVALID_LIST_POSITION or position >= len(self.file_rows):
            return False

        if not self.file_selection.is_selected(position):
            self.file_selection.select_item(position, not self.file_checks.is_marking)

        menu = self._create_file_menu(self.file_rows[position])

        if menu is None:
            return False

        popup_menu_at(widget, menu, pos_x, pos_y)
        return True

    def _update_details_menu(self, menu_button):
        """The ··· of the details pane has the menu of the right click."""

        selected_paths = self._get_selected_paths()
        folder_path = self._get_open_folder()

        if not selected_paths and folder_path:
            menu_button.set_menu_model(self._create_open_folder_menu(folder_path))
            return

        row = next((row for row in self.file_rows if row["path"] in selected_paths), None)
        menu_button.set_menu_model(self._create_file_menu(row, is_of_pane=True) if row is not None else None)

    def _create_open_folder_menu(self, folder_path):
        """The one of the folder you're in, with nothing selected. "Open in File Manager" is a button of the pane."""

        menu = Gio.Menu()
        database = get_database()

        if PUBLIC_NOTES_SHOWN and database is not None:
            section = Gio.Menu()
            section.append_item(self._menu_item(
                _("Edit the public note…") if database.get_public_note(folder_path) else _("Add a public note…"),
                "myshares.details-note"))
            menu.append_section(None, section)

        if folder_path in self.root_paths:
            section = Gio.Menu()
            section.append_item(self._menu_item(
                _("Stop sharing this folder…"), "myshares.stop-sharing", folder_path))
            menu.append_section(None, section)

        return menu

    def _create_file_menu(self, row, is_of_pane=False):
        """The menu of the selected rows. The row: the one under the pointer. is_of_pane: without what the pane has as
        a button."""

        database = get_database()

        if database is None:
            return None

        selected_paths = self._get_selected_paths()
        modes = [database.get_effective_rule(path)[1] for path in selected_paths]

        menu = Gio.Menu()
        section = Gio.Menu()
        file_paths = [selected_row["path"] for selected_row in self.file_rows
                      if not selected_row["is_folder"] and selected_row["path"] in selected_paths]

        # The same order as in Downloads
        if not row["is_folder"]:
            item = self._menu_item(_("_Open File") if len(file_paths) == 1 else _("_Open Files"), "myshares.open-files")
            item.set_attribute_value("accel", GLib.Variant("s", "Return") if len(file_paths) == 1 else None)
            section.append_item(item)

        if self._is_playable(row):
            # The small player, only if it's on in Settings
            item = self._menu_item(_("Play"), "app.sd-play-file", row["path"])
            item.set_attribute_value("accel", GLib.Variant("s", "<Primary>space"))
            section.append_item(item)

        if not row["is_folder"] and sdspectrogram.can_show(row["path"]):
            # With the FLAC Detective add-on
            section.append_item(self._menu_item(_("View spectrogram"), "app.sd-spectrogram", row["path"]))

        flac_paths, results = self._get_selected_flacs()
        label = sdflaccheck.get_menu_label(results, any(core.filechecker.is_waiting(path) for path in flac_paths))

        if label is not None:
            section.append_item(self._menu_item(label, "myshares.check-flacs"))

        song_paths = self._get_selected_songs()

        if sdtagsdialog.can_clean(song_paths):
            section.append_item(self._menu_item(_("Clean the tags…"), "myshares.clean-tags"))

            if core.tags.get_restorable(song_paths):
                section.append_item(self._menu_item(_("Put the tags back"), "myshares.restore-tags"))

        if self._is_in_list() and len(selected_paths) == 1:
            section.append_item(self._menu_item(_("Show it in its folder"), "myshares.go-to-path", row["path"]))

        if not is_of_pane or len(selected_paths) > 1:
            section.append_item(self._menu_item(
                _("Open in File Manager"), "myshares.open-folder" if row["is_folder"] else "myshares.show-file",
                row["path"]))

        menu.append_section(None, section)

        section = Gio.Menu()

        # The three levels of the lock, as in the drop-down of the bar, and the access panel
        uniform_mode = modes[0] if len(set(modes)) == 1 else None

        for mode, title, action_name in ((PathMode.PUBLIC, _("Open to everyone"), "myshares.unlock"),
                                         (PathMode.LOCKED, _("On request"), "myshares.lock"),
                                         (PathMode.INVISIBLE, _("Hidden"), "myshares.invisible")):
            if mode != uniform_mode:
                section.append_item(self._menu_item(title, action_name))

        section.append_item(self._menu_item(_("Who has access…"), "myshares.access-panel"))
        menu.append_section(None, section)

        if PUBLIC_NOTES_SHOWN and len(selected_paths) == 1:
            section = Gio.Menu()
            has_note = database is not None and bool(database.get_public_note(selected_paths[0]))
            section.append_item(self._menu_item(
                _("Edit the public note…") if has_note else _("Add a public note…"), "myshares.note"))
            menu.append_section(None, section)

        if file_paths:
            # The last one, as everywhere
            section = Gio.Menu()
            item = self._menu_item(_("Properties"), "myshares.properties")
            item.set_attribute_value("accel", GLib.Variant("s", "<Alt>Return"))
            section.append_item(item)
            menu.append_section(None, section)

        return menu

    def _get_selected_flacs(self):
        """The FLACs selected or inside the selected folders, and what the check said of each one."""

        if core.filechecker is None:
            return [], []

        paths = [path for path in self._get_selected_songs() if is_flac(path)]
        return paths, [core.filechecker.get_file_result(path) for path in paths]

    def _get_selected_songs(self):
        """The songs selected or inside the selected folders."""

        paths = {}
        selected_paths = set(self._get_selected_paths())

        for row in self.file_rows:
            if row["path"] not in selected_paths:
                continue

            songs = self.shared_songs.get(row["path"]) if row["is_folder"] else (row["path"],)

            paths.update(dict.fromkeys(filter(is_song, songs)))

        return list(paths)

    def on_clean_tags_action(self, *_args):
        sdtagsdialog.clean_tags(self.window.application, self._get_selected_songs())

    def on_restore_tags_action(self, *_args):
        sdtagsdialog.restore_tags(core.tags.get_restorable(self._get_selected_songs()))

    def on_check_flacs_action(self, *_args):

        paths, results = self._get_selected_flacs()
        waiting_paths = {path for path in paths if core.filechecker.is_waiting(path)}

        if waiting_paths:
            core.filechecker.stop_checking(waiting_paths)
            return

        core.filechecker.check_files([(path, None, None) for path in sdflaccheck.choose_files(paths, results)])

    def _check_changed(self, *_args):
        """A FLAC starts to be checked, or there's a result: the mark beside its name and the line of the details."""

        if self.details_check_line is not None:
            self.details_check_line.update()

        for box, path in tuple(self.name_cells.items()):
            self._update_check_mark(box, path)

    @staticmethod
    def _update_check_mark(box, path):

        problem = sdflaccheck.get_problem_icon(path)
        image = box.sd_check_image
        image.set_visible(problem is not None)

        if problem is None:
            return

        icon_name, css_class, text = problem
        image.set_from_icon_name(icon_name)
        image.set_css_classes([css_class])
        image.set_tooltip_text(text)
        sdkeyboard.set_name(image, text)

    def on_open_files_action(self, *_args):

        selected_paths = set(self._get_selected_paths())
        sdopen.open_files(self.window, [row["path"] for row in self.file_rows
                                        if not row["is_folder"] and row["path"] in selected_paths])

    def on_file_properties(self, *_args):
        """The same dialog as in Transfers and Search, of the chosen files. What there is to say of a folder is in the
        details pane."""

        selected_paths = set(self._get_selected_paths())
        data = []

        for row in self.file_rows:
            if row["is_folder"] or row["path"] not in selected_paths:
                continue

            # A picture or a file added a moment ago isn't in the list of the last scan
            virtual_path, attributes = get_shared_file(core.shares.share_dbs, row["path"]) or (
                self._get_virtual_path(row["path"]), FileAttributes())
            folder_path, _separator, basename = virtual_path.rpartition("\\")
            data.append({
                "user": config.sections["server"]["login"],
                "file_path": virtual_path,
                "basename": basename,
                "virtual_folder_path": folder_path,
                "real_folder_path": os.path.dirname(row["path"]),
                "real_path": row["path"],
                "is_missing": not os.path.isfile(encode_path(row["path"])),
                "is_own": True,
                "size": row["size"] or 0,
                "file_attributes": attributes
            })

        if not data:
            return False

        if self.file_properties is None:
            self.file_properties = FileProperties(self.window.application)

        self.file_properties.update_properties(
            data, sum(properties["size"] for properties in data),
            sum(properties["file_attributes"].length or 0 for properties in data))
        self.file_properties.present()
        return True

    def _get_virtual_path(self, path):
        """"Music\\Album\\cover.jpg", from the name of the shared folder."""

        root_path = self._get_root_path(path) or os.path.dirname(path)
        return os.path.relpath(path, os.path.dirname(root_path.rstrip(os.sep))).replace(os.sep, "\\")

    def on_make_invisible_action(self, *_args):
        self._apply_lock(PermissionLevel.TRUSTED, keep_invisible=False)

    def on_make_visible_action(self, *_args):
        self._apply_lock(PermissionLevel.BUDDY, keep_invisible=False)

    @staticmethod
    def on_open_folder_action(_action, parameter):
        open_folder(parameter.get_string())

    def on_stop_sharing_action(self, _action, parameter):
        """Stop sharing a folder. Nothing is deleted from the computer, and its locks and access stay saved: if you
        share the folder again, they are back."""

        folder_path = parameter.get_string()

        def on_response(*_args):
            if core.shares.remove_share(folder_path):
                config.write_configuration()
                self.refresh()  # it goes away now, without waiting for the scan
                core.shares.rescan_shares()

        OptionDialog(
            application=self.window.application,
            title=_("Stop Sharing This Folder?"),
            message=_("People won't see “%s” anymore. Nothing is deleted from your computer, and if you share it "
                      "again, its locks and access permissions will still be there.") % folder_path,
            buttons=[("cancel", _("_Cancel")), ("ok", _("Stop sharing"))],
            callback=on_response
        ).present()

    def _add_shared_folders(self, folder_paths):

        folder_paths, shared_folders = core.shares.split_shared_folders(folder_paths)

        if not folder_paths:
            tell_already_shared(self.window.application, shared_folders, 0, self.open_folder)
            return

        def check_documents():
            check_personal_documents(self.window.application, folder_paths,
                                     lambda: self._add_shared_folders_checked(folder_paths, shared_folders))

        check_inner_shares(self.window.application, folder_paths, check_documents)

    def _add_shared_folders_checked(self, folder_paths, shared_folders=()):

        added_paths = [folder_path for folder_path in folder_paths if core.shares.add_containing_share(folder_path)]
        tell_already_shared(self.window.application, shared_folders, len(added_paths), self.open_folder)

        if not added_paths:
            return

        config.write_configuration()

        # It goes to its place by name, which may be far down: chosen and in sight, without waiting for the scan
        self.refresh_folders()
        self.open_folder(min(added_paths, key=folder_sort_key))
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

        if self._is_marking_folder:
            return

        position = selection.get_selected()

        if position == Gtk.INVALID_LIST_POSITION or position >= len(self.folder_paths):
            return

        folder_path = self.folder_paths[position][1]

        if not self.is_pane_view_kept:
            self._leave_pane_view()  # the pane is about the folder you go to

        if self.current_folder and folder_path != self.current_folder:
            self._set_pane_alone(False)

            if not self._going_back and not self._is_opening_from_pane:
                self.pane_origins.clear()

            if not self._going_back:
                self.back_history.append(self.current_folder)
                del self.back_history[:-50]

        self.current_folder = folder_path

        if self.search_query:
            self.is_search_from_locked = False
            self.leave_search()
            return

        if self.locked_only:
            self.set_locked_only(False)
            return

        if self.health_view is not None:
            self.set_health_view(None)
            return

        self.refresh_files()

    def open_folder(self, folder_path):
        """Opens a folder from the list or the path, and keeps the tree on it."""

        if not self.is_pane_view_kept:
            self._leave_pane_view()

        self.leave_search(refresh=False)

        if self.locked_only:
            self.set_locked_only(False)

        if self.health_view is not None:
            self.set_health_view(None, refresh=False)

        self._set_pane_alone(False)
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
                was_marked = self.folder_selection.get_selected() == index and self.current_folder == path
                self.folder_selection.set_selected(index)
                self.folder_list.scroll_to(index, Gtk.ListScrollFlags.NONE, None)  # it may be further down

                if was_marked:
                    self.refresh_files()  # it was already marked, but a list was on screen in its place

                return

        if self.current_folder and folder_path != self.current_folder and not self._going_back:
            self.back_history.append(self.current_folder)

            if not self._is_opening_from_pane:
                self.pane_origins.clear()

        self.current_folder = folder_path
        self.refresh_files()

    def _leave_list(self):
        """Out of the results of a search, "With a lock" or the folders of the health notice, to the folder that was
        behind."""

        if self.search_query:
            self.leave_search()
        elif self.health_view is not None:
            self.set_health_view(None)
        else:
            self.set_locked_only(False)

    def on_back(self, *_args):

        if self._is_in_list() and self.current_folder:
            chrome = getattr(self.window, "sd_chrome", None)

            if self.locked_only and not self.is_locked_from_folder and chrome is not None and chrome.back_stack:
                return False  # opened from another section: back goes there

            self._leave_list()
            return True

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
            return False  # no folder to go back to: Alt+Left goes on to the program-wide back

        return True

    def on_back_accelerator(self, *_args):
        return self.sd_leave_subview() or self.on_back()

    def sd_leave_subview(self, stay=False):
        """Out of "You're seeing it as", or of the request, user or group in the pane. One opened from somewhere else
        (the bell, a profile) goes back there instead, unless you stay (Esc)."""

        if self.preview_as is not None:
            self.on_preview_back()
            return True

        if self.is_showing_downloaders:
            self._show_downloaders(False)
            return True

        chrome = getattr(self.window, "sd_chrome", None)
        has_place_behind = not stay and chrome is not None and bool(chrome.back_stack)

        if self.pane_view is not None and (self.is_pane_view_from_pane or not has_place_behind):
            self.close_pane_view()
            return True

        if self.is_pane_alone and not (self.pane_view is not None and has_place_behind):
            self._set_pane_alone(False)
            return True

        if self.details_holder.sd_hidden_by_width or (
                has_place_behind and self.shown_path is not None and self._get_selected_paths() == [self.shown_path]):
            return False

        return self._leave_details()

    def _get_way_back(self):
        """Where the ← of the pane goes: "selection" to the folder or the list, when it's about something you selected;
        "origin" to where you clicked an album or a song in the pane, when that opened its folder; or None."""

        if self.preview_as is not None or self.search_query or self.health_view is not None:
            return None  # with nothing selected they have nothing of their own to show

        if self._get_selected_paths():
            return "selection"

        if not self.locked_only and self.pane_origins and self.pane_origins[-1]["opened"] == self.current_folder:
            return "origin"

        return None

    def _leave_details(self):
        """False with nowhere to go."""

        way_back = self._get_way_back()

        if way_back == "selection":
            self.file_view.grab_focus()  # the ← goes away
            self.file_selection.unselect_all()

        elif way_back == "origin":
            self._go_to_pane_origin()

        return way_back is not None

    def _go_to_pane_origin(self):

        origin = self.pane_origins.pop()

        if not os.path.isdir(origin["folder"]):
            self.on_back()
            return

        self._going_back = True

        try:
            self.open_folder(origin["folder"])

            if origin["is_locked_only"]:
                self.set_locked_only(True)
        finally:
            self._going_back = False

        if self.back_history and self.back_history[-1] == origin["folder"]:
            self.back_history.pop()

        self.file_view.grab_focus()

        for index, row in enumerate(self.file_rows):
            if row["path"] in origin["paths"]:
                self.file_selection.select_item(index, False)
                self.file_view.scroll_to(index, None, Gtk.ListScrollFlags.FOCUS, None)

    def _open_from_pane(self, path, is_folder=False):
        """A click on an album or a song of the pane. If that opens another folder, its ← comes back here."""

        origin = None

        if not self.search_query and self.health_view is None:
            origin = {"folder": self.current_folder, "is_locked_only": self.locked_only,
                      "paths": self._get_selected_paths(), "opened": path if is_folder else os.path.dirname(path)}

            if origin["folder"] and (origin["is_locked_only"] or origin["opened"] != origin["folder"]):
                self.pane_origins.append(origin)

        self._is_opening_from_pane = True

        try:
            if is_folder:
                self.open_folder(path)
            else:
                self.go_to_path(path)
        finally:
            self._is_opening_from_pane = False

        if self.pane_origins and self.pane_origins[-1] is origin and self.current_folder != origin["opened"]:
            self.pane_origins.pop()  # it isn't there any more

    def on_details_back(self, *_args):

        if self.is_pane_alone:
            self._set_pane_alone(False)
        else:
            self._leave_details()

    def sd_local_back(self):
        """The folder you came from."""
        return (bool(self.back_history) or self._is_in_list()) and self.on_back()

    def on_up(self, *_args):

        if self._is_in_list():
            # The folder behind isn't on screen: going to the one above it would skip it
            self._leave_list()
            return True

        folder_path = self.current_folder
        root_path = self._get_root_path(folder_path)

        if folder_path and root_path is not None and folder_path != root_path:
            self.open_folder(os.path.dirname(folder_path))

        return True

    def on_tree_toggled(self, button):

        self.tree_card.set_visible(button.get_active())
        self._place_scan_failed()
        self._update_pane_count()

    def _clear_crumbs(self):

        self.crumbs = []
        release_children(self.crumb_box)

    def _fit_crumbs(self):
        """The whole path while it fits. When it doesn't, the first folders go into a "…" with their menu, as in a
        Windows BreadcrumbBar: the end, which is where you are, always shows."""

        # The path has what's left by the facts beside it
        width = self.path_holder.get_width() - self.files_facts.measure(Gtk.Orientation.HORIZONTAL, -1)[1] - 8

        if len(self.crumbs) < 2 or width <= 0:
            return False

        more_button = self.crumb_box.get_first_child()
        widgets = [[widget for widget in (separator, button) if widget is not None]
                   for _path, separator, button in self.crumbs]

        for widget in (more_button, *(widget for crumb in widgets for widget in crumb)):
            widget.set_visible(True)

        more_width = more_button.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        widths = [sum(widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1] for widget in crumb) for crumb in widgets]
        num_hidden = 0

        while num_hidden < len(widths) - 1 and (
                sum(widths[num_hidden:]) + (more_width if num_hidden else 0) > width):
            num_hidden += 1

        more_button.set_visible(num_hidden > 0)
        menu = Gio.Menu()

        for index, crumb in enumerate(widgets):
            for widget in crumb:
                widget.set_visible(index >= num_hidden)

            if index < num_hidden:
                path = self.crumbs[index][0]
                item = Gio.MenuItem.new(os.path.basename(path.rstrip(os.sep)) or path, None)
                item.set_action_and_target_value("myshares.go-to-folder", GLib.Variant("s", path))
                menu.append_item(item)

        more_button.set_menu_model(menu)
        return False

    def _populate_crumbs(self, folder_path):
        """"D:\\Música › Stereolab": the shared folder, then the subfolders; the last one in bold."""

        self._clear_crumbs()

        if not folder_path:
            return

        root_path = self._get_root_path(folder_path) or folder_path
        parts = [part for part in folder_path[len(root_path):].split(os.sep) if part]
        paths = [root_path]

        for part in parts:
            paths.append(os.path.join(paths[-1], part))

        more_button = Gtk.MenuButton(child=Gtk.Label(label="…"), valign=Gtk.Align.CENTER, visible=False,
                                     tooltip_text=_("Folders above"))
        more_button.add_css_class("flat")
        more_button.add_css_class("sd-crumb-more")
        self.crumb_box.append(more_button)

        for index, path in enumerate(paths):
            separator = None

            if index:
                separator = Gtk.Image(icon_name="go-next-symbolic")
                separator.add_css_class("sd-crumb-sep")
                self.crumb_box.append(separator)

            # The short name of the shared folder, the whole path under the pointer
            name = (os.path.basename(root_path.rstrip(os.sep)) or root_path) if index == 0 else parts[index - 1]
            button = Gtk.Button(child=_label(name, ellipsize=index == len(paths) - 1), valign=Gtk.Align.CENTER,
                                tooltip_text=path if index == 0 else None)
            button.add_css_class("flat")
            button.add_css_class("sd-crumb")

            if index == len(paths) - 1:
                button.add_css_class("sd-crumb-current")
                button.get_child().add_css_class("sd-box-title")

            if index == 0:
                # The menu of the shared folder (and the others, to go to them) is on its name, also with the tree
                # hidden; a click on it when you're already there opens the same menu
                add_context_click(button, lambda _pos_x, _pos_y, widget=button: self._show_root_menu(widget))

            button.connect("clicked", self.on_crumb_clicked, path)
            self.crumb_box.append(button)
            self.crumbs.append((path, separator, button))

    def on_crumb_clicked(self, button, path):

        if path == self.current_folder and path in self.root_paths:
            self._show_root_menu(button)
            return

        self.open_folder(path)

    def _show_root_menu(self, widget):

        root_path = self._get_root_path(self.current_folder)

        if root_path is None:
            return False

        menu = self._create_folder_menu(root_path)
        others = [path for path in sorted(self.root_paths, key=folder_sort_key) if path != root_path]

        if others:
            section = Gio.Menu()

            for path in others:
                item = Gio.MenuItem.new(os.path.basename(path.rstrip(os.sep)) or path, None)
                item.set_action_and_target_value("myshares.go-to-folder", GLib.Variant("s", path))
                section.append_item(item)

            menu.prepend_section(_("Shared folders"), section)

        popover = Gtk.PopoverMenu(menu_model=menu, has_arrow=False, halign=Gtk.Align.START)
        popover.set_parent(widget)
        popover.connect("closed", lambda *_args: idle_add(popover.unparent))
        popover.popup()
        return True

    def _describe_who(self, path, database):
        """The "Qui ho pot baixar" column: Tothom, N persones, Grup "x", Ningú encara. database: for many paths, an
        AccessSnapshot of it."""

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
            text = ngettext("%(num)s user", "%(num)s users", len(people)) % {"num": humanize(len(people))}
        elif groups and people:
            text = ngettext("Group “%(group)s” and %(num)s person", "Group “%(group)s” and %(num)s people",
                            len(people)) % {"group": ", ".join(groups), "num": humanize(len(people))}
        else:
            text = _("Nobody yet")

        return mode, text

    def refresh_files(self):

        # The selection stays after a change of lock or access, as in File Explorer, so the bar and "Who has access…"
        # keep working on it
        selected_paths = set(self._get_selected_paths()) if hasattr(self, "file_selection") else set()
        self.file_rows = []
        can_read_folder = True
        database = get_database()
        access = AccessSnapshot(database) if database is not None else None
        locked_rows = self._get_locked_rows(database)
        self._set_num_locked(len(locked_rows))
        origins = self._get_origins(database)

        if self.current_folder:
            self._populate_crumbs(self.current_folder)
            root_path = self._get_root_path(self.current_folder) or self.current_folder
            self.root_label.set_text(root_path)

            try:
                with os.scandir(encode_path(self.current_folder, prefix=False)) as entries:
                    # Folders, songs, and the covers and other files at the end, as in the other lists
                    for entry in sorted(entries, key=lambda e: (
                            not e.is_dir(), not is_song(e.name.decode("utf-8", "replace")),
                            natural_sort_key(e.name.decode("utf-8", "replace")))):
                        if entry.name.startswith(b"."):
                            continue

                        path = os.path.join(self.current_folder, entry.name.decode("utf-8", "replace"))

                        if self.preview_as is None:
                            mode, who = self._describe_who(path, access)
                            locked_look = (mode != PathMode.PUBLIC)
                        else:
                            mode, who, locked_look = self._describe_preview(path, database)

                            if who is None:
                                # Invisible for this person
                                continue

                        try:
                            size = self.folder_sizes.get(path) if entry.is_dir() else entry.stat().st_size
                        except OSError:
                            # A link to something that's gone, or a file deleted just now: the rest still show
                            continue

                        self.file_rows.append({
                            "path": path,
                            "name": os.path.basename(path),
                            "is_folder": entry.is_dir(),
                            "size": size,
                            "mode": mode,
                            "who": who,
                            "locked_look": locked_look,
                            "origin": self._describe_origin(path, entry.is_dir(), origins),
                            "note": database.get_public_note(path) if database is not None else None
                        })

            except OSError:
                can_read_folder = False
        else:
            self._populate_crumbs(None)

        # A folder open to everyone with locked things inside says how many, as the details pane does
        self.num_locked_here = 0

        if database is not None and self.current_folder and self.preview_as is None and not self._is_in_list():
            locked_files = self._get_locked_files(self.current_folder)
            self.num_locked_here = len(locked_files)

            for row in self.file_rows:
                if row["is_folder"] and row["mode"] == PathMode.PUBLIC:
                    prefix = row["path"] + os.sep
                    # In order: the ones of a folder are together, up to the first name that goes after its "/"
                    row["locked_inside"] = (bisect_left(locked_files, row["path"] + chr(ord(os.sep) + 1))
                                            - bisect_left(locked_files, prefix))

        if self.search_query:
            self.file_rows = self._get_search_rows(database)

        elif self.locked_only:
            self.file_rows = locked_rows

        elif self.health_view is not None:
            self.file_rows = self._get_health_rows(database)

        shown_files = (self.file_rows, self.preview_as)

        if shown_files != self._shown_files:
            self._shown_files = shown_files
            self.file_store.splice(0, self.file_store.get_n_items(), [row["path"] for row in self.file_rows])

        # The lists of things from everywhere say in which folder each one is. "Origin" only means something for what
        # you downloaded with Digsikah; when nothing in the folder has one, the column is hidden. After the list has
        # its new rows: showing a column draws the ones it holds at that moment
        self.file_columns["where"].set_visible(any(row.get("where") for row in self.file_rows))
        self.file_columns["origin"].set_visible(any(row["origin"] != "—" for row in self.file_rows))

        for index, row in enumerate(self.file_rows):
            if row["path"] in selected_paths:
                self.file_selection.select_item(index, False)

        self.file_checks.update()

        if self.file_rows or not self.current_folder:
            self.file_list_stack.set_visible_child_name("files")
        elif self.search_query:
            self.file_list_stack.set_visible_child_name("not-found")
        elif self.locked_only:
            self.file_list_stack.set_visible_child_name("nothing-locked")
        elif not self._get_search_index() and can_read_folder and self.current_folder in self.root_paths:
            # Only the folder of the downloads, with nothing in it yet: what's missing is your music
            self.file_list_stack.set_visible_child_name("nothing-shared")
        elif not can_read_folder and self.health_view is None:
            self.file_list_stack.set_visible_child_name("unreadable")
        else:
            self.file_list_stack.set_visible_child_name("empty" if self.preview_as is None else "empty-preview")

        self._update_files_header()
        self._update_action_bar()

    def _is_in_list(self):
        """A list of things from everywhere is on screen, in place of a folder."""
        return bool(self.search_query) or self.locked_only or self.health_view is not None

    def _set_num_locked(self, num_locked):
        """How many things have a lock of their own: the rows of their list. The number beside its name is of files, the
        same as in the status bar."""

        num_files = self._get_num_locked_files()
        self.num_locked = num_locked
        self.locked_count_label.set_text(humanize(num_files) if num_files else "")
        self._mark_view()

    @staticmethod
    def _get_num_locked_files():
        """The files under every lock: the number next to the lock in the status bar."""
        return len(core.shares.share_dbs.get("buddy_files") or {}) if core.shares else 0

    @staticmethod
    def _get_locked_files(folder_path):
        """The files with a lock inside a folder, in order: their own one or the one of a folder they are in."""

        if core.shares is None:
            return []

        prefix = folder_path.rstrip("\\/") + os.sep
        return sorted(path for destination in ("buddy_files", "trusted_files")
                      for path in core.shares.share_dbs.get(destination) or () if path.startswith(prefix))

    @staticmethod
    def _get_locked_text(num_files):
        """"8 locked files": in files everywhere, as in the status bar, so what the rows say adds up."""
        return ngettext("%(num)s locked file", "%(num)s locked files", num_files) % {"num": humanize(num_files)}

    def _update_files_header(self):
        """"Disco 2001   11 files · 27.6 MB": which folder it is, and what's in it."""

        num_folders = sum(1 for row in self.file_rows if row["is_folder"])
        num_files = len(self.file_rows) - num_folders
        facts = []

        if self.search_query:
            title = _("Results for “%s”") % self.search_query

            if self.num_search_results > len(self.file_rows):
                facts.append(_("The first %(num)s of %(total)s") % {
                    "num": humanize(len(self.file_rows)), "total": humanize(self.num_search_results)})
                num_folders = num_files = 0

        elif self.locked_only:
            title = _("With a lock")

            if self.file_rows:
                facts.append(ngettext("%(num)s item", "%(num)s items", len(self.file_rows))
                             % {"num": humanize(len(self.file_rows))})

            num_folders, num_files = 0, self._get_num_locked_files()

        elif self.health_view is not None:
            title = self.HEALTH_TITLES[self.health_view]()

        else:
            folder_path = self.current_folder or ""
            title = os.path.basename(folder_path.rstrip(os.sep)) or folder_path

        if num_folders:
            facts.append(ngettext("%(num)s folder", "%(num)s folders", num_folders) % {"num": humanize(num_folders)})

        if num_files:
            facts.append(ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)})

        size = sum(row["size"] or 0 for row in self.file_rows)

        if size and not self._is_in_list():
            facts.append(human_size(size))

        if self.num_locked_here:
            facts.append(self._get_locked_text(self.num_locked_here))

        self.files_title.set_text(title)
        self.files_title.set_visible(self._is_in_list())
        self.crumb_box.set_visible(not self._is_in_list())
        self.files_facts.set_text(" · ".join(facts))
        self._fit_crumbs()

    @staticmethod
    def _find_in_missing_disk(database, rule_path, root_path):
        """(real path, size, None for a folder) of something with a lock in a disk that isn't there, from the last scan.
        None if it isn't in one."""

        if root_path not in {folder_path for _virtual_name, folder_path in core.shares.unavailable_shares}:
            return None

        num_parts = rule_path.count(os.sep) + 1

        for destination in ("public_files", "buddy_files", "trusted_files"):
            files = core.shares.share_dbs.get(destination, {})

            for file_path in files:
                key = database.normalize_path(file_path)

                if key == rule_path:
                    return file_path, files[file_path][1]

                if database.is_inside(key, rule_path):
                    return os.sep.join(file_path.split(os.sep)[:num_parts]), None

        return None

    def _get_locked_rows(self, database):
        """Everything with its own lock (or hidden) under the folders you share, in one list."""

        rows = []

        if database is None:
            return rows

        root_keys = [(root_path, database.normalize_path(root_path)) for root_path in self.root_paths]
        access = AccessSnapshot(database)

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

            missing_item = self._find_in_missing_disk(database, rule["path"], root_path)

            if missing_item is not None:
                path, size = missing_item
                is_folder = (size is None)

            elif os.path.isdir(encode_path(path, prefix=False)):
                is_folder = True

            elif os.path.exists(encode_path(path, prefix=False)):
                is_folder = False
                size = os.path.getsize(encode_path(path, prefix=False))

            else:
                continue

            mode, who = self._describe_who(path, access)
            parent_name = os.path.relpath(os.path.dirname(path), os.path.dirname(root_path.rstrip(os.sep)))
            rows.append({
                "path": path,
                "name": os.path.basename(path),
                "is_folder": is_folder,
                "size": self.folder_sizes.get(path) if is_folder else size,
                "mode": mode,
                "who": who,
                "locked_look": True,
                "origin": "—",
                "note": database.get_public_note(path),
                "where": parent_name
            })

        rows.sort(key=lambda row: natural_sort_key(row["path"]))
        return rows

    # The health of your collection #

    HEALTH_KINDS = ("unrecognized", "untagged", "confusing")
    HEALTH_TITLES = {
        "unrecognized": lambda: _("Folders we don't recognize"),
        "untagged": lambda: _("Folders without artist tags"),
        "confusing": lambda: _("Folders with a confusing name")
    }

    def _build_health_banner(self):
        """A card that only shows when some music folders can't be recognized, so they don't count for your tastes in
        Discover and in your profile. Each chip opens those folders in one list, as "With a lock" does."""

        self.health_banner = Gtk.Box(spacing=12, visible=False)
        self.health_banner.add_css_class("sd-own-minimum")
        self.health_banner.add_css_class("sd-health")
        self.health_banner.add_css_class("sd-notice-strip")

        icon = sdlayout.first_line_icon("dialog-information-symbolic")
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
        text_box.append(tie_label_words(self.health_text))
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

        health = get_collection_health(on_read=self.update_health)

        if health is None:
            # Still reading the tags, or nothing shared: nothing to say yet. The list on screen keeps what it had
            self.health_banner.set_visible(self.health_view is not None)
            return

        self.health = health
        counts = {kind: len(health[kind]) for kind in self.HEALTH_KINDS}

        if self.health_view is not None:
            if counts[self.health_view]:
                self.refresh_files()
            else:
                self.set_health_view(None)  # the last one is fixed: back to the folder

        for kind, (button, count_label) in self.health_buttons.items():
            count_label.set_text(humanize(counts[kind]))
            # No chip with a 0
            button.set_visible(bool(counts[kind]) or self.health_view == kind)

        if counts["unrecognized"]:
            text = _("%(num)s of your %(total)s music folders don't count for finding users like you or in your "
                     "profile: we can't tell which artist they are. Adding tags, or naming them “Artist - Album”, "
                     "fixes it.") % {"num": humanize(counts["unrecognized"]), "total": humanize(self.health["total"])}
        else:
            text = _("All your music folders are recognized, but some could be clearer for whoever browses them.")

        self.health_text.set_text(text)
        self._update_health_banner()

    def _update_health_banner(self):
        """It's about your folders: not over the list of what has a lock."""

        hidden = config.sections["souldigger"].get("collection_health_hidden", "")
        has_problems = bool(self.health) and any(self.health[kind] for kind in self.HEALTH_KINDS)
        self.health_banner.set_visible(
            self.health_view is not None
            or (has_problems and not self.locked_only and hidden != self._health_signature()))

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
                self._mark_view()
                self._mark_folder()
        finally:
            self._updating_health_buttons = False

        if kind is not None:
            self._leave_preview()
            self.leave_search(refresh=False)

        if refresh:
            self.file_selection.unselect_all()
            self.refresh_files()

    def _get_health_rows(self, database):
        """The folders of one kind, with where they are, in one list."""

        rows = []

        if not self.health:
            return rows

        access = AccessSnapshot(database) if database is not None else None

        for path in self.health.get(self.health_view, []):
            root_path = self._get_root_path(path)

            if root_path is None or not os.path.isdir(encode_path(path, prefix=False)):
                continue

            mode, who = self._describe_who(path, access)
            rows.append({
                "path": path,
                "name": os.path.relpath(path, os.path.dirname(root_path.rstrip(os.sep))),
                "is_folder": True,
                "size": self.folder_sizes.get(path),
                "mode": mode,
                "who": who,
                "locked_look": mode != PathMode.PUBLIC,
                "origin": "—",
                "note": database.get_public_note(path) if database is not None else None
            })

        return rows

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
        """"laia_m · 3 nov."; "—" when we don't know (made by you, or downloaded with another program)."""

        database = get_database()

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
        return f"{username} · {format_date_ago(finished_at)}" if finished_at else username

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

        database = get_database()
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

    def _leave_preview(self):
        """The lists of everything with a lock and of the health of the collection are yours, not what others see."""

        if self.preview_as is not None:
            self.preview_as = None
            self._set_preview_mode(False, refresh=False)

    def _set_preview_mode(self, active, refresh=True):

        self.preview_bar.set_visible(active)
        self.check_column.set_visible(not active)
        self.file_selection.unselect_all()
        database = get_database()
        ban = database.get_ban(self.preview_as) if active and self.preview_as and database is not None else None

        if ban is not None and ban["block_downloads"]:
            self.preview_hint.set_text(_("Banned: they can't see or download anything"))
        elif active and self.preview_as:
            self.preview_hint.set_text(_("With the access you gave them"))
        else:
            self.preview_hint.set_text(_("Locked items can be seen; hidden ones can't"))

        if refresh:
            self.refresh_files()

    def on_note_clicked(self, *_args):

        paths = self._get_selected_paths()

        if len(paths) != 1:
            return

        if self._is_details_shown():
            self._write_in_details("note")
            return

        path = paths[0]
        database = get_database()
        note = database.get_public_note(path) if database is not None else None

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=8, margin_end=8,
                      margin_top=8, margin_bottom=8)
        box.set_size_request(360, -1)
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

        database = get_database()

        self.note_popover.popdown()

        if database is not None and not self._save_public_note(database, path, note):
            show_note(_("Saved"))

        self.refresh_files()

    def _save_public_note(self, database, path, note):
        """With Undo if it takes the place of another one: what it said isn't anywhere else."""

        old_note = database.get_public_note(path)
        note = (note or "").strip() or None

        if note == old_note:
            return False

        database.set_public_note(path, note)

        def undo():
            database.set_public_note(path, old_note)
            self.refresh_files()
            self.refresh_details()

        show_note(_("Saved") if note else _("Note removed"), undo=undo if old_note else None)
        return True

    def on_file_activated(self, _column_view, position):
        """Double click or Enter: goes into a folder, and opens a file, as in Downloads."""

        if position >= len(self.file_rows):
            return

        row = self.file_rows[position]

        if row["is_folder"]:
            self.open_folder(row["path"])
        elif not sdopen.pause_playing(self.window, [row["path"]]):
            sdopen.open_files(self.window, [row["path"]])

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

    def _get_open_folder(self):
        """The folder on screen, which is what the pane is about with nothing selected. None in a list of things from
        everywhere."""
        return self.current_folder if self.preview_as is None and not self._is_in_list() else None

    def _get_details_paths(self):
        """What the pane is about: what you selected or, with nothing, the folder you're in."""

        paths = self._get_selected_paths() if self.preview_as is None else []
        folder_path = self._get_open_folder()
        return paths or ([folder_path] if folder_path else [])

    def _get_selection_text(self, paths):
        """"4 folders selected", or songs, files, or items when there are folders and files."""

        paths = set(paths)
        num_folders = sum(1 for row in self.file_rows if row["path"] in paths and row["is_folder"])

        if num_folders and num_folders == len(paths):
            text = ngettext("%(num)s folder selected", "%(num)s folders selected", len(paths))
        elif num_folders:
            text = ngettext("%(num)s item selected", "%(num)s items selected", len(paths))
        elif all(is_song(path) for path in paths):
            text = ngettext("%(num)s song selected", "%(num)s songs selected", len(paths))
        else:
            text = ngettext("%(num)s file selected", "%(num)s files selected", len(paths))

        return text % {"num": humanize(len(paths))}

    def _get_num_text(self, paths):
        """"4 folders", or songs, files, or items when there are folders and files."""

        paths = set(paths)
        num_folders = sum(1 for row in self.file_rows if row["path"] in paths and row["is_folder"])

        if num_folders and num_folders == len(paths):
            text = ngettext("%(num)s folder", "%(num)s folders", len(paths))
        elif num_folders:
            text = ngettext("%(num)s item", "%(num)s items", len(paths))
        elif all(is_song(path) for path in paths):
            return ngettext("%s song", "%s songs", len(paths)) % humanize(len(paths))
        else:
            text = ngettext("%(num)s file", "%(num)s files", len(paths))

        return text % {"num": humanize(len(paths))}

    def _update_accent(self):
        """One accent button per page: the lock of the bar while something is selected, the one of what's open in the
        pane or of the empty page, and "Add" when none of them is on screen."""

        if not hasattr(self, "details_holder"):
            return  # still being built

        if self._get_selected_paths():
            add_css_class(self.lock_button, "suggested-action")
        else:
            self.lock_button.remove_css_class("suggested-action")

        places = [self.file_list_stack.get_visible_child()]

        if self.action_bar_holder.get_visible():
            places.append(self.action_bar)

        if self._is_details_shown():
            places.append(self.details_pane.get_visible_child())

        if any(_has_accent(place) for place in places):
            self.add_folder_button.remove_css_class("suggested-action")
        else:
            add_css_class(self.add_folder_button, "suggested-action")

    def on_file_selection_changed(self, *_args):
        self.file_checks.update()
        self._update_action_bar()

    def _update_action_bar(self):

        if not hasattr(self, "file_selection"):
            return

        selected_paths = self._get_selected_paths()
        num_selected = len(selected_paths)
        self.action_bar.set_sensitive(get_database() is not None)

        # With nothing selected the commands are greyed out; what's in the folder is in the header of its box
        self.contextual_commands.update(num_selected, "", self._get_selection_text(selected_paths))

        if num_selected:
            self.selection_label.add_css_class("heading")
        else:
            self.selection_label.remove_css_class("heading")

        self.lock_button.set_sensitive(num_selected > 0)
        self.access_button.set_sensitive(num_selected > 0)
        self.note_button.set_sensitive(num_selected == 1)

        # The button shows the lock of what you chose, or "Lock" if they differ
        mode = self._selected_lock_mode(selected_paths)
        icon_name, text = {
            PathMode.PUBLIC: ("sd-lock-open-symbolic", _("Open to everyone")),
            PathMode.LOCKED: ("sd-lock-symbolic", _("On request")),
            PathMode.INVISIBLE: ("sd-eye-off-symbolic", _("Hidden"))
        }.get(mode, ("sd-lock-symbolic", _("Lock")))
        self.lock_icon.set_from_icon_name(icon_name)
        self.lock_state_label.set_text(text)

        num_people = len(self._selected_access(selected_paths))
        self.access_count_label.set_text(humanize(num_people))
        self.access_count_label.set_visible(bool(num_people))

        # What's selected, its lock, who has access and its note are in the details pane while it's on screen
        self._show_action_bar()

        self.refresh_details()

    def _show_action_bar(self, *_args):
        self.action_bar_holder.set_visible(self.preview_as is None and not self._is_details_shown())
        self._update_accent()

    def _selected_lock_mode(self, selected_paths):
        """PathMode of everything selected, or None if they're different (or nothing is selected)."""

        database = get_database()

        if database is None or not selected_paths:
            return None

        modes = {database.get_effective_rule(path)[1] for path in selected_paths}
        return modes.pop() if len(modes) == 1 else None

    @staticmethod
    def _selected_access(selected_paths):
        """Who has access to any of the selected things: (their grants, how many of the things they open), once for each
        user or group."""

        database = get_database()

        if database is None:
            return []

        access = {}

        for path in selected_paths:
            path_grants = {}

            for grant in database.get_grants(path):
                key = (grant["group_id"], None if grant["group_id"] is not None else grant["username"])
                path_grants.setdefault(key, []).append(grant)

            for key, grants in path_grants.items():
                known_grants, num_paths = access.get(key, ({}, 0))
                known_grants.update((grant["id"], grant) for grant in grants)
                access[key] = (known_grants, num_paths + 1)

        return sorted(
            ((list(grants.values()), num_paths) for grants, num_paths in access.values()),
            key=lambda item: (item[0][0]["group_id"] is None,
                              (item[0][0]["group_name"] or item[0][0]["username"] or "").lower()))

    # The lock drop-down #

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

    # "Who has access…": the people and groups of what you chose #

    def on_access_popover_show(self, _popover):
        self._fill_access_popover()

    def show_access_panel(self):
        """From the right-click menu and from the "Who can download it" column."""

        selected_paths = self._get_selected_paths()

        if self._is_details_shown() and selected_paths:
            if self._selected_lock_mode(selected_paths) == PathMode.PUBLIC and self.details_lock is not None:
                # Open to everyone there's nobody to add: first, its lock
                self.details_lock.grab_focus()
                self.details_lock.get_first_child().emit("clicked")
                return

            self._write_in_details("access")
            return

        if self.access_button.get_mapped():
            self.access_button.popup()

    def _fill_access_popover(self):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=12, margin_end=12,
                      margin_top=12, margin_bottom=12, width_request=360)

        # The box around it stays: the note with Undo hangs from it
        holder = self.access_popover.get_child()

        if self.access_popover_box is not None:
            holder.remove(self.access_popover_box)

        self.access_popover_box = box
        holder.append(box)
        self._fill_access_box(box, self._get_selected_paths())

    def _fill_access_box(self, box, selected_paths):
        """The popover of the bar: the people and groups of what you chose, and the field to add someone."""

        database = get_database()

        if database is None or not selected_paths:
            return

        if len(selected_paths) == 1:
            subject = _real_name(selected_paths[0])
        else:
            subject = self._get_selection_text(selected_paths)

        box.append(_label(_("Who has access"), css_classes=("sd-group-title",), ellipsize=False))
        box.append(_label(subject, css_classes=("dim-label",)))
        box.append(self._create_access_people(selected_paths))
        box.append(Gtk.Separator())
        entry = self._add_access_field(box, selected_paths)
        idle_add(entry.grab_focus)

    def _create_access_people(self, selected_paths):
        """Who has access to what you chose, a row for each one, or a line that says nobody has."""

        database = get_database()
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        access = self._selected_access(selected_paths)
        normalized = {database.normalize_path(path) for path in selected_paths}

        if self._selected_lock_mode(selected_paths) == PathMode.PUBLIC:
            rows.append(pane_text(_label(
                _("It's open to everyone. If you add someone, it gets the “On request” lock."),
                css_classes=("sd-t2", "sd-small"), wrap=True)))

        elif not access:
            rows.append(_label(_("Nobody yet"), css_classes=("sd-t2",)))

        for grants, num_paths in access:
            grant = grants[0]
            own_grants = [grant for grant in grants if grant["path"] in normalized]
            row = Gtk.Box(spacing=8)

            if grant["group_id"] is not None:
                members = database.get_group_members(grant["group_id"])
                image = self._round_icon("sd-fl-people-team-symbolic")
                name = grant["group_name"]
                detail = ngettext("Group · %(num)s user", "Group · %(num)s users", len(members)) % {
                    "num": humanize(len(members))}
            else:
                image = self._avatar(grant["username"])
                name = grant["username"]
                detail = _format_expiry(
                    _get_last_to_end(grants) if len(selected_paths) == 1 else _get_first_to_end(grants))

            if num_paths < len(selected_paths):
                detail = _("Access to %(num)s of %(total)s") % {
                    "num": humanize(num_paths), "total": humanize(len(selected_paths))}

            elif not own_grants:
                # Given to a folder above: it's removed there
                detail = _("Through “%(folder)s”") % {"folder": _real_name(grant["path"])}

            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
            text_box.append(_label(name, css_classes=("heading",)))
            text_box.append(_label(detail, css_classes=("dim-label",)))
            row.append(image)
            row.append(text_box)

            if own_grants:
                remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", valign=Gtk.Align.CENTER,
                                           tooltip_text=_("Remove access"), css_classes=["flat"])
                add_css_class(remove_button, "sd-pane-icon-button")
                sdkeyboard.set_name(remove_button, _("Remove access"))
                remove_button.connect("clicked", self.on_access_panel_remove, [grant["id"] for grant in own_grants])
                row.append(remove_button)

            rows.append(row)

        return rows

    def _add_access_field(self, box, selected_paths):
        """The field to give access to a user or a group, and your groups to choose one with a click."""

        database = get_database()
        add_box = Gtk.Box(spacing=8)
        entry = Gtk.Entry(placeholder_text=_("Username or group"), hexpand=True)
        give_button = Gtk.Button(label=_("Give access"), css_classes=["suggested-action"], sensitive=False)
        entry.connect("changed", lambda *_args: give_button.set_sensitive(bool(entry.get_text().strip())))
        entry.connect("activate", self.on_access_panel_add)
        give_button.connect("clicked", lambda *_args: self.on_access_panel_add(entry))
        add_box.append(entry)
        add_box.append(give_button)
        box.append(add_box)

        given_groups = {grants[0]["group_id"] for grants, num_paths in self._selected_access(selected_paths)
                        if num_paths == len(selected_paths)}
        groups = [group for group in database.get_groups() if group["id"] not in given_groups]

        if groups:
            chips = sdkeyboard.FlowRow(max_children_per_line=4,
                                       column_spacing=4, row_spacing=4)

            for group in groups:
                chip = Gtk.Button(child=self._icon_and_label("sd-add-symbolic", group["name"]), halign=Gtk.Align.START)
                chip.add_css_class("sd-chip")
                chip.set_tooltip_text(ngettext("%(num)s user", "%(num)s users", group["num_members"]) % {
                    "num": humanize(group["num_members"])})
                chip.connect("clicked", lambda _button, group_id=group["id"]: self._give_access(group_id=group_id))
                chips.append(chip)

            groups_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            groups_box.append(_label(_("Your groups"), css_classes=("dim-label",)))
            groups_box.append(chips)
            box.append(groups_box)

        return entry

    def on_access_panel_add(self, entry):

        name = entry.get_text().strip()
        database = get_database()

        if not name or database is None:
            return

        group = next((group for group in database.get_groups()
                      if group["name"].casefold() == name.casefold()), None)

        if group is not None:
            self._give_access(group_id=group["id"])
        else:
            self._give_access(username=name)

    def _give_access(self, username=None, group_id=None):
        """Gives access to everything selected. Something open to everyone gets the "On request" lock first:
        giving access to something nobody needs access to would do nothing."""

        database = get_database()
        selected_paths = self._get_details_paths()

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

        self.details_writing.pop("access", None)
        core.shares.rescan_shares()
        self._after_access_changed()

    def on_access_panel_remove(self, _button, grant_ids):
        remove_access(grant_ids, self._after_access_changed, flyout=self.access_popover)

    def _after_access_changed(self):

        self.refresh_files()
        self.refresh_folders()
        self.refresh_access()
        self._update_action_bar()

        if self.access_popover.get_visible():
            self._fill_access_popover()

    def _apply_lock(self, level, group_id=None, keep_invisible=True):

        database = get_database()
        selected_paths = self._get_details_paths()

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

    # The details pane #

    def _build_details_pane(self):
        """As File Explorer's details pane: a card of its own on the right of the folder, with the same 48 px header and
        line as the path bar beside it. A request, a user or a group you open in it takes its place, with ←."""

        from pynicotine.gtkgui.sdgroups import GroupsList  # pylint: disable=import-outside-toplevel

        self.groups_list = GroupsList(self.window, changed_callback=self._groups_changed, real_name_func=_real_name,
                                      created_callback=self.show_groups)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-details-pane")

        header = Gtk.Box(spacing=8, margin_start=16, margin_end=16, margin_top=8, height_request=32)
        self.details_title = _label(css_classes=("sd-box-title",))
        self.details_title.set_valign(Gtk.Align.CENTER)
        self.details_title.set_ellipsize(Pango.EllipsizeMode.MIDDLE)  # cut before the extension: "…" next to its dot
        self.details_count = _label(css_classes=("sd-t2",), ellipsize=False)
        self.details_count.set_valign(Gtk.Align.CENTER)
        self.details_count.set_hexpand(True)
        # Out of what you selected or opened here and, with no room beside the folder, the way back to it
        self.details_back_button = self._back_button(_("Back"), self.on_details_back)
        header.append(self.details_back_button)
        header.append(self.details_title)
        header.append(self.details_count)

        # What isn't about anyone in particular
        self.access_menu = PopupMenu(self.window.application)
        self.access_menu.add_items(
            ("#" + _("New group…"), self.groups_list.on_new_group),
            ("#" + _("Automatic rules"), self.on_show_rules),
            ("#" + _("Answered requests"), lambda *_args: self._open_in_pane("answers"))
        )
        self.access_menu.update_model()
        self.access_menu_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"),
                                                 valign=Gtk.Align.CENTER, has_frame=False)
        add_css_class(self.access_menu_button, "sd-pane-icon-button")
        sdkeyboard.set_name(self.access_menu_button, _("More"))
        self.access_menu.set_menu_button(self.access_menu_button)
        header.append(self.access_menu_button)

        self.details_menu_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"),
                                                  valign=Gtk.Align.CENTER, visible=False, has_frame=False)
        add_css_class(self.details_menu_button, "sd-pane-icon-button")
        sdkeyboard.set_name(self.details_menu_button, _("More"))
        self.details_menu_button.set_create_popup_func(self._update_details_menu)
        header.append(self.details_menu_button)
        card.append(header)
        sdlayout.add_header_line(card, header, min_space=8)

        # Sections 24 px apart, each a title with its content 8 px under it, as the groups of Windows Settings; no
        # separator lines
        self.details_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, margin_start=16,
                                       margin_end=16, margin_top=16, margin_bottom=16)
        scroll = Gtk.ScrolledWindow(child=self.details_content, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    vexpand=True)
        card.append(scroll)

        # It points at the lock from the card, which stays while what's inside is filled again
        self.details_card = card
        self.details_lock = None
        self.locks_tip = TeachingTip("locks", card, _("How do locks work?"), self.locks_help_text,
                                     position=Gtk.PositionType.LEFT, get_area=self._get_details_lock_area)

        self.details_pane = Gtk.Stack(vexpand=True, hhomogeneous=False)
        self.details_pane.set_size_request(DETAILS_PANE_WIDTH, -1)
        self.details_pane.add_named(card, "details")
        self._build_request_card()
        self.details_pane.add_named(self.request_card, "request")
        person_card, self.person_header, self.person_content = self._create_access_card()
        self.details_pane.add_named(person_card, "person")
        group_card, self.group_header, self.group_content = self._create_access_card()
        self.details_pane.add_named(group_card, "group")
        answers_card, self.answers_header, self.answers_content = self._create_access_card()
        self.details_pane.add_named(answers_card, "answers")
        downloaders_card, self.downloaders_header, self.downloaders_content = self._create_access_card()
        self.details_pane.add_named(downloaders_card, "downloaders")
        return self.details_pane

    def _get_details_lock_area(self):

        is_inside, bounds = (self.details_lock.compute_bounds(self.details_card)
                             if self.details_lock is not None and self.details_lock.get_mapped() else (False, None))

        if not is_inside:
            return 0, 0, self.details_card.get_width(), 48

        return bounds.origin.x, bounds.origin.y, bounds.size.width, bounds.size.height

    def _details_section(self, title=None):
        """A group of the pane, with its title if it has one."""

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        if title:
            section.append(_label(title, css_classes=("sd-body-strong",)))

        self.details_content.append(section)
        return section

    def _is_details_shown(self):
        # Its holder hides in a narrow window
        return hasattr(self, "details_holder") and self.details_holder.get_visible()

    def on_section_left(self, *_args):
        """A folder with many albums shows others the next time you come. They're read now, so they're there by then."""

        self.cover_seed += 1

        if self.details_cover is not None and self.details_cover.get_root() is not None:
            self.details_cover.choose(self.cover_seed)

    def refresh_details(self):

        if hasattr(self, "details_content"):
            self._fill_details_pane()
            self._update_accent()

    def _fill_details_pane(self):

        has_selection = self.preview_as is None and bool(self._get_selected_paths())
        paths = self._get_details_paths()

        if paths != self.details_paths:
            self.details_paths = paths
            self.num_shown_inside = 0
            self.details_writing.clear()
            self.is_showing_downloaders = False
            self.open_downloaders.clear()

        focused = next((key for key, entry in self.details_entries.items()
                        if entry.get_state_flags() & Gtk.StateFlags.FOCUS_WITHIN), None)
        self._is_filling_details = True
        _clear(self.details_content)
        self.details_content.set_spacing(24)
        self._is_filling_details = False
        self.details_entries.clear()

        if has_selection:
            self._leave_pane_view()  # what you select in the list goes before what you had open here

        if self.pane_view is not None and not self._show_pane_view(*self.pane_view):
            self._leave_pane_view()  # answered, or nobody any more

        if self.pane_view is not None:
            self.details_pane.set_visible_child_name(self.pane_view[0])
            return

        self.shown_request_id = None

        if self.is_showing_downloaders:
            self._fill_downloaders(paths[0])
            self.details_pane.set_visible_child_name("downloaders")
            return

        self.details_pane.set_visible_child_name("details")
        self.access_menu_button.set_visible(self.locked_only and not has_selection)
        self.details_menu_button.set_visible(bool(paths))
        self.details_back_button.set_visible(self.is_pane_alone or self._get_way_back() is not None)

        if not paths:
            self.details_lock = self.details_cover = self.details_check_line = None
            self.locks_tip.close()

            if self.locked_only or not self.root_paths:
                self._fill_access_summary()
            else:
                # The results of a search, or the folders of a notice: things from everywhere
                self.details_title.set_text(_("Details"))
                self.details_count.set_text("")
                self._details_section().append(pane_text(_label(
                    _("Select something to see what it is and who can download it."), css_classes=("sd-t2",),
                    wrap=True)))

            return

        self._fill_details_items(paths)

        if focused in self.details_entries:
            self._focus_details_entry(focused)

    def _focus_details_entry(self, key):
        self.details_entries[key].grab_focus()
        self.details_entries[key].set_position(-1)

    def _write_in_details(self, key, *_args):
        """Opens a field of the pane: the one to give access, or the one of the note."""

        if key not in self.details_writing:
            database = get_database()

            if database is None or not self.details_paths:
                return

            self.details_writing[key] = (
                (database.get_public_note(self.details_paths[0]) or "") if key == "note" else "")
            self.refresh_details()

        if key in self.details_entries:
            self._focus_details_entry(key)

    def _focus_selected_row(self):
        """When a field of the pane closes with the keyboard: without it, the focus went to the lock."""

        selection = self.file_selection.get_selection()

        if not selection.is_empty():
            self.file_view.grab_focus()
            self.file_view.scroll_to(selection.get_nth(0), None, Gtk.ListScrollFlags.FOCUS, None)

    def _add_details_entry(self, key, entry):
        """What's written in it stays while the pane refreshes; Esc closes it without saving."""

        entry.set_text(self.details_writing[key])
        entry.connect("changed", lambda *_args: self.details_writing.update({key: entry.get_text()}))
        self.details_entries[key] = entry

        def on_key_pressed(_controller, keyval, _keycode, _state):

            if keyval != Gdk.KEY_Escape:
                return False

            self.details_writing.pop(key, None)
            self._focus_selected_row()
            idle_add(lambda: self.refresh_details() and False)
            return True

        controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        controller.connect("key-pressed", on_key_pressed)
        entry.add_controller(controller)

    def _show_pane_view(self, kind, key):
        """The request, user or group open in the pane. False if it's gone."""

        if kind == "request":
            return self._show_request_detail(key)

        if kind == "person":
            self._fill_person_detail(key)
            return True

        if kind == "group":
            return self._fill_group_detail(key)

        self._fill_answers()
        return True

    def _locked_rows_inside(self, database, folder_paths=None):
        """What has a lock of its own inside one or several folders, or in everything you share."""

        rows = self._get_locked_rows(database)

        if folder_paths is None:
            return rows

        folder_keys = [database.normalize_path(path) for path in folder_paths]
        inside = []

        for row in rows:
            row_key = database.normalize_path(row["path"])

            if any(row_key != key and database.is_inside(row_key, key) for key in folder_keys):
                inside.append(row)

        return inside

    @staticmethod
    def _mode_text(mode):
        return _("Hidden") if mode == PathMode.INVISIBLE else _("On request")

    def go_to_path(self, path):
        """Opens the folder where something is and selects it, as "Open file location" in Windows."""

        is_root = path in self.root_paths
        folder_path = path if is_root else os.path.dirname(path)

        self.open_folder(folder_path)

        if is_root:
            return

        for index, row in enumerate(self.file_rows):
            if row["path"] == path:
                self.file_selection.select_item(index, True)
                self.file_view.scroll_to(index, None, Gtk.ListScrollFlags.FOCUS, None)
                break

    def _fill_access_summary(self):
        """Who asks you for access, who has it and your groups: a click on one opens it here."""

        self.details_title.set_text(_("Access"))
        self.details_count.set_text("")

        if self.pending_requests:
            self._add_access_list("requests", _("Requests"), [
                (("request", request["id"]), self._create_request_row(request)) for request in self.pending_requests],
                are_waiting=True)

        elif self.access_people:
            self._details_section().append(_label(_("No pending requests"), css_classes=("sd-t2",)))

        if self.access_people:
            self._add_access_list("people", _("Who has access"), [
                (("person", username), self._create_person_row(username, grants))
                for username, grants in self.access_people.items()])

        if self.access_groups:
            self._add_access_list("groups", _("Groups"), [
                (("group", group["id"]), self._create_group_row(group)) for group in self.access_groups])

        database = get_database()
        num_locked = len(self._locked_rows_inside(database)) if database is not None else 0

        if not num_locked:
            self._add_how_locks_work()
            text = None
        elif not self.pending_requests and not self.access_people:
            text = _("Nobody has asked you for your locked files yet. This is where you decide who can download them.")
        else:
            text = None

        if text is not None:
            self._details_section().append(pane_text(_label(text, css_classes=("sd-t2",), wrap=True)))

    def _add_access_list(self, section_id, title, rows, are_waiting=False):
        """A list of the pane with its title and how many there are. A long one starts with the first five. What's
        waiting for your answer stands out from what's only there to be seen: each row is a card with a hint of the
        accent, and the number is a badge."""

        section = self._details_section()
        heading = Gtk.Box(spacing=8)
        heading.append(_label(title, css_classes=("sd-body-strong",), ellipsize=False))
        number = _label(humanize(len(rows)), css_classes=("sd-badge" if are_waiting else "sd-t2",),
                        xalign=0.5 if are_waiting else 0, ellipsize=False)
        heading.append(number)

        if are_waiting:
            number.set_valign(Gtk.Align.CENTER)
        else:
            sdlayout.stand_on_line(heading)

        section.append(heading)

        list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(list_box, "sd-request-list")
        add_css_class(list_box, "sd-pane-cards" if are_waiting else "sd-pane-list")
        sdkeyboard.set_name(list_box, title)
        list_box.connect("row-activated", lambda _list_box, row: self._open_in_pane(*row.sd_view))
        num_hidden = 0 if section_id in self.expanded_sections else len(rows) - ACCESS_MAX_ROWS

        if num_hidden < 2:
            num_hidden = 0  # the link would take the place of the row

        for pane_view, row in rows[:len(rows) - num_hidden]:
            row.sd_view = pane_view
            list_box.append(row)

        section.append(list_box)
        self.access_lists[section_id] = list_box

        if num_hidden:
            link = Gtk.Button(label=ngettext("Show %(num)s more", "Show %(num)s more", num_hidden)
                              % {"num": humanize(num_hidden)}, halign=Gtk.Align.START)
            add_css_class(link, "sd-link")
            link.connect("clicked", self.on_show_whole_section, section_id)
            section.append(link)

    def on_show_whole_section(self, _button, section_id):
        self.expanded_sections.add(section_id)
        self.refresh_details()

    def _fill_answers(self):
        """The requests you answered, newest first."""

        _clear(self.answers_content)
        self._detail_header(self.answers_header, None, _("Answered requests"), None, ())
        database = get_database()
        requests = database.get_access_requests("answered")[:200] if database is not None else []

        if not requests:
            state = StateView("sd-lock-symbolic")
            state.show_empty(_("You haven't answered any request yet"))
            self.answers_content.append(state.widget)
            return

        list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(list_box, "sd-request-list")
        add_css_class(list_box, "sd-pane-list")
        list_box.connect("row-activated", lambda _list_box, row: self._open_in_pane(*row.sd_view))

        for request in requests:
            for item in database.get_access_request_items(request["id"]):
                result = _("Access given") if item["result"] == "granted" else _("Denied")
                name = item["name"] or _real_name(item["path"])
                row = self._create_access_row(
                    request["username"], _label(f"{result} · {name}", css_classes=("dim-label",)),
                    when=format_time_ago(request["answered_at"]))
                row.sd_view = ("person", request["username"])
                list_box.append(row)

        self.answers_content.append(list_box)

    def _get_item_size(self, path):

        row = next((row for row in self.file_rows if row["path"] == path), None)

        if row is not None and row.get("size") is not None:
            return row["size"]

        if path == self._get_open_folder():
            return sum(row["size"] or 0 for row in self.file_rows)

        return self.folder_sizes.get(path) or 0

    def _get_details_facts(self, folder_paths, file_paths, song_paths):
        """What there is in what you selected: (["5 folders", "52 songs"] or the length of the songs, their quality, the
        size of it all)."""

        contents = []
        quality = ""
        num_folders, num_files = len(folder_paths), len(file_paths)

        if num_folders == 1 and not num_files:
            num_folders = 0

            try:
                with os.scandir(encode_path(folder_paths[0], prefix=False)) as entries:
                    for entry in entries:
                        if entry.name.startswith(b"."):
                            continue  # not in the list either

                        if entry.is_dir():
                            num_folders += 1
                        else:
                            num_files += 1
            except OSError:
                pass

        if folder_paths:
            is_in_title = len(folder_paths) > 1 and not num_files  # "4 folders"

            if num_folders and not is_in_title:
                contents.append(ngettext("%(num)s folder", "%(num)s folders", num_folders) % {
                    "num": humanize(num_folders)})

            if song_paths:
                contents.append(ngettext("%s song", "%s songs", len(song_paths)) % humanize(len(song_paths)))
                quality = self.shared_songs.get_quality(song_paths)

            elif num_files or not (contents or is_in_title):
                contents.append(ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)})

        elif num_files <= MAX_QUALITY_SONGS and core.shares is not None:
            # While your folders are scanned again, as after a change of lock, what was known of them
            files = [get_shared_file(core.shares.share_dbs, path) or self.known_files.get(path) for path in file_paths]
            self.known_files = dict(zip(file_paths, files))

            if all(files):
                song_lengths = [attributes.length for path, (_name, attributes) in zip(file_paths, files)
                                if is_song(path)]

                if song_lengths and all(song_lengths):  # part of them would say less than there is
                    seconds = sum(song_lengths)
                    contents.append(human_length(seconds) if num_files == 1 or seconds < 60
                                    else _("%s min") % humanize(round(seconds / 60)))

                quality = format_album_quality(get_album_quality(files))

        size = sum(self._get_item_size(path) for path in (*folder_paths, *file_paths))
        return contents, quality, human_size(size) if size else ""

    def _fill_details_items(self, paths):
        """What the pane is about: the same for the folder you're in, for one thing you select and for several. What it
        is, a taste of what's inside, who can download it, and its note."""

        database = get_database()
        # A shared folder in a disk that isn't there is still a folder
        folder_paths = [path for path in paths
                        if path in self.root_paths or os.path.isdir(encode_path(path, prefix=False))]
        file_paths = [path for path in paths if path not in folder_paths]

        album = self._get_details_album(paths, folder_paths)

        if len(paths) > 1:
            title = _("Selection")
        elif album is not None:
            title = _("Album")
        elif folder_paths or paths[0] == self._get_open_folder():
            title = _("Folder")
        else:
            title = _("Song") if is_song(paths[0]) else _("File")

        song_paths = [path for path in file_paths if is_song(path)]

        for folder_path in folder_paths:
            song_paths += self.shared_songs.get(folder_path)

        inside = self._get_details_inside(paths, folder_paths, album, song_paths)
        self.details_title.set_text(title)
        self.details_count.set_text("")
        self.details_content.set_spacing(8)
        facts = self._get_details_facts(folder_paths, file_paths, song_paths)
        self._fill_details_identity(paths, folder_paths, file_paths, song_paths, album, inside, facts)

        if inside is not None:
            self._fill_details_inside(paths[0], album, *inside, facts[2])

        if database is None:
            return

        cards = self._details_section()
        cards.set_spacing(0)
        cards.set_margin_top(4 if inside is not None else 8)
        self._fill_details_who(database, paths, folder_paths, cards)

        if len(paths) == 1:
            self._fill_details_downloaders(database, paths[0], bool(folder_paths), cards)

            if PUBLIC_NOTES_SHOWN:
                self._fill_details_note(paths[0], cards)

    def _get_details_inside(self, paths, folder_paths, album, song_paths):
        """What to list of a folder: (its albums, ()) or ((), its songs), or None. The albums take a moment the first
        time."""

        if len(paths) != 1 or not folder_paths or not song_paths:
            return None

        if album is not None:
            return (), album.file_paths

        def on_change():
            if self.details_paths == paths and self.pane_view is None:
                self.refresh_details()

        albums = self.folder_contents.get_albums(paths[0], song_paths, on_change)

        if albums:
            return albums, ()

        if albums is not None and all(os.path.dirname(path) == paths[0] for path in song_paths):
            return (), song_paths

        return None

    def _fill_details_inside(self, folder_path, album, albums, song_paths, size):
        """The first songs of an album, or the first albums of a folder, and a link for the rest. A click goes there."""

        section = self._details_section()
        section.set_margin_top(16)
        section.set_spacing(4)
        heading = Gtk.Box(spacing=8)
        section.append(heading)

        if albums:
            heading.append(_label(_("Albums inside"), css_classes=("sd-body-strong",), ellipsize=False))
            fact = humanize(len(albums))

            if len({item.artist for item in albums}) > 1:
                fact += " · " + _("by artist and year")
        else:
            heading.append(_label(
                ngettext("%s song", "%s songs", len(song_paths)) % humanize(len(song_paths)),
                css_classes=("sd-body-strong",), ellipsize=False))
            duration = self.shared_songs.get_duration(song_paths)
            fact = " · ".join(text for text in (
                format_duration(duration) if duration else "", size if album is not None else "") if text)

        heading.append(_label(fact, css_classes=("sd-t2", "sd-small")))
        sdlayout.stand_on_line(heading)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        section.append(rows)
        items = albums or song_paths
        num_first = DETAILS_MAX_ALBUMS if albums else DETAILS_MAX_SONGS

        if len(items) <= num_first + 1:
            num_first = len(items)  # a link for only one more would take its place

        artists = {item.artist for item in albums}
        link = Gtk.Button(halign=Gtk.Align.START, css_classes=["sd-link", "sd-details-more"])

        def show_until(num_shown):

            for number in range(len(list(rows)), min(num_shown, len(items))):
                if albums:
                    rows.append(self._create_inside_album(items[number], len(artists) == 1))
                else:
                    rows.append(self._create_inside_song(items[number], number + 1))

            num_left = len(items) - num_shown
            link.set_visible(num_left > 0)

            if num_left <= 0:
                return

            text = (ngettext("And %s more album", "And %s more albums", num_left) if albums
                    else ngettext("And %s more song", "And %s more songs", num_left))
            link.set_label(text % humanize(num_left))

        def on_more(_button):
            first_new = len(list(rows))
            self.num_shown_inside = max(self.num_shown_inside, num_first) + DETAILS_MORE_INSIDE
            show_until(self.num_shown_inside)
            list(rows)[first_new].grab_focus()

        link.connect("clicked", on_more)
        show_until(max(num_first, self.num_shown_inside))
        section.append(link)

    def _create_inside_album(self, item, is_same_artist):

        # Of the albums of only one artist, whose they are says nothing new
        num_songs = ngettext("%s song", "%s songs", len(item.file_paths)) % humanize(len(item.file_paths))
        facts = ((str(item.year or ""), num_songs) if is_same_artist
                 else (get_artist_text(item) if item.is_compilation else item.artist, str(item.year or "")))
        row = create_album_row(item, " · ".join(filter(None, facts)) or num_songs, self.requested_items.covers)

        if item.is_compilation and not is_same_artist:
            row.set_tooltip_text(_("Various artists"))

        row.connect("clicked", lambda *_args: self._open_from_pane(item.folder_path, is_folder=True))
        return row

    def _create_inside_song(self, path, number):

        file = get_shared_file(core.shares.share_dbs, path) if core.shares is not None else None
        length = file[1].length if file else None
        row = create_song_row(path, number, human_length(length) if length else "", self.song_tags)
        row.connect("clicked", lambda *_args: self._open_from_pane(path))
        return row

    def _get_details_album(self, paths, folder_paths):
        """The album you selected, or None if the folder is something else."""

        if len(paths) != 1 or not folder_paths:
            return None

        def on_change():
            if self.details_paths == paths and self.pane_view is None:
                self.refresh_details()

        return self.folder_albums.get_album(paths[0], self.shared_songs.get(paths[0]), on_change)

    def _fill_details_identity(self, paths, folder_paths, file_paths, song_paths, album, inside, facts):
        """The cover with what it's called and what there is beside it, and under them what you can do with it."""

        if file_paths and song_paths:
            # As in "Your collection": an album, or songs on their own
            icon_name = "sd-fl-album-symbolic" if folder_paths else "sd-music-note-symbolic"
        else:
            icon_name = "sd-document-symbolic" if file_paths else "sd-folder-symbolic"

        section = self._details_section()
        section.set_spacing(16)
        top = Gtk.Box(spacing=16)
        section.append(top)
        is_folder_of_albums = album is None and len(paths) == 1 and bool(folder_paths)
        is_of_compilations = is_folder_of_albums and is_compilations_name(_real_name(paths[0]))

        if is_of_compilations:
            icon_name = COMPILATIONS_ICON

        # Its albums are listed below, with their covers
        artist = (get_pictured_artist(paths[0], song_paths)
                  if is_folder_of_albums and not is_of_compilations else None)

        self.details_cover = DetailsCover(
            () if is_of_compilations else song_paths, icon_name, self.requested_items.covers,
            is_of_songs=not folder_paths, seed=self.cover_seed, artist=artist, is_own_icon=is_of_compilations)
        top.append(self.details_cover)
        lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        top.append(lines)

        def add_line(text, *css_classes, max_lines=2):
            line = Gtk.Label(label=text, wrap=max_lines > 1, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=max_lines,
                             ellipsize=Pango.EllipsizeMode.END, xalign=0, css_classes=css_classes)
            lines.append(sdlayout.full_text_when_cut(add_no_hyphens(line)))
            return line

        contents, quality, size = facts

        if len(paths) > 1:
            add_line(self._get_num_text(paths), "sd-subtitle")
            facts = [contents, [quality, size]]

        elif album is not None:
            add_line(album.title, "sd-subtitle")
            line = add_line(get_artist_text(album) if album.is_compilation else album.artist, max_lines=1)

            if album.is_compilation:
                line.set_tooltip_text(_("Various artists"))

            facts = [[str(album.year or ""), album.genre], [quality]]  # the rest is over its songs

        elif folder_paths or not song_paths:
            add_line(_real_name(paths[0]), "sd-subtitle")
            # The number of its songs is over them
            # The size apart: with two formats it was left alone under a dot at the end of the line
            facts = [contents if inside is None or inside[0] else [], [quality], [size]]

        else:
            title, artist, album_title, year = read_song(paths[0])
            add_line(title, "sd-subtitle")

            if artist:
                add_line(artist, max_lines=1)

            facts = [[album_title, year], [quality], [*contents, size]]

        is_first = True

        for line in facts:
            line = [fact for fact in line if fact]

            if not line:
                continue

            # A line that doesn't fit is cut after the dot between two facts, never inside one
            label = add_line("\u00a0· ".join(fact.replace(" ", "\u00a0") for fact in line), "sd-t2", "sd-small")
            label.set_margin_top(4 if is_first else 2)  # what it is, a bit apart from its name
            is_first = False

        self.details_check_line = sdflaccheck.CheckLine(song_paths)
        lines.append(self.details_check_line)

        if len(paths) > 1:
            return

        if self._is_in_list():
            # The lists of things from everywhere don't say where each one is; a folder has it in the path above
            where = self._where(paths[0])

            if where:
                add_line(where, "sd-t2", "sd-small")

        section.append(self._create_details_buttons(paths[0], bool(folder_paths), album))

    def _create_details_buttons(self, path, is_folder, album=None):

        row = next((row for row in self.file_rows if row["path"] == path), None)
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.START)
        open_button = None

        if is_folder:
            if album is not None and self._is_playable({"is_folder": False, "path": album.file_paths[0]}):
                # As its page in "Your collection". Its row opens the folder, with a double click or its arrow
                open_button = Gtk.Button(child=self._icon_and_label("sd-play-filled-symbolic", _("Play")))
                open_button.connect("clicked", lambda *_args: self.window.sd_player.play_file(
                    album.file_paths[0], queue=album.file_paths))
            elif path != self._get_open_folder():
                open_button = Gtk.Button(child=self._icon_and_label("sd-folder-open-symbolic", _("Open")))
                open_button.connect("clicked", lambda *_args: self._open_from_pane(path, is_folder=True))

            show_button = (
                Gtk.Button(label=_("Open in File Manager")) if open_button is not None
                else Gtk.Button(child=self._icon_and_label("sd-folder-open-symbolic", _("Open in File Manager"))))
            show_button.connect("clicked", lambda *_args: open_folder(path))
        else:
            if row is not None and self._is_playable(row):
                open_button = Gtk.Button(child=self._icon_and_label("sd-play-filled-symbolic", _("Play")),
                                         action_name="app.sd-play-file", action_target=GLib.Variant("s", path))
            else:
                # Without the small player, in the program you use for it, as a double click
                open_button = Gtk.Button(child=self._icon_and_label("sd-open-external-symbolic", _("Open")))
                open_button.connect("clicked", lambda *_args: sdopen.open_files(self.window, [path]))

            show_button = Gtk.Button(label=_("Open in File Manager"))
            show_button.connect("clicked", lambda *_args: show_file_in_folder(path))

        if open_button is not None:
            buttons.append(open_button)

        buttons.append(show_button)
        return buttons

    def _fill_details_downloaders(self, database, path, is_folder, cards):
        """How many users downloaded it. A click says who and when."""

        num_people = database.count_people_who_downloaded(path)
        self.details_downloaders_button = None

        if not num_people:
            return

        # Of a folder it's enough with one file, and "downloaded it" sounded like all of it
        text = ngettext("%(num)s user downloaded something from it",
                        "%(num)s users downloaded something from it", num_people) if is_folder else ngettext(
                            "%(num)s user downloaded it", "%(num)s users downloaded it", num_people)
        button = self._details_card_row("sd-fl-people-team-symbolic", text % {"num": humanize(num_people)}, opens=True)
        add_css_class(button, "sd-details-alone")
        button.connect("clicked", lambda *_args: self._show_downloaders(True))
        self.details_downloaders_button = button
        card = self._details_card()
        card.append(button)
        cards.append(card)

    def _show_downloaders(self, is_shown):

        self.is_showing_downloaders = is_shown
        self.refresh_details()
        button = self.downloaders_header.get_first_child() if is_shown else self.details_downloaders_button

        if button is not None:
            button.grab_focus()

    def _fill_downloaders(self, path):
        """Who downloaded what you selected and when, the latest first. Of a folder, which files too."""

        is_folder = os.path.isdir(encode_path(path, prefix=False))
        _clear(self.downloaders_header)
        self.downloaders_header.append(self._back_button(_("Back"), lambda *_args: self._show_downloaders(False)))
        self.downloaders_header.append(_label(
            _("Who downloaded something from it") if is_folder else _("Who downloaded it"),
            css_classes=("sd-body-strong",)))
        _clear(self.downloaders_content)
        database = get_database()
        people = database.get_people_who_downloaded(path) if database is not None else []
        list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(list_box, "sd-request-list")
        add_css_class(list_box, "sd-pane-list")
        list_box.connect("row-activated", lambda _list_box, row: core.userinfo.show_user(row.sd_username))

        for username, last_at, files in people[:DETAILS_MAX_DOWNLOADERS]:
            when = as_line_start(format_time_ago(last_at))

            if is_folder:
                row = self._create_access_row(username, self._create_downloaded_list(username, files), when=when,
                                              is_tall=True)
            else:
                row = self._create_access_row(username, _label(when, css_classes=("dim-label",)))

            row.sd_username = username
            list_box.append(row)

        self.downloaders_content.append(list_box)

    @staticmethod
    def _sort_downloaded(files):
        """The songs before the covers and the like, the latest album first and each album in its order."""

        folders = {}

        for path, last_at in files.items():
            folder_path = os.path.dirname(path)
            folders[folder_path] = max(folders.get(folder_path, 0), last_at)

        return sorted(files, key=lambda path: (
            not is_song(path), -folders[os.path.dirname(path)], os.path.dirname(path).lower(), path.lower()))

    def _create_downloaded_list(self, username, files):
        """The files someone downloaded from a folder, one per line: the first ones, and a button for the rest."""

        paths = self._sort_downloaded(files)
        # A button to show only one more would take the same room as that one
        num_first = DETAILS_MAX_DOWNLOADED if len(paths) > DETAILS_MAX_DOWNLOADED + 1 else len(paths)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.append(lines)

        def add_lines(new_paths):
            for path in new_paths:
                lines.append(self._create_downloaded_line(path))

        add_lines(paths[:num_first])

        if num_first == len(paths):
            return box

        rest = paths[num_first:]
        text = (ngettext("And %s more song", "And %s more songs", len(rest)) if all(map(is_song, rest))
                else ngettext("And %s more file", "And %s more files", len(rest))) % humanize(len(rest))
        button = Gtk.Button(label=text, halign=Gtk.Align.START)

        for css_class in ("flat", "sd-link", "sd-downloaded-more"):
            add_css_class(button, css_class)

        def show_rest(is_shown):

            if is_shown:
                self.open_downloaders.add(username)
                add_lines(rest)
            else:
                self.open_downloaders.discard(username)

                for _path in rest:
                    lines.remove(lines.get_last_child())

            button.set_label(_("Show less") if is_shown else text)

        button.connect("clicked", lambda *_args: show_rest(username not in self.open_downloaders))
        box.append(button)

        if username in self.open_downloaders:
            show_rest(True)

        return box

    def _create_downloaded_line(self, path):
        """"Pulp — Common People", or the name of the file until its tags are read."""

        name = _real_name(path)
        label = _label(os.path.splitext(name)[0] if is_song(path) else name, css_classes=("dim-label",))

        if is_song(path):
            self.song_titles.get(path, callback=label.set_label)

        return label

    @staticmethod
    def _get_who_text(mode):

        if mode is None:
            return _("They have different locks. The one you choose is for all of them.")

        if mode == PathMode.INVISIBLE:
            return _("Only people with access can see it.")

        if mode == PathMode.LOCKED:
            return _("Everyone can see it, but they have to ask you for it.")

        return _("Everyone can download it, except what has a lock inside.")

    def _fill_details_who(self, database, paths, folder_paths, cards):
        """One card for the lock and who has access, as both answer who can download it. With it open to everyone
        there's nobody to add."""

        mode = self._selected_lock_mode(paths)
        inside = self._locked_rows_inside(database, folder_paths) if folder_paths else []
        card = self._details_card()
        cards.append(card)

        def add_part(widget):
            if card.get_first_child() is not None:
                add_css_class(widget, "sd-details-part")

            card.append(widget)

        # The three levels. With different ones it says so, and the one you choose is for all of them
        modes = [PathMode.PUBLIC, PathMode.LOCKED, PathMode.INVISIBLE]
        options = [_("Everyone"), _("On request"), _("Hidden")]

        if mode is None:
            modes.insert(0, None)
            options.insert(0, _("Mixed"))

        dropdown = create_dropdown(options, is_mixed=mode is None, tooltip_text=self.locks_help_text)
        dropdown.set_selected(modes.index(mode))
        dropdown.connect("notify::selected", self.on_details_lock_changed, modes)
        sdkeyboard.set_name(dropdown, _("Who can download it"))
        self.details_lock = dropdown

        icon_name = {PathMode.PUBLIC: "sd-users-symbolic", PathMode.INVISIBLE: "sd-eye-off-symbolic"}.get(
            mode, "sd-lock-symbolic")
        header = self._details_card_header(_("Who can download it"), dropdown, icon_name)
        header.set_margin_top(16)  # as far from the line as the buttons above it

        if mode != PathMode.PUBLIC or inside:
            # "Everyone" says it all
            text = pane_text(_label(self._get_who_text(mode), css_classes=("sd-t2", "sd-small"), wrap=True))
            text.set_margin_start(28)  # under the title, after its icon
            header.append(text)

        add_part(header)

        if self.details_card.get_mapped():
            self.locks_tip.show_when_mapped()

        if len(paths) == 1:
            is_open_folder = not self._get_selected_paths()

            for request, is_inside in self._get_requests_of(database, paths[0]):
                if is_inside and is_open_folder:
                    continue  # on the way to an album, "With a lock" already has the number

                add_part(self._details_request_row(request, is_inside))

        if mode != PathMode.PUBLIC:
            if self._selected_access(paths):  # with nobody, "Give access…" is enough
                people = self._create_access_people(paths)
                people.set_margin_top(12)
                people.set_margin_bottom(8)
                holder = Gtk.Box()
                people.set_hexpand(True)
                holder.append(people)
                add_part(holder)

            if "access" in self.details_writing:
                field_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12,
                                    margin_bottom=16, hexpand=True)
                self._add_details_entry("access", self._add_access_field(field_box, paths))
                holder = Gtk.Box()
                holder.append(field_box)
                add_part(holder)
            else:
                button = self._details_card_row("sd-add-symbolic", _("Give access…"))
                button.connect("clicked", lambda *_args: self._write_in_details("access"))
                add_part(button)

        if inside:
            num_files = sum(len(self._get_locked_files(folder_path)) for folder_path in folder_paths)
            title = _label(self._get_locked_text(num_files), css_classes=("sd-t2", "sd-small"))
            title.set_margin_top(12)
            title.set_margin_bottom(4)
            rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            rows.append(title)

            for row in inside[:DETAILS_MAX_LOCKED_ROWS]:
                button = self._details_card_row(
                    "sd-eye-off-symbolic" if row["mode"] == PathMode.INVISIBLE else "sd-lock-symbolic", row["name"],
                    opens=True)
                button.set_tooltip_text(f"{row['path']}\n{self._mode_text(row['mode'])}")
                button.connect("clicked", lambda *_args, path=row["path"]: self._open_from_pane(path))
                rows.append(button)

            add_part(rows)

        # The same room before the line under it. A row has room of its own, and only needs a bit around its hover. A
        # request has a colour of its own, which would touch what's around it
        next_row = header.get_next_sibling()

        if not isinstance(next_row, Gtk.Button):
            header.set_margin_bottom(16)
        else:
            header.set_margin_bottom(12 if next_row.has_css_class("sd-details-request") else 8)

        if next_row is not None:
            card.get_last_child().set_margin_bottom(4)

        for row in card:
            if row.has_css_class("sd-details-request") and not isinstance(row.get_next_sibling(), Gtk.Button):
                row.set_margin_bottom(12)

    @staticmethod
    def _details_card_row(icon_name, text, opens=False):
        """A row of the card that does something, from side to side, as in an expander of Windows Settings."""

        button = Gtk.Button(css_classes=["sd-details-card-row"])
        box = Gtk.Box(spacing=12)
        box.append(Gtk.Image(icon_name=icon_name))
        label = _label(text)
        label.set_hexpand(True)
        box.append(label)

        if opens:
            box.append(Gtk.Image(icon_name="sd-chevron-right-symbolic"))

        button.set_child(box)
        return button

    def _get_requests_of(self, database, path):
        """The requests waiting for an answer about this, or about something inside: [(request, is about what's
        inside)]."""

        key = database.normalize_path(path)
        requests = []

        for request in self.pending_requests:
            keys = [database.normalize_path(item["path"]) for item in database.get_access_request_items(request["id"])]

            if any(database.is_inside(key, item_key) for item_key in keys):
                requests.append((request, False))
            elif any(database.is_inside(item_key, key) for item_key in keys):
                requests.append((request, True))

        return requests

    def _details_request_row(self, request, is_inside):

        text = (_("%(user)s asks you for something inside") if is_inside else _("%(user)s asks you for it")) % {
            "user": request["username"]}
        button = Gtk.Button(css_classes=["sd-details-card-row", "sd-details-request"])
        box = Gtk.Box(spacing=8)
        box.append(self._avatar(request["username"]))
        label = _label(text, css_classes=("sd-body-strong",))
        label.set_hexpand(True)
        box.append(label)
        box.append(Gtk.Image(icon_name="sd-chevron-right-symbolic"))
        button.set_child(box)
        button.connect("clicked", lambda *_args: self._open_in_pane("request", request["id"]))
        return button

    @staticmethod
    def _details_card():

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-details-card")
        return card

    @staticmethod
    def _details_card_header(title, control=None, icon_name=None):
        """The first row of a group: its title with a control at the right, and what goes under them."""

        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=8, margin_bottom=8)
        title_row = Gtk.Box(spacing=12, height_request=32)  # as tall without a control

        if icon_name is not None:
            title_row.append(Gtk.Image(icon_name=icon_name))

        label = _label(title, wrap=True)  # German beside a long option
        label.set_hexpand(True)
        title_row.append(label)

        if control is not None:
            control.set_valign(Gtk.Align.CENTER)
            title_row.append(control)

        header.append(title_row)
        return header

    def _fill_details_note(self, path, cards):
        """The note has a card of its own, as it has nothing to do with who can download it. Most things never have one,
        so with no note there's no card: it's added from the right-click menu."""

        note = get_database().get_public_note(path)

        if "note" in self.details_writing:
            entry = Gtk.Entry(max_length=80)
            sdkeyboard.set_name(entry, _("Public note"))
            self._add_details_entry("note", entry)
            entry.connect("activate", self.on_details_note_entered, path)
            focus = Gtk.EventControllerFocus()
            focus.connect("leave", lambda *_args: self.on_details_note_saved(entry, path))
            entry.add_controller(focus)
            header = self._details_card_header(_("Public note"))
            header.append(entry)
            header.append(pane_text(_label(
                _("Users of Digsikah will see it."), css_classes=("sd-t2", "sd-small"), wrap=True)))
            card = self._details_card()
            card.append(header)
            cards.append(card)
            return

        if not note:
            return

        # The whole card is what you click to edit it
        header = self._details_card_header(_("Public note"), Gtk.Image(icon_name="sd-edit-symbolic"))
        header.append(pane_text(_label(note, wrap=True)))
        button = Gtk.Button(child=header, css_classes=["sd-details-card-row", "sd-details-note"])
        sdkeyboard.set_name(button, f"{_('Edit the note')}: {note}")
        button.connect("clicked", lambda *_args: self._write_in_details("note"))
        card = self._details_card()
        card.append(button)
        cards.append(card)

    def on_details_lock_changed(self, dropdown, _param, modes):

        mode = modes[dropdown.get_selected()]

        if mode is None or self._selected_lock_mode(self._get_details_paths()) == mode:
            return

        # After the drop-down has closed: changing the lock rebuilds the pane, the drop-down too
        idle_add(lambda: self._set_lock_mode(mode) and False)

    def on_details_note_entered(self, entry, path):
        self.on_details_note_saved(entry, path)
        idle_add(self._focus_selected_row)  # the list has been filled again

    def on_details_note_saved(self, entry, path):

        if self._is_filling_details or self.details_writing.pop("note", None) is None:
            return

        database = get_database()
        note = entry.get_text().strip() or None

        if database is not None:
            self._save_public_note(database, path, note)

        def refresh():
            self.refresh_files()
            self.refresh_details()

        idle_add(refresh)

    # Who has access #

    def _add_how_locks_work(self):
        """With nothing locked yet, the pane says what locks are for, in three steps."""

        section = self._details_section(_("How locks work"))
        section.set_spacing(16)
        steps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        for icon_name, title, text in (
            ("sd-lock-symbolic", _("Lock something"),
             _("Select a folder or a file and choose its lock here.")),
            ("sd-fl-lock-shield-symbolic", _("They ask, you decide"),
             # No trades: a lock is sharing with people you trust, as Soulseek's etiquette asks
             _("Everyone sees what has a lock and can ask you for it. You decide who you trust.")),
            ("sd-fl-people-team-symbolic", _("Or open it to a group"),
             _("A group opens your locked items to several people at once, like your group of friends."))
        ):
            row = Gtk.Box(spacing=12)
            icon = self._round_icon(icon_name, valign=Gtk.Align.START)
            icon.set_margin_top(2)  # level with the title and the first line under it
            row.append(icon)
            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            text_box.append(_label(title))
            text_box.append(pane_text(_label(text, css_classes=("sd-t2",), wrap=True)))
            row.append(text_box)
            steps.append(row)

        section.append(steps)

    @staticmethod
    def _create_empty_state(icon_name, title_text, text, button=None):
        """As the other empty pages: icon, title, a short explanation and maybe a button."""

        # The common StateView. A button of our own keeps its accent colour (the page's main action)
        state = StateView(icon_name, is_large=True)
        state.show_empty(title_text, text)

        if button is not None:
            button.set_halign(Gtk.Align.CENTER)
            button.set_margin_top(4)
            state.widget.append(button)

        # It scrolls: hidden, it still sets the height of the box, and the window got taller than a 1366×768 screen
        return Gtk.ScrolledWindow(child=state.widget, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)

    @staticmethod
    def _round_icon(icon_name, valign=Gtk.Align.CENTER):
        """A symbol in a grey circle of 32 px, the size of a small avatar: groups and the steps of Access."""

        holder = Gtk.CenterBox(valign=valign, halign=Gtk.Align.START, hexpand=False)
        add_css_class(holder, "sd-round-icon")
        holder.set_center_widget(Gtk.Image(icon_name=icon_name))
        holder.set_size_request(32, 32)
        return holder

    def _create_access_card(self):
        """The box on the right of Access: a 48 px header level with the list's header, and its content under it, 16 px
        from the edges, sections 24 px apart, as the details pane."""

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

    def on_show_rules(self, *_args):
        self.window.application.on_preferences(page_id="shares")

    def show_groups(self, group_id=None):
        """A new group, and a group's chip in a user's details."""
        self._open_pane_view(("group", group_id) if group_id is not None else None)

    def _groups_changed(self):
        self.refresh_access()
        self.refresh_files()

    def on_compact_changed(self, is_compact):
        """Under 1008 px the buttons keep only their icon, with the name in the tooltip, as a CommandBar."""

        self.is_compact = is_compact

        for button, label in self.compact_labels:
            label.set_visible(not is_compact)

            if button is not None:
                button.set_tooltip_text(label.get_label() if is_compact else None)

        # As File Explorer in a narrow window: the tree hides by itself, a button shows it, and it comes back when
        # there's room
        self.tree_button.set_visible(is_compact)
        self.tree_button.set_active(not is_compact)

    def _watch_people(self, *_args):
        """The server forgets who we follow the status of when the connection ends."""

        for username in {avatar.username for avatar in self._avatars}:
            core.users.watch_user(username, context="myshares")

        self._update_statuses()

    def _update_statuses(self, *_args):

        for avatar in self._avatars:
            avatar.set_status(core.users.statuses.get(avatar.username))

        if self.pane_view is not None:
            self._show_person_status(self.pane_view[1])

    def _on_user_status(self, msg):

        for avatar in self._avatars:
            if avatar.username == msg.username:
                avatar.set_status(core.users.statuses.get(msg.username))

        self._show_person_status(msg.username)

    def _avatar(self, username, large=False, valign=Gtk.Align.CENTER):
        """The same picture as in Social, in the person's colour and with their status. Someone you gave access to may
        be nobody you follow or talk to: their status is asked for here."""

        from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar  # pylint: disable=import-outside-toplevel

        core.users.watch_user(username, context="myshares")
        avatar = PersonAvatar(username, size="normal" if large else "small", status=core.users.statuses.get(username))
        avatar.widget.set_valign(valign)
        self._avatars.add(avatar)
        return avatar.widget

    @staticmethod
    def _icon_and_label(icon_name, text, css_classes=(), ellipsize=False):
        """ellipsize: for the name of a file, which can be any length, in the pane of a fixed width."""

        box = Gtk.Box(spacing=6)
        box.append(Gtk.Image(icon_name=icon_name))
        box.append(_label(text, css_classes=css_classes, ellipsize=ellipsize))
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

        if not hasattr(self, "details_pane"):
            return

        database = get_database()
        self.access_people, self.access_groups = self._collect_access(database)
        self.groups_list.refresh()

        self.refresh_details()

    def _create_access_row(self, username, description, when=None, uses_digsikah=False, is_tall=False):
        """A user in a list of the pane: picture, name, one line under it and, at the end of the first one, when.
        is_tall: with several lines under the name, the picture stays at the top."""

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        top = Gtk.Box(spacing=6)
        name_label = _label(username, css_classes=("sd-request-name",))
        top.append(sdlayout.beside_name(name_label, sdlayout.digsikah_mark(), hexpand=False) if uses_digsikah
                   else name_label)

        top.append(Gtk.Box(hexpand=True))

        if when:
            # On its own, not in a sentence: "Just now", as "Yesterday" in the lists of Social
            top.append(_label(as_line_start(when), css_classes=("dim-label",)))
            sdlayout.stand_on_line(top)

        text_box.append(top)
        text_box.append(description)

        row_box = Gtk.Box(spacing=12, margin_top=4, margin_bottom=4, margin_start=8, margin_end=8)
        row_box.append(self._avatar(username, valign=Gtk.Align.START if is_tall else Gtk.Align.CENTER))
        row_box.append(text_box)
        # The person's menu, the same everywhere
        add_person_menu(row_box, self.window.application, lambda: username)
        return Gtk.ListBoxRow(child=row_box)

    @staticmethod
    def _describe_things(names):
        return names[0] if len(names) == 1 else _("%(item)s and %(num)s more") % {
            "item": names[0], "num": humanize(len(names) - 1)}

    def _create_request_row(self, request):

        items = get_database().get_access_request_items(request["id"])
        names = [item["name"] or _real_name(item["path"]) for item in items]
        description = self._icon_and_label("sd-lock-symbolic", self._describe_things(names), ellipsize=True)

        def on_read(item):
            # "Pulp — Different Class" says more than the name of the folder
            description.get_last_child().set_text(self._describe_things([get_full_title(item)] + names[1:]))

        self._read_requested_item(items[0], on_read)
        return self._create_access_row(
            request["username"], description,
            when=format_time_ago(request["created_at"]),
            uses_digsikah=core.souldigger.uses_souldigger(request["username"]))

    def _create_person_row(self, username, grants):

        # By path: two albums can have a "CD1" each
        things = sorted(((_real_name(path), path) for path in {grant["path"] for grant in grants}),
                        key=lambda thing: (thing[0].lower(), thing[1]))
        names = [name for name, _path in things]
        # The nearest end of access, when it ends (as the time of a request)
        expiry = None

        if any(grant["expires_at"] for grant in grants):
            expiry = _format_expiry(_get_first_to_end(grants))

        description = self._icon_and_label(
            "sd-lock-symbolic", self._describe_things(names), css_classes=("dim-label",), ellipsize=True)

        def on_read(item):
            # Called the same as in the requests
            description.get_last_child().set_text(self._describe_things([get_full_title(item)] + names[1:]))

        self._read_requested_item({"path": things[0][1], "name": ""}, on_read)
        return self._create_access_row(username, description, when=expiry)

    def _create_group_row(self, group):

        num_members = len(group["members"])
        num_grants = len(group["grants"])
        text = ngettext("%(num)s user", "%(num)s users", num_members) % {"num": humanize(num_members)}
        text += " · " + (ngettext("opens %(num)s thing", "opens %(num)s things", num_grants) % {
            "num": humanize(num_grants)} if num_grants else _("opens nothing yet"))

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        text_box.append(_label(group["name"], css_classes=("sd-request-name",)))
        text_box.append(_label(text, css_classes=("dim-label",)))

        row_box = Gtk.Box(spacing=12, margin_top=4, margin_bottom=4, margin_start=8, margin_end=8)
        row_box.append(self._round_icon("sd-fl-people-team-symbolic"))
        row_box.append(text_box)

        return Gtk.ListBoxRow(child=row_box)

    @staticmethod
    def _get_folder_name(path):
        """The folder it's in: "[2012] The Princess · CD1", since "CD1" alone doesn't say of which record."""

        parts, disc = split_disc_folder(os.path.dirname(path.rstrip(os.sep)).replace(os.sep, "\\"))
        return " · ".join(part for part in (parts[-1] if parts else "", disc) if part)

    def _where(self, path):
        """"musica › Electrònica": the folder where it is, from the shared folder (as the details pane)."""

        root_path = self._get_root_path(path)
        parent_path = os.path.dirname(path)

        if root_path is None or parent_path == os.path.dirname(root_path.rstrip(os.sep)):
            return ""

        relative = os.path.relpath(parent_path, os.path.dirname(root_path.rstrip(os.sep)))
        return relative.replace(os.sep, " › ").replace("/", " › ")

    def _access_thing_row(self, grant, sub_parts, remove_tooltip=None, remove_callback=None):
        """A locked thing in the details: its lock, its name (a link to it), until when, how and where it is."""

        database = get_database()
        path = self._real_path(grant["path"])
        mode = database.get_path_mode(path) if database is not None else None

        row = Gtk.Box(spacing=12)
        add_css_class(row, "sd-access-row")
        row.append(Gtk.Image(icon_name="sd-eye-off-symbolic" if mode == PathMode.INVISIBLE else "sd-lock-symbolic"))
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, hexpand=True, valign=Gtk.Align.CENTER)
        if self._get_root_path(path) is not None:
            link = Gtk.Button(label=_real_name(path), halign=Gtk.Align.START,
                              tooltip_text=_("Show it in its folder"))
            add_css_class(link, "sd-link")
            add_css_class(link, "sd-access-link")
            link.get_child().set_ellipsize(Pango.EllipsizeMode.END)
            link.connect("clicked", lambda *_args: self.show_item(grant["path"]))
            text_box.append(link)
            self._read_requested_item(
                {"path": path, "name": ""}, lambda item: link.get_child().set_text(get_full_title(item)))
            where = self._where(path)
        else:
            # You stopped sharing it, and its access stays saved: there's no folder to show
            text_box.append(_label(_real_name(path)))
            sub_parts = [_("You don't share it now")] + sub_parts
            where = ""

        # Where it is goes last: it's the longest, and the name already takes you there, so it's what can be cut
        text_box.append(_label(" · ".join(part for part in sub_parts + [where] if part), css_classes=("sd-t2",)))
        row.append(text_box)

        if remove_callback is not None:
            remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=remove_tooltip,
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
        """"Give access to something else": one of your locked things they don't have yet, and "Give access"."""

        database = get_database()
        rows = [row for row in self._get_locked_rows(database)
                if database is not None and database.normalize_path(row["path"]) not in granted_paths]
        content = self._access_section(box, _("Give access to something else"))

        if not rows:
            content.append(pane_text(_label(
                _("They already have everything you've locked.") if username
                else _("The group already opens everything you've locked."),
                css_classes=("sd-t2",), wrap=True)))
            return

        line = Gtk.Box(spacing=8)  # as wide as the 360 px pane
        dropdown = create_dropdown([row["name"] for row in rows], can_shrink=True, enable_search=True,
                                   tooltip_text=_("One of your locked folders or files"), hexpand=True)
        dropdown.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        # What you had chosen stays when the pane is filled again
        choice_key = (username, group_id)
        chosen_path = self.give_choices.get(choice_key)
        dropdown.set_selected(next((index for index, row in enumerate(rows) if row["path"] == chosen_path), 0))

        def on_chosen(*_args):
            if dropdown.get_selected() != Gtk.INVALID_LIST_POSITION:
                self.give_choices[choice_key] = rows[dropdown.get_selected()]["path"]

        dropdown.connect("notify::selected", on_chosen)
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

    def _detail_header(self, header, picture, title, subtitle, buttons, uses_digsikah=False):

        _clear(header)
        header.append(self._back_button(_("Back"), self.close_pane_view))

        if picture is not None:
            header.append(picture)

        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        title_label = _label(title, css_classes=("sd-body-strong",))
        names.append(sdlayout.beside_name(title_label, sdlayout.digsikah_mark()) if uses_digsikah else title_label)

        subtitle_label = _label(subtitle, css_classes=("sd-t2",))
        subtitle_label.set_visible(bool(subtitle))
        names.append(subtitle_label)

        header.append(names)

        header.append(self._pane_buttons(buttons))
        return subtitle_label

    @staticmethod
    def _back_button(label, callback):

        button = Gtk.Button(icon_name="sd-arrow-left-symbolic", tooltip_text=label, valign=Gtk.Align.CENTER)

        for css_class in ("flat", "sd-pane-icon-button", "sd-back-arrow"):
            add_css_class(button, css_class)

        sdkeyboard.set_name(button, label)
        button.connect("clicked", callback)
        return button

    def _pane_buttons(self, buttons):
        """The buttons of a header of the pane, 8 px apart (as the buttons of a CommandBar)."""

        box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)

        for icon_name, label, callback in buttons:
            box.append(self._pane_button(icon_name, label, callback))

        return box

    @staticmethod
    def _pane_button(icon_name, label, callback):
        """In the 360 px pane the buttons of the header keep only their icon, with the name in the tooltip, as the
        labels of a CommandBar that don't fit."""

        button = Gtk.Button(icon_name=icon_name, tooltip_text=label, valign=Gtk.Align.CENTER)
        add_css_class(button, "sd-pane-icon-button")  # 32 × 32, as a Fluent button with only an icon
        sdkeyboard.set_name(button, label)
        button.connect("clicked", callback)
        return button

    def _show_person_status(self, username):
        """Also in words, under their name. Only the text changes: the buttons beside it may have the focus."""

        if self.pane_view != ("person", username):
            return

        from pynicotine.gtkgui.sdstatus import describe_person_status  # pylint: disable=import-outside-toplevel
        text = describe_person_status(core.users.statuses.get(username), self.window)
        self.person_status_label.set_text(text)
        self.person_status_label.set_visible(bool(text))

    def _fill_person_header(self, username):

        self.person_status_label = self._detail_header(self.person_header, self._avatar(username), username, "", (
            ("sd-chat-symbolic", _("Message"), lambda *_args: core.privatechat.show_user(username)),
            ("sd-person-symbolic", _("Profile"), lambda *_args: core.userinfo.show_user(username))
        ), uses_digsikah=core.souldigger.uses_souldigger(username))
        self._show_person_status(username)

    def _fill_person_detail(self, username):

        _clear(self.person_content)
        grants = self.access_people.get(username, [])
        self._fill_person_header(username)

        content = self._access_section(self.person_content, _("What they can access"))

        if not grants:
            content.append(pane_text(_label(
                _("Nothing with a lock yet."), css_classes=("sd-t2",), wrap=True)))

        for grant in sorted(grants, key=lambda grant: _real_name(grant["path"]).lower()):
            if grant["group_id"] is not None:
                content.append(self._access_thing_row(
                    grant, [_format_expiry(grant), _("Group: %(group)s") % {"group": grant["group_name"]}]))
                continue

            how = _("Individual · request accepted") if grant["request_id"] else _("Individual")
            content.append(self._access_thing_row(
                grant, [_format_expiry(grant), how], remove_tooltip=_("Remove access"),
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

        if not grants:
            return

        self.person_content.append(pane_text(_label(
            _("If you remove someone's access, they aren't told. What they already downloaded can't be removed from "
              "their computer, but they won't be able to download anything else."), css_classes=("sd-t2",), wrap=True)))

    def _fill_group_detail(self, group_id):

        # What you were writing stays when the pane is filled again, as after a scan
        text, position, has_focus = "", 0, False

        if self.group_member_entry is not None and self.group_member_entry.sd_group_id == group_id:
            text = self.group_member_entry.get_text()
            position = self.group_member_entry.get_position()
            has_focus = bool(self.group_member_entry.get_state_flags() & Gtk.StateFlags.FOCUS_WITHIN)

        _clear(self.group_content)
        self.group_member_entry = None
        group = next((group for group in self.access_groups if group["id"] == group_id), None)

        if group is None:
            return False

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
                grant, [], remove_tooltip=_("Remove access"),
                remove_callback=lambda grant_id=grant["id"]: self.groups_list.on_revoke(grant_id)))

        if not group["grants"]:
            content.append(pane_text(_label(
                _("Nothing yet. Lock something and choose this group."), css_classes=("sd-t2",), wrap=True)))

        content = self._access_section(self.group_content, _("Users"))

        for username in group["members"]:
            row = Gtk.Box(spacing=12)
            add_css_class(row, "sd-access-row")
            row.append(self._avatar(username))
            row.append(_label(username, css_classes=("sd-request-name",)))
            row.get_last_child().set_hexpand(True)
            add_person_menu(row, self.window.application, lambda username=username: username)
            remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Remove from group"),
                                       valign=Gtk.Align.CENTER)
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-icon-button")
            remove_button.connect("clicked", lambda *_args, username=username: self.groups_list.on_remove_member(
                group["id"], username))
            row.append(remove_button)
            content.append(row)

        line = Gtk.Box(spacing=8, margin_top=4)
        entry = self.group_member_entry = Gtk.Entry(
            text=text, placeholder_text=_("Username"), hexpand=True, width_chars=8)
        entry.sd_group_id = group_id
        add_button = Gtk.Button(label=_("Add"))  # "Give access" under it has the accent: only one per screen

        def on_add(*_args):
            username = entry.get_text().strip()
            database = get_database()

            if username and database is not None:
                entry.set_text("")
                database.add_group_member(group["id"], username)
                self.groups_list._changed()  # pylint: disable=protected-access
                self.group_member_entry.grab_focus()  # built again, ready for the next one

        entry.connect("activate", on_add)
        add_button.connect("clicked", on_add)
        line.append(entry)
        line.append(add_button)
        content.append(form_field(line))

        self._give_more_box(self.group_content, {grant["path"] for grant in group["grants"]}, group_id=group["id"])

        if has_focus:
            entry.grab_focus()
            entry.set_position(position)

        return True

    def _real_path(self, path):
        """Grants keep paths without case on Windows: the real path, from the shared folders down."""

        database = get_database()

        if database is None:
            return path

        for root_path in self.root_paths:
            normalized_root = database.normalize_path(root_path)

            if path == normalized_root:
                return root_path

            if not database.is_inside(path, normalized_root):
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
        """Opens the folder where it is, in Files, and selects it."""

        if not self.folder_paths:
            # Shared Folders hasn't been opened yet, and it's still about to read them
            self.refresh()

        real_path = self._real_path(path)
        self.shown_path = real_path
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

        idle_add(select)

    def on_remove_access(self, _button, grant_ids):

        def refresh():
            self.refresh_access()
            self.refresh_files()

        remove_access(grant_ids, refresh)

    # Access requests #

    def _build_request_card(self):
        """A request: who it's from on the 48 px header line (as a user or a group), the rest under it."""

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        add_css_class(card, "sd-card")
        self.request_header = Gtk.Box(spacing=12)
        add_css_class(self.request_header, "sd-access-detail-header")
        card.append(self.request_header)
        sdlayout.add_header_line(card, self.request_header)
        self.request_detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=16,
                                      margin_end=16, margin_top=16, margin_bottom=16)
        self.request_detail.add_css_class("sd-request-detail")
        card.append(Gtk.ScrolledWindow(child=self.request_detail, vexpand=True,
                                       hscrollbar_policy=Gtk.PolicyType.NEVER))
        # The answer is always in sight, whatever they ask for
        self.request_footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=16, margin_end=16,
                                      margin_bottom=16)
        card.append(self.request_footer)
        self.request_card = card

    def refresh_requests(self, *_args):

        database = get_database()
        self.pending_requests = database.get_access_requests("pending") if database is not None else []
        self.num_pending_requests = len(self.pending_requests)  # for the tab, before the section has ever been open

        if not hasattr(self, "details_pane"):
            return

        self._update_pane_count()
        self.refresh_details()

    def _show_request_detail(self, request_id):
        """False if it isn't waiting for an answer any more."""

        database = get_database()
        request = database.get_access_request(request_id) if database is not None else None

        if request is None or not any(pending["id"] == request_id for pending in self.pending_requests):
            return False

        if self.shown_request_id == request_id:
            return True  # what you're writing and what you turned off stay

        self.shown_request_id = request_id
        _clear(self.request_detail)
        _clear(self.request_footer)
        self.request_item_switches = {}
        username = request["username"]
        person = database.get_person(username)
        is_following = person is not None and bool(person["following"])
        relation = _("You follow them") if is_following else ""  # no "You don't follow them" label

        # Who, as in the details of a user: following them and their folders are in their profile
        self._detail_header(self.request_header, self._avatar(username), username, relation, (
            ("sd-chat-symbolic", _("Message"), lambda *_args: core.privatechat.show_user(username)),
            ("sd-person-symbolic", _("Profile"), lambda *_args: core.userinfo.show_user(username))
        ), uses_digsikah=core.souldigger.uses_souldigger(username))

        # What we know about them, from our own history
        stats = self._create_request_stats(username, database, person)
        self.request_detail.append(stats)
        self.request_detail.append(Gtk.Separator(margin_top=4, margin_bottom=4))

        # What they ask for: with more than one thing, a switch for each
        items = database.get_access_request_items(request_id)
        self.request_detail.append(_label(_("Asks for access to"), css_classes=("dim-label",)))

        for item in items:
            row = self._create_requested_row(item, is_only=len(items) == 1)
            self.request_detail.append(row)

        row.set_margin_bottom(8)

        if request["message"]:
            self.request_detail.append(_label(_("Their message"), css_classes=("dim-label",)))
            message = _label(request["message"], wrap=True)
            message.add_css_class("sd-quote")
            self.request_detail.append(readable_text(message))

        self.request_detail.append(_label(_("Your reply · optional"), css_classes=("dim-label",)))
        self.reply_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False,
                                       top_margin=8, bottom_margin=8, left_margin=10, right_margin=10)
        self.reply_view.add_css_class("sd-reply")
        self.reply_view.set_size_request(-1, 64)
        reply_placeholder = _label(
            _("For example: “It's open for you this week, enjoy it!” · it's sent as a private message, "
              "whether you accept or not"), css_classes=("dim-label",), wrap=True)
        reply_placeholder = readable_text(reply_placeholder)
        reply_placeholder.set_can_target(False)
        reply_placeholder.set_valign(Gtk.Align.START)
        reply_placeholder.set_margin_start(10)
        reply_placeholder.set_margin_end(10)  # in the 360 px pane its end was cut
        reply_placeholder.set_margin_top(8)
        reply_overlay = Gtk.Overlay(child=self.reply_view)
        reply_overlay.add_overlay(reply_placeholder)
        reply_overlay.set_measure_overlay(reply_placeholder, True)  # In some languages it takes three lines
        self.reply_view.get_buffer().connect(
            "changed", lambda buffer: reply_placeholder.set_visible(buffer.get_char_count() == 0))
        self.request_detail.append(form_field(reply_overlay))

        # "Give access for 7 days" with the duration menu (a Windows 11 SplitButton, the same piece as "Clear finished"
        # in Transfers), and Deny
        last_duration = config.sections["souldigger"]["last_grant_duration"]
        self.grant_duration = last_duration if last_duration in DURATION_LABELS else GrantDuration.WEEK

        self.give_button = Gtk.Button()
        self.give_button.add_css_class("suggested-action")
        self.give_button.connect("clicked", self.on_give_access, request_id, items)

        # The arrow opens a menu with the four durations as radio items, the current one marked, as the MenuFlyout of a
        # WinUI SplitButton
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
        self.duration_button = duration_button

        split_button = sdlayout.split_button(self.give_button, duration_button)
        split_button.insert_action_group("sdgrant", duration_actions)
        self._update_give_button()

        deny_button = Gtk.Button(child=self._icon_and_label("sd-dismiss-symbolic", _("Deny")))
        deny_button.set_tooltip_text(_("They can't ask you for it again for 7 days"))
        deny_button.connect("clicked", self.on_deny, request_id)

        # The buttons stay at the bottom of the card, below a line
        self.request_footer.append(Gtk.Separator())
        buttons = Gtk.Box(spacing=12)
        buttons.append(split_button)
        duration_button.set_tooltip_text(_("Choose for how long. We remember the last one."))
        buttons.append(Gtk.Box(hexpand=True))
        buttons.append(deny_button)
        self.request_footer.append(buttons)
        return True

    def _read_requested_item(self, item, callback):

        path = self._real_path(item["path"])
        self.requested_items.get(path, self._get_virtual_path(path), item["name"] or _real_name(item["path"]),
                                 callback=callback)

    def _create_requested_row(self, item, is_only):
        """What it is, to be opened with a click, and its facts under it or, with several things, its switch."""

        path = self._real_path(item["path"])
        card = RequestedCard(item["name"] or _real_name(item["path"]), self.requested_items.covers,
                             is_short=not is_only)
        card.set_tooltip_text(path)
        card.connect("clicked", self.on_open_requested, path)
        is_shared = self._get_root_path(path) is not None

        if is_only:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            box.append(card)
            facts = Gtk.Grid(column_spacing=12, row_spacing=8, visible=False)
            box.append(facts)

            def on_read(requested):
                card.show_item(path, requested, is_shared)
                self._fill_requested_facts(facts, path, requested)
        else:
            box = Gtk.Box(spacing=12)
            box.append(card)
            switch = Gtk.Switch(active=True, valign=Gtk.Align.CENTER)
            sdkeyboard.set_name(switch, item["name"] or _real_name(item["path"]))
            switch.connect("notify::active", lambda *_args: self._update_give_button())
            self.request_item_switches[item["path"]] = switch
            box.append(switch)

            def on_read(requested):
                card.show_item(path, requested, is_shared)

        self._read_requested_item(item, on_read)
        return box

    def _fill_requested_facts(self, grid, path, requested):
        """As the properties of a file in this pane: a name on the left and the value beside it."""

        if not requested.exists:
            return

        grid.set_visible(True)
        contents, quality = get_facts(requested)
        rows = [
            (_("Label"), requested.label),
            (_("Genre"), requested.genre),
            (_("Contents"), contents if requested.is_folder else ""),
            (_("Quality"), quality),
            (_("Size"), human_size(requested.size)),
            (_("Location"), self._where(path))
        ]
        mode = get_database().get_effective_rule(path)[1]

        if mode != PathMode.LOCKED:
            # The lock changed after they asked
            rows.append((_("Lock"), _("Hidden") if mode == PathMode.INVISIBLE else _("No lock")))

        for index, (name, value) in enumerate(row for row in rows if row[1]):
            grid.attach(_label(name, css_classes=("sd-t2",), ellipsize=False), 0, index, 1, 1)
            value_label = _label(value)
            value_label.set_hexpand(True)
            grid.attach(value_label, 1, index, 1, 1)

    def on_open_requested(self, _button, path):
        """In the list beside the request, which stays: a folder shows what's inside, a file is marked in its folder.
        Nothing gets selected, since what you select takes the place of the request."""

        self.is_pane_view_kept = True

        if os.path.isdir(encode_path(path, prefix=False)):
            self.open_folder(path)
            return

        self.open_folder(os.path.dirname(path))

        for index, row in enumerate(self.file_rows):
            if row["path"] == path:
                self.file_view.scroll_to(index, None, Gtk.ListScrollFlags.FOCUS, None)
                break

    @classmethod
    def _create_request_stats(cls, username, database, person):

        # In the 360 px pane, two columns; a title that doesn't fit goes on two lines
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
    def _stars(stars):
        """Five stars, the given ones in the accent colour."""

        box = Gtk.Box(spacing=2, tooltip_text=_("Not rated") if stars is None else None)

        for index in range(5):
            # The same star icons as the rating of users, not a ★ character
            is_on = stars is not None and index < stars
            star = Gtk.Image(icon_name="sd-star-filled-symbolic" if is_on else "sd-star-symbolic")
            add_css_class(star, "sd-star-on" if is_on else "sd-star-off")
            box.append(star)

        return box

    @staticmethod
    def _files_text(num):
        return ngettext("%(num)s file", "%(num)s files", num) % {"num": humanize(num)}

    def _update_give_button(self):

        self.give_button.set_label(GIVE_ACCESS_LABELS[self.grant_duration])

        # With everything switched off there's nothing to give, and Deny is right beside it
        switches = self.request_item_switches.values()
        has_items = not switches or any(switch.get_active() for switch in switches)
        self.give_button.set_sensitive(has_items)
        self.duration_button.set_sensitive(has_items)
        self.give_button.set_tooltip_text(None if has_items else _("Turn on something to give access"))

    def on_duration_chosen(self, action, state):

        action.set_state(state)
        self.grant_duration = state.get_string()
        self._update_give_button()

    def _get_reply(self):

        buffer = self.reply_view.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip() or None

    def on_give_access(self, _button, request_id, items):

        duration = self.grant_duration
        granted_paths = [
            item["path"] for item in items
            if item["path"] not in self.request_item_switches or self.request_item_switches[item["path"]].get_active()
        ]

        if not granted_paths:
            return

        username = self._get_request_username(request_id)
        core.accessrequests.answer(request_id, granted_paths, duration=duration,
                                   reply=self._get_reply())

        if username:
            # The next request takes its place, and it could look like the same one
            show_note(_("%s has access now") % username)

    def on_deny(self, _button, request_id):

        username = self._get_request_username(request_id)
        core.accessrequests.deny(request_id, reply=self._get_reply())

        if username:
            show_note(_("Request from %s denied") % username)

    @staticmethod
    def _get_request_username(request_id):

        database = get_database()
        request = database.get_access_request(request_id) if database is not None else None
        return request["username"] if request is not None else None
