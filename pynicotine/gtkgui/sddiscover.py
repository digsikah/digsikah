# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah: «Discover», a view of Users › Your users (W-Descobreix, D-069, D-344, D-349, D-491).

People with similar tastes come from two places:
- Soulseek's «Likes» list: the server's similar users, for everyone.
- Their library: when you pick someone, we ask for their list (without opening a Browse tab) and compare
  it with yours: what only they have, and what you have in common.

Nothing is sent anywhere else, and nothing is kept on disk.
"""

import os
import random

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdowned import OWNED
from pynicotine.sdtastes import like_key
from pynicotine.sdtastes import pick_searched_artists
from pynicotine.sdtastes import plan_auto_likes
from pynicotine.sdtastes import remember_searched
from pynicotine.sdtastes import SEARCH_POOL
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size

from pynicotine.utils import humanize

AUDIO_EXTENSIONS = {"mp3", "flac", "ogg", "oga", "opus", "m4a", "aac", "wav", "aif", "aiff", "wma", "ape", "wv", "mpc"}
MAX_FOLDERS = 200
LEFT_WIDTH = 360        # px at 100 %: the box of people (D-690)
FOLDER_NAME_WIDTH = 420  # px at 100 %: the name column of their folders (D-519)
FOLDER_NAME_MIN_WIDTH = 140  # how narrow it can get in a small window (D-776: 160 squeezed Social's list at 1366 px)
# D-788: a folder row is no wider than this. The name column stretches up to about 470 px (an «Artist — 1971 -
# Album» name fits whole) and the format, the size and «Download» stay right after it, as the columns of File
# Explorer; what's left of a wide card stays empty at the end
FOLDER_ROW_MAX_WIDTH = 880
# D-788: below this card width (px at 100 %) the format and the size go under the name, so the name keeps the row
FOLDER_ROWS_TWO_LINES_BELOW = 720
SEEDED_LIKES = 10
# D-379: who downloads most from you, and who shares your artists (background searches, one at a time)
TOP_DOWNLOADERS = 15
SEARCHED_LIKES = 10
SEARCH_INTERVAL = 45     # seconds between two background searches
SEARCH_LIFETIME = 60     # seconds a background search keeps collecting answers
# A popular artist brings thousands of answers in a minute: enough people, then the search stops (PC test, 12-12)
MAX_USERS_PER_SEARCH = 30   # D-844: was 100, and the first artist filled the whole list
MAX_PEOPLE = 50


def _normalize(name):
    return " ".join(name.casefold().replace("_", " ").split())


def _split(folder_path):
    return [part for part in folder_path.replace("/", "\\").split("\\") if part and not part.endswith(":")]


def _artist_and_album(folder_path):

    from pynicotine.gtkgui.sdprofile import is_artist_name  # pylint: disable=import-outside-toplevel

    parts = _split(folder_path)

    if not parts:
        return None, ""

    album = parts[-1]

    if " - " in album:
        artist = album.partition(" - ")[0].strip()

        if is_artist_name(artist):
            return artist, album

    if len(parts) >= 2 and is_artist_name(parts[-2]) and not parts[-2].startswith("@@"):
        return parts[-2], album

    return None, album


def _get_own_library():
    """(artists, albums) you share, normalized, from the names of your folders."""

    artists = set()
    albums = set()
    file_paths = getattr(core.shares, "file_path_index", None) if core.shares is not None else None

    for folder_path in {os.path.dirname(file_path) for file_path in file_paths or ()}:
        artist, album = _artist_and_album(folder_path)

        if artist:
            artists.add(_normalize(artist))

        if album:
            albums.add(_normalize(album))
            albums.add(_normalize(album.partition(" - ")[2] or album))

    from pynicotine.gtkgui.sdprofile import get_own_top_artists  # pylint: disable=import-outside-toplevel

    for artist, _count in get_own_top_artists(None):
        artists.add(_normalize(artist))

    return artists, albums


def _capitalize(name):
    """Each word with a capital («chase & status» → «Chase & Status»), for a like whose spelling we don't know."""
    return " ".join(word[:1].upper() + word[1:] for word in name.split())


def _create_wrap_box():
    """Chips one after the other, wrapping to the next line (a FlowBox spreads them out)."""

    try:
        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Adw", "1")
        from gi.repository import Adw  # pylint: disable=import-outside-toplevel,no-name-in-module

        return Adw.WrapBox(child_spacing=8, line_spacing=8, hexpand=True)

    except (AttributeError, ImportError, ValueError):
        return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, hexpand=True, column_spacing=8, row_spacing=8,
                           max_children_per_line=30)


class _PersonBlock:
    """D-776: what the profile view needs from the card it's shown in (as the card beside a chat, sdchatperson):
    its widget, and «short» for the head of the profile alone."""

    sd_short = True
    first_moment = None

    def __init__(self, page, widget):
        self.page = page
        self.widget = widget

    def show_mode(self, _mode, path=None):
        """A folder of theirs: at full width, in Social."""

        if self.page.selected_username:
            core.userbrowse.browse_user(self.page.selected_username, path=path)


class RecordRows:
    """The rows of someone's folders on the right of Discover and Following (D-776, D-781): group headers you can
    fold and one row per folder. The page has view, _collapsed_groups, _repeated_names and _fill_folders()."""

    def _create_group_row(self, order, title, count):

        is_open = order not in self._collapsed_groups
        # D-830: the ⌄ on the column of the folders' icons and the title on the column of their names
        # D-825: the same › and ˅ as every other list that folds (Fluent chevrons, not GTK's own arrows)
        content = Gtk.Box(spacing=12)
        content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic" if is_open else "sd-chevron-right-symbolic"))
        label = Gtk.Label(label=title, xalign=0)
        add_css_class(label, "sd-body-strong")
        content.append(label)
        number = Gtk.Label(label=ngettext("%s record", "%s records", count) % humanize(count), xalign=0)
        add_css_class(number, "sd-t2")
        content.append(number)
        button = Gtk.Button(child=content, halign=Gtk.Align.START, margin_start=4, margin_top=8)
        add_css_class(button, "flat")
        add_css_class(button, "sd-discover-group")
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"{title}, {number.get_text()}"])
        # An int: «boolean or undefined» goes as a number to GTK (a bool gave a GLib warning)
        button.update_state([Gtk.AccessibleState.EXPANDED], [int(is_open)])
        button.connect("clicked", self.on_group_clicked, order)
        row = Gtk.ListBoxRow(child=button, activatable=False, selectable=False)
        add_css_class(row, "sd-discover-group-row")
        return row

    def _watch_folder_width(self, scrolled):
        """D-788: the folder rows change to two lines when the card is narrow (Discover and Following at 1366 px
        gave the name 150 px), and back when it's wide again."""

        from pynicotine.gtkgui.widgets.sdclamp import WidthWatcher  # pylint: disable=import-outside-toplevel
        self._two_line_rows = False
        return WidthWatcher(scrolled, FOLDER_ROWS_TWO_LINES_BELOW, self._on_folder_width)

    def _on_folder_width(self, is_narrow):

        if is_narrow != self._two_line_rows:
            self._two_line_rows = is_narrow
            self._fill_folders()

    def on_group_clicked(self, _button, order):

        if order in self._collapsed_groups:
            self._collapsed_groups.remove(order)
        else:
            self._collapsed_groups.add(order)

        self._fill_folders()

    @staticmethod
    def _get_record_name(item):

        album = item["album"]

        if item["artist"] and not _normalize(album).startswith(_normalize(item["artist"])):
            # D-690: «Thelonious Monk — Brilliant Corners», when the artist is the folder above. D-776: unless the
            # name starts with them; «Aqua» inside «1997 - Aquarium» hid the artist
            album = f"{item['artist']} — {album}"

        return album

    def _create_folder_row(self, username, item, line=None, can_download=None):
        """line: a grey line under the name («2 h ago»). can_download: False for what you already have."""

        # D-788 (Víctor, 17-12, at 2560 px: the rows «float»): with the name stretched to the card's right edge
        # (D-776) the format and the size ended 900 px away from the name. Per row and not around the list, so
        # the empty, waiting and error screens stay in the middle of the card
        from pynicotine.gtkgui.widgets.sdclamp import Clamp  # pylint: disable=import-outside-toplevel
        return Clamp(self._build_folder_row(username, item, line, can_download), FOLDER_ROW_MAX_WIDTH, start=True)

    def _build_folder_row(self, username, item, line, can_download):

        from pynicotine.gtkgui.widgets.columnview import format_quality  # pylint: disable=import-outside-toplevel

        # D-830: the icon on the line of the picture and the numbers above it, 16 px from the box (it was at 14, and
        # the ⌄ of the group at 18)
        row = Gtk.Box(spacing=12, margin_start=16, margin_end=16, margin_top=6, margin_bottom=6)
        icon = Gtk.Image(icon_name="sd-lock-symbolic" if item["locked"] else "sd-folder-symbolic",
                         valign=Gtk.Align.START, margin_top=2)
        row.append(icon)

        # D-781: what you downloaded keeps only its quality text in the history; a new folder of someone whose
        # list isn't here only has its number of files
        if item.get("quality") is not None:
            quality_text = item["quality"]
        elif item["audio_files"]:
            first_audio = item["audio_files"][0]
            quality_text = format_quality(first_audio.path, first_audio.attributes)
        else:
            quality_text = ngettext("%s file", "%s files", item.get("num_files", 0)) % humanize(
                item.get("num_files", 0))

        total_size = sum(file_data.size for file_data in item["files"])
        size_text = human_size(total_size) if total_size else ""
        two_lines = getattr(self, "_two_line_rows", False)

        if two_lines:
            # D-788: in a narrow card the format and the size go under the name, in grey, and the name has the
            # whole row (at 1366 px it had 150 px and every name was cut)
            line = " · ".join(text for text in (line, quality_text, size_text) if text)

        # D-776, D-788: the name column takes the room that's left in the row (no wider than FOLDER_ROW_MAX_WIDTH),
        # so the format, the size and the button stay next to the name. D-569: it's the same width in every row,
        # so they stay lined up; a longer name is cut with «…» (all of it under the pointer). max_width_chars=1
        # keeps the labels' natural width small
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=False)
        album = self._get_record_name(item)
        title = Gtk.Label(label=album, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1,
                          tooltip_text=item["folder"])
        add_css_class(title, "sd-folder-name")
        texts.append(title)

        if _normalize(album) in self._repeated_names:
            # Where it is, in grey: «Music › 2023», cut at the start if it's long, as File Explorer's paths
            parents = [part for part in _split(item["folder"])[:-1] if not part.startswith("@@")]

            if parents:
                place = Gtk.Label(label=" › ".join(parents[-2:]), xalign=0, max_width_chars=1,
                                  ellipsize=Pango.EllipsizeMode.START)
                add_css_class(place, "sd-t2")
                texts.append(place)

        if line:
            # D-781: when the folder came, or who added it and when (D-788: the format and the size if narrow)
            line_label = sdlayout.full_text_when_cut(Gtk.Label(label=line, xalign=0, max_width_chars=1,
                                                               ellipsize=Pango.EllipsizeMode.END))
            add_css_class(line_label, "sd-t2")
            texts.append(line_label)

        if item.get("reason"):
            # D-690: the group header says why; the reason stays under the pointer
            title.set_tooltip_text(f"{item['folder']}\n{item['reason']}")

        # Recorregut dd554e3: the same width in every row, but it can shrink in a narrow window (at 1366 px the
        # window grew wider than the screen)
        from pynicotine.gtkgui.widgets.sdclamp import ShrinkableWidth  # pylint: disable=import-outside-toplevel
        name_column = ShrinkableWidth(texts, FOLDER_NAME_WIDTH, FOLDER_NAME_MIN_WIDTH)
        name_column.set_hexpand(True)
        row.append(name_column)

        if two_lines:
            return self._add_download_button(row, username, item, can_download)

        quality = sdlayout.full_text_when_cut(Gtk.Label(
            label=quality_text, xalign=0,
            width_chars=22, max_width_chars=22, ellipsize=Pango.EllipsizeMode.END))
        row.append(quality)

        size = Gtk.Label(label=size_text, xalign=1,
                         width_chars=10, max_width_chars=10)
        add_css_class(size, "sd-t2")
        row.append(size)
        return self._add_download_button(row, username, item, can_download)

    def _add_download_button(self, row, username, item, can_download):

        if can_download is None:
            can_download = self.view != "common"

        if not can_download:
            # You already have it: nothing to download
            return row

        # D-776 (coherence 14): the same buttons as the record rows of Search (D-255, D-593): «Download» shows
        # when the pointer or the focus is on the row, «Request access» always (CSS: sd-discover-folders)
        if item["locked"]:
            button = Gtk.Button(label=_("Request access"), valign=Gtk.Align.CENTER)
            with_icon(button, "sd-lock-symbolic")  # D-521
            add_css_class(button, "sd-row-request")
        else:
            content = Gtk.Box(spacing=6)
            content.append(Gtk.Image(icon_name="sd-arrow-download-symbolic"))
            content.append(Gtk.Label(label=_("Download")))
            button = Gtk.Button(child=content, valign=Gtk.Align.CENTER)
            add_css_class(button, "sd-row-download")

        add_css_class(button, "sd-row-button")
        button.connect("clicked", self.on_download_folder, username, item)
        row.append(button)
        return row

    @staticmethod
    def on_download_folder(button, username, item):
        """Downloading something with a lock is what sends the request (D-031)."""

        destination = core.downloads.get_folder_destination(username, item["folder"])

        for file_data in item["files"]:
            if item["locked"] and core.accessrequests is not None:
                # D-710: a request you sent
                core.accessrequests.mark_locked_download(username, "\\".join([item["folder"], file_data.path]))

            core.downloads.enqueue_download(
                username, virtual_path="\\".join([item["folder"], file_data.path]), folder_path=destination,
                size=file_data.size, file_attributes=file_data.attributes)

        button.set_sensitive(False)


class DiscoverPage(RecordRows):
    """Your tastes on top, similar people on the left, what they have on the right."""

    def __init__(self, searches):

        self.searches = searches
        self.window = searches.window
        self.similar_users = []          # [(username, rating)]
        self.libraries = {}              # username: {"public": [(folder, files)], "private": [...]}
        self.requested = set()
        self._failed_offline = {}        # username: whether they were offline when their list failed (D-596)
        self.comparisons = {}            # username: comparison
        self.selected_username = None
        # Recorregut dd554e3 (6): whether you opened the one on the right yourself. If it opened by itself (the
        # first of the list), entering Discover opens the first of the list again: the list is sorted again
        # while you're away, and the one that opened by itself ended up far down (MadTiger972)
        self._picked_by_you = False
        self._picking_by_itself = False
        self.view = "only"
        self.own_library = None
        self._filling_people = False
        self._wait_timer_id = None
        self._item_counts = {}          # username: how many of your likes they share (from ItemSimilarUsers)
        self._item_likes = {}           # username: which of your likes, to say it (D-690)
        self._collapsed_groups = set()  # D-690: the groups of «Only X has it» you folded
        self._nobody_found = False
        self.downloaders = {}           # username: files they downloaded from you (D-379)
        self._num_files = {}            # username: files they share, asked for the rows' grey line (D-794)
        self.artist_matches = {}        # username: {like: files of it they share} (D-379)
        self._likes_to_search = []
        self._hidden_searches = {}      # token: like
        self._searched_names = {}       # like key: «Parov Stelar», for artists that aren't among your likes
        self._search_timer_id = None
        self._merge_timer_id = None
        self._search_users = {}         # token: usernames that answered
        self._list_timers = {}          # username: timer that gives up waiting for their list
        self._repeated_names = set()    # record names that show more than once in the list on the right

        # IconNotebook shows and hides the first child of a page
        self.container = Gtk.Box()
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        self.container.append(self.content)
        add_css_class(self.content, "sd-discover")

        self._create_toolbar()
        self._create_body()

        for event_name, callback in (
            ("similar-users", self.on_similar_users),
            ("item-similar-users", self.on_item_similar_users),
            ("hidden-search-response", self.on_hidden_search_response),
            ("server-disconnect", self.on_server_disconnect),
            ("shared-file-list-response", self.on_shared_file_list),
            ("shared-file-list-failed", self.on_shared_file_list_failed),
            ("add-interest", self.on_likes_changed),
            ("remove-interest", self.on_likes_changed),
            ("server-login", self.on_server_login),
            # D-792 (repàs 70331ee): the red ⊘ of a banned person comes and goes at once, as in the conversations
            ("ban-user", self.on_ban_changed),
            ("unban-user", self.on_ban_changed),
            ("ignore-user", self.on_ban_changed),
            ("unignore-user", self.on_ban_changed),
            ("user-stats", self.on_user_stats)
        ):
            events.connect(event_name, callback)

        self.container.connect("map", self.on_map)

    # Building #

    def _create_toolbar(self):

        # D-622 (D-500): your tastes go inside the box of «People with similar tastes», at its top, so the box starts
        # at the same height as in every section. «+ Add» is the last chip: it opens a flyout with the field
        self.tastes_area = rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=16,
                                          margin_end=16, margin_top=0, margin_bottom=12)

        self.add_entry = Gtk.Entry(placeholder_text=_("Add an artist or a genre you like"), hexpand=True,
                                   primary_icon_name="sd-heart-symbolic", valign=Gtk.Align.CENTER)
        self.add_entry.connect("activate", self.on_add_like)

        add_content = Gtk.Box(spacing=8)
        add_content.append(Gtk.Image(icon_name="sd-add-symbolic"))
        add_content.append(Gtk.Label(label=_("Add")))
        add_button = Gtk.Button(child=add_content, valign=Gtk.Align.CENTER)
        # D-400: the main action in the accent colour, right after the field
        add_css_class(add_button, "suggested-action")
        add_button.connect("clicked", self.on_add_like)

        self.add_row = Gtk.Box(spacing=8, margin_start=4, margin_end=4, margin_top=4, margin_bottom=4)
        self.add_row.append(self.add_entry)
        sdlayout.cap_field(self.add_entry)  # D-462
        self.add_row.append(add_button)
        self.refresh_button = Gtk.Button(icon_name="sd-retry-symbolic", valign=Gtk.Align.CENTER,
                                         tooltip_text=_("Ask Soulseek again for people with your tastes"))
        add_css_class(self.refresh_button, "flat")
        self.refresh_button.connect("clicked", self.on_refresh)

        # D-690: your tastes fold into a button on the box's header, so the people get the whole height; the
        # flyout has what the box had (D-634), and the field to add one right at its foot
        tastes_row = self.tastes_row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=4,
                                               margin_end=4, margin_top=4, margin_bottom=4,
                                               width_request=LEFT_WIDTH)
        self.tastes_label = tastes_label = Gtk.Label(
            label=_("Your tastes:"), xalign=0)
        add_css_class(tastes_label, "sd-body-strong")
        tastes_row.append(tastes_label)

        # D-634: said once, in the open, so nobody thinks they have to type their tastes in
        self.tastes_hint = Gtk.Label(
            label=_("They come by themselves from the folders you share. Add genres, or what you like and don't "
                    "share."), xalign=0, wrap=True, max_width_chars=30)
        add_css_class(self.tastes_hint, "sd-caption")
        add_css_class(self.tastes_hint, "sd-t2")
        tastes_row.append(self.tastes_hint)

        self.likes_box = _create_wrap_box()

        if hasattr(self.likes_box, "set_natural_line_length"):
            # The chips wrap inside the flyout, instead of widening it
            self.likes_box.set_natural_line_length(int((LEFT_WIDTH - 8) * get_ui_scale()))

        tastes_row.append(self.likes_box)
        self.add_row.set_margin_start(0)
        self.add_row.set_margin_end(0)
        self.add_row.set_margin_top(4)
        tastes_row.append(self.add_row)
        rows.append(self._create_call_to_action())

        # D-745: the heart looked like likes you had to give. A grey line under the title says, in words, where your
        # tastes come from, as the line under the name in the box beside it; the flyout is the same (D-634)
        tastes_content = Gtk.Box(spacing=6)
        self.tastes_source = Gtk.Label(label=_("Based on your collection"), xalign=0)
        add_css_class(self.tastes_source, "sd-t2")
        tastes_content.append(self.tastes_source)
        self.tastes_count = Gtk.Label(valign=Gtk.Align.CENTER)
        add_css_class(self.tastes_count, "sd-subtab-count")
        tastes_content.append(self.tastes_count)
        tastes_content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic", pixel_size=12))
        tastes_popover = Gtk.Popover(child=tastes_row)
        tastes_popover.connect("map", lambda *_args: self.add_entry.grab_focus())
        self.tastes_button = Gtk.MenuButton(
            child=tastes_content, popover=tastes_popover, has_frame=False, halign=Gtk.Align.START,
            tooltip_text=_("Your Soulseek “Likes”. They're the artists you share most, and the list updates by "
                           "itself when your folders change; add or remove whatever you want. What you remove "
                           "doesn't come back on its own."))
        self.tastes_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Tastes")])

        self._update_likes()

    def _create_call_to_action(self):
        """D-550: without tastes, Soulseek finds nobody like you: a box asks for a few, with the artists you
        share most as chips one click away. It goes away once you have tastes."""

        card = self.call_to_action = Gtk.Box(spacing=16, visible=False)
        add_css_class(card, "sd-discover-call")

        icon = Gtk.Image(icon_name="sd-heart-symbolic", pixel_size=24, valign=Gtk.Align.START)
        add_css_class(icon, "accent")
        card.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        title = Gtk.Label(label=_("Tell us what you like"), xalign=0)
        add_css_class(title, "sd-body-strong")
        texts.append(title)
        self.call_to_action_text = Gtk.Label(xalign=0, wrap=True, max_width_chars=30)
        add_css_class(self.call_to_action_text, "sd-t2")
        texts.append(self.call_to_action_text)
        self.call_to_action_chips = _create_wrap_box()
        self.call_to_action_chips.set_margin_top(4)
        texts.append(self.call_to_action_chips)
        card.append(texts)
        return card

    def _update_call_to_action(self, *_args):

        has_likes = bool(config.sections["interests"]["likes"])
        self.call_to_action.set_visible(not has_likes)

        if has_likes:
            return

        from pynicotine.gtkgui.sdprofile import get_own_top_artists  # pylint: disable=import-outside-toplevel

        while (child := self.call_to_action_chips.get_first_child()) is not None:
            self.call_to_action_chips.remove(child)

        # When the tags are still being read, this runs again when they are
        artists = [artist for artist, _count in get_own_top_artists(SEEDED_LIKES, self._update_call_to_action)]

        for artist in artists[:6]:
            button = with_icon(Gtk.Button(label=artist, tooltip_text=_("Add to your tastes")), "sd-add-symbolic")
            add_css_class(button, "sd-chip")
            button.connect("clicked", self.on_call_to_action_chip, artist)
            self.call_to_action_chips.append(button)

        self.call_to_action_chips.set_visible(bool(artists))
        self.call_to_action_text.set_text(
            _("Add 3 artists or genres and we'll find users with similar tastes. Some of the ones you share most:")
            if artists else _("Add 3 artists or genres and we'll find users with similar tastes."))

    def on_call_to_action_chip(self, button, artist):

        button.set_sensitive(False)
        self.add_like(artist)
        self.on_refresh()

    def _create_body(self):

        body = Gtk.Box(spacing=12, vexpand=True, margin_start=12, margin_end=12, margin_bottom=12)
        self.content.append(body)

        # Left: similar people
        # D-690: 360 px, as the side boxes of Following (D-633), so the title, your tastes and «Look again» fit
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=LEFT_WIDTH, hexpand=False)
        add_css_class(left, "sd-card")
        # D-550: the title says what the list really has; the long explanation is its tooltip (D-690: the ⓘ
        # beside it left no room for the button of your tastes)
        # Coherència 17-12 (2): the 48 px header of every box (D-625) with only the title and «Look again»; where your
        # tastes come from goes under its line, as the field under the rows of Shared folders
        header, self.people_title = sdlayout.card_header(left, _("People with similar tastes"))
        self.people_title.set_tooltip_text(
            _("You don't need to follow anyone: click someone to see what they have. When you pick "
              "someone, we ask for their list and compare it with yours, just like when you browse "
              "their folders."))
        sdlayout.full_text_when_cut(self.people_title)
        self.refresh_button.set_valign(Gtk.Align.CENTER)
        header.append(self.refresh_button)
        add_css_class(self.tastes_button, "sd-tastes-source")
        self.tastes_button.set_halign(Gtk.Align.START)
        tastes_source_row = Gtk.Box(margin_start=16, margin_end=16, margin_top=8, margin_bottom=8)  # D-830
        tastes_source_row.append(self.tastes_button)
        tastes_source_row.append(Gtk.Box(hexpand=True))

        # D-851: the same country picker as the filters of Search, as a chip: only the people of these countries
        from pynicotine.gtkgui.widgets.sdcountrypicker import CountryPicker  # pylint: disable=import-outside-toplevel
        self.country_picker = CountryPicker(self.on_countries_picked, get_counts=self._get_people_countries,
                                            chip=True)
        self.country_picker.set_codes(config.sections["souldigger"]["discover_countries"])
        tastes_source_row.append(self.country_picker.widget)
        left.append(tastes_source_row)
        left.append(self.tastes_area)
        left.append(Gtk.Separator())

        self.people_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        add_css_class(self.people_list, "sd-discover-people")
        self.people_list.connect("row-selected", self.on_person_selected)
        self.people_empty = self._create_empty_state("sd-users-symbolic", "", "")
        self.people_list.set_placeholder(self.people_empty)
        scrolled = Gtk.ScrolledWindow(child=self.people_list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.people_scrolled = scrolled
        left.append(scrolled)
        body.append(left)

        # Right: the chosen person
        # D-776: the head of the card beside a chat (D-771), short: their picture, name and buttons, their numbers
        # and the artists they share most (in colour the ones you have too: that's why they're here). What they
        # wrote, «Between you two», your stars and your note are in their whole profile, behind ⛶: here you came
        # to pick music, and the full card left room for 4 records on a 1366×768 screen
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        add_css_class(right, "sd-card")
        add_css_class(right, "sd-discover-person")
        # D-776: the card doesn't ask for its natural width, only its minimum, so the list of Social beside it
        # keeps one width (it went from 298 to 333 px switching to «You both have it»: the box shared out the room
        # by what each side would like)
        body.append(Gtk.ScrolledWindow(child=right, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                       vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=False,
                                       hexpand=True, vexpand=True))
        self.person_card = right

        from pynicotine.gtkgui.sdchatperson import PersonViews  # pylint: disable=import-outside-toplevel
        self.person_block = _PersonBlock(self, right)
        self.person_views = PersonViews(self.window, self.person_block)
        self.profile_holder = self.person_views.profile_holder
        self.profile_holder.set_vexpand(False)
        self.profile_holder.set_visible(False)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        content.append(self.profile_holder)

        # ⛶ in the top corner, as beside a chat: the person at full width
        open_button = Gtk.Button(icon_name="sd-full-screen-symbolic", halign=Gtk.Align.END, valign=Gtk.Align.START,
                                 margin_top=12, margin_end=12, tooltip_text=_("Open at full width"), visible=False)
        open_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Open at full width")])
        add_css_class(open_button, "flat")
        add_css_class(open_button, "sd-chat-person-open")
        open_button.connect("clicked", self.on_open_full)
        self.open_button = open_button

        overlay = Gtk.Overlay(child=content, hexpand=True, vexpand=True)
        overlay.add_overlay(open_button)
        right.append(overlay)
        right = content

        # D-776: 16 px from the card's edge and 12 under the profile, as the blocks of the profile above
        tabs = self.view_tabs = Gtk.Box(margin_start=16, margin_end=16, margin_top=12, halign=Gtk.Align.START)
        add_css_class(tabs, "sd-subtabs")
        add_css_class(tabs, "sd-selector-bar")
        self.view_buttons = {}
        group = None

        for view in ("only", "common"):
            content = Gtk.Box(spacing=4)
            label = Gtk.Label()
            count = Gtk.Label(valign=Gtk.Align.CENTER)
            add_css_class(count, "sd-subtab-count")
            content.append(label)
            content.append(count)
            button = Gtk.ToggleButton(child=content, group=group)
            add_css_class(button, "sd-view-tab")
            button.connect("toggled", self.on_view_toggled, view)
            tabs.append(button)
            self.view_buttons[view] = (button, label, count)
            group = group or button

        right.append(tabs)

        self.folder_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(self.folder_list, "sd-discover-folders")
        self.folders_empty = self._create_empty_state("sd-search-symbolic", "", "")
        self.folder_list.set_placeholder(self.folders_empty)
        scrolled = Gtk.ScrolledWindow(child=self.folder_list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      margin_top=8)
        right.append(self._watch_folder_width(scrolled))

        self.view_buttons["only"][0].set_active(True)
        self._show_person(None)

    @staticmethod
    def _create_empty_state(icon_name, _title_text, _text):
        # D-404: the same empty, waiting and error screens as the rest of the program
        state = StateView(icon_name)
        state.widget.sd_state = state
        return state.widget

    @staticmethod
    def _set_empty(box, title, text):
        box.sd_state.show_empty(title, text)

    @staticmethod
    def _set_waiting(box, title, text):
        box.sd_state.show_waiting(title, text)

    # Your tastes #

    def _update_likes(self):

        names = config.sections["souldigger"]["likes_names"]

        while (child := self.likes_box.get_first_child()) is not None:
            # A tooltip shown over a chip that goes away stayed in the corner of the window
            remove_button = child.get_last_child()

            if remove_button is not None:
                remove_button.set_has_tooltip(False)

            self.likes_box.remove(child)

        # Likes saved before the names were remembered: the spelling of the artists you share
        if any(item not in names for item in config.sections["interests"]["likes"]):
            from pynicotine.gtkgui.sdprofile import get_own_top_artists  # pylint: disable=import-outside-toplevel

            # When the tags are still being read, this runs again when they are
            for artist, _count in get_own_top_artists(SEEDED_LIKES * 20, self._update_likes):
                key = " ".join(artist.split()).lower()

                if key != artist and key in config.sections["interests"]["likes"]:
                    names[key] = " ".join(artist.split())

        # D-550: no «Your tastes:» row with nothing in it, and nothing to look for again without tastes
        has_likes = bool(config.sections["interests"]["likes"])
        self.tastes_label.set_visible(has_likes)
        self.tastes_hint.set_visible(has_likes)
        self.tastes_count.set_text(humanize(len(config.sections["interests"]["likes"])))
        self.tastes_count.set_visible(has_likes)
        self.tastes_source.set_text(_("Based on your collection") if has_likes else _("Tastes"))
        # Without tastes the box itself asks for some (D-550): nothing above the line of people otherwise
        self.tastes_area.set_visible(not has_likes)
        self.refresh_button.set_sensitive(has_likes)
        self.refresh_button.set_tooltip_text(
            _("Ask Soulseek again for people with your tastes") if has_likes
            else _("Add some tastes to be able to look"))

        if hasattr(self, "call_to_action"):
            self._update_call_to_action()

        for item in config.sections["interests"]["likes"]:
            chip = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER, halign=Gtk.Align.START)
            add_css_class(chip, "sd-chip")
            add_css_class(chip, "sd-chip-removable")  # 24 px high with air inside, as a Fluent token (13-12)
            # D-634: the ones that come by themselves from your folders carry a small folder, so it's clear you
            # don't have to type them; the ones you added have nothing
            if item in config.sections["souldigger"]["likes_auto"]:
                folder = Gtk.Image(icon_name="sd-folder-symbolic", pixel_size=12)
                add_css_class(folder, "sd-chip-origin")
                chip.append(folder)
                chip.set_tooltip_text(_("From your folders: it's one of the artists you share most"))
            else:
                chip.set_tooltip_text(_("Added by you"))

            # Not among your artists either: at least each word with a capital («chase & status»)
            chip.append(Gtk.Label(label=names.get(item) or _capitalize(item)))
            remove_button = Gtk.Button(icon_name="sd-caption-close-symbolic", tooltip_text=_("Remove"))
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-chip-remove")
            remove_button.connect("clicked", self.on_remove_like, item)
            chip.append(remove_button)
            self.likes_box.append(chip)

    @staticmethod
    def add_like(name):
        """Adds it to the likes, and remembers how it was written: the server only knows it in lower case."""

        name = " ".join(name.split())
        item = name.lower()

        if not item:
            return

        if name != item:
            config.sections["souldigger"]["likes_names"][item] = name

        if item in config.sections["souldigger"]["likes_removed"]:
            # Added again by hand: it's yours again
            config.sections["souldigger"]["likes_removed"].remove(item)

        core.interests.add_thing_i_like(name)

    def on_add_like(self, *_args):

        item = self.add_entry.get_text().strip()

        if not item:
            return

        self.add_entry.set_text("")
        self.add_like(item)
        self.on_refresh()

    @staticmethod
    def on_remove_like(button, item):
        button.set_has_tooltip(False)
        settings = config.sections["souldigger"]
        settings["likes_names"].pop(item, None)

        if item in settings["likes_auto"]:
            # D-608: one of your artists that you don't want among your tastes: it doesn't come back by itself
            settings["likes_auto"].remove(item)

        if item not in settings["likes_removed"]:
            settings["likes_removed"].append(item)

        GLib.idle_add(core.interests.remove_thing_i_like, item)

    def seed_likes(self, *_args):
        """D-350, D-608: the artists you share most are your «Likes» by themselves, and follow your shares. The
        ones you add by hand stay; the ones you remove don't come back by themselves."""

        from pynicotine.gtkgui.sdprofile import get_own_top_artists  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofile import own_artists_pending  # pylint: disable=import-outside-toplevel

        top_artists = get_own_top_artists(SEEDED_LIKES, self.seed_likes)

        if own_artists_pending() or not top_artists:
            # Called again when the tags have been read; with nothing shared (or not scanned yet), nothing changes
            return

        settings = config.sections["souldigger"]
        before = (settings["likes_auto_migrated"], list(settings["likes_auto"]), list(settings["likes_removed"]))

        if not settings["likes_auto_migrated"]:
            # Before D-608, «likes_seeded» said what had been offered once, also what was gone without anyone
            # knowing why: only what is still in your likes counts as having come by itself
            likes = config.sections["interests"]["likes"]
            settings["likes_auto"] = [key for key in settings["likes_seeded"] if key in likes]
            settings["likes_auto_migrated"] = True

        to_add, to_remove, settings["likes_auto"], settings["likes_removed"] = plan_auto_likes(
            [artist for artist, _count in top_artists], config.sections["interests"]["likes"],
            settings["likes_auto"], settings["likes_removed"])

        for item in to_remove:
            settings["likes_names"].pop(item, None)
            core.interests.remove_thing_i_like(item)

        for artist in to_add:
            self.add_like(artist)

        if to_add or to_remove or before != (
                settings["likes_auto_migrated"], settings["likes_auto"], settings["likes_removed"]):
            # Only when something changed: it was written every time Discover was shown (21-12)
            config.write_configuration()

        if to_add or to_remove:
            self.on_refresh()

        self.own_library = None

    def on_likes_changed(self, *_args):
        self._update_likes()

    # Similar people #

    def on_map(self, *_args):

        # Your artists follow your shares (D-608); checked right after the first frame, not before it (21-12)
        after_first_frame(self.container, self.seed_likes)

        if not self.similar_users:
            self.on_refresh()

        self._update_people_empty()

        if self.selected_username is not None:
            # D-776: the profile view is one: a chat or Social may have taken it while you were away
            self.person_views.take_profile(self.selected_username)

        first_row = self.people_list.get_row_at_index(0)

        if self.selected_username is not None and self.people_list.get_selected_row() is None:
            self._show_person(None)

        if first_row is not None and (self.selected_username is None or not self._picked_by_you):
            self._select_by_itself(first_row)

        # Recorregut 16-12 (6): the one you opened is always in sight in the list, also when the list was
        # sorted again while you were away (someone who downloads from you can end up far down)
        self._scroll_tries = 0
        GLib.idle_add(self._scroll_to_selected)

    def _select_by_itself(self, row):

        self._picking_by_itself = True
        self.people_list.select_row(row)
        self._picking_by_itself = False

        if self.selected_username != row.sd_username:
            # Already selected in the list, but someone else on the right
            self._show_person(row.sd_username)

    def _scroll_to_selected(self):

        row = self.people_list.get_selected_row()

        if row is None or not self.people_scrolled.get_mapped():
            return False

        found, bounds = row.compute_bounds(self.people_list)
        adjustment = self.people_scrolled.get_vadjustment()

        if not found or adjustment.get_page_size() <= 0:
            # Recorregut dd554e3 (6): right after entering, the list isn't laid out yet and this gave up
            self._scroll_tries = getattr(self, "_scroll_tries", 0) + 1

            if self._scroll_tries < 10:
                GLib.timeout_add(100, self._scroll_to_selected)

            return False

        top = bounds.get_y()
        bottom = top + bounds.get_height()

        if top < adjustment.get_value() or bottom > adjustment.get_value() + adjustment.get_page_size():
            adjustment.set_value(max(top - bounds.get_height(), 0))

        return False

    def on_server_login(self, msg):

        if msg.success:
            # D-608: your tastes follow your shares even if you never open Discover
            self.seed_likes()

        if msg.success and self.container.get_mapped():
            self.on_refresh()

    def on_server_disconnect(self, *_args):
        self._stop_searching()

    def on_refresh(self, *_args):

        self._load_downloaders()

        if core.users.login_status == UserStatus.OFFLINE:
            self._merge_people()
            return

        self._nobody_found = False
        self._start_searching()
        core.interests.request_similar_users()

        if config.sections["interests"]["likes"]:
            # The server often answers SimilarUsers with nobody, or not at all: then each like is asked on its own
            self._restart_wait(6, self._ask_each_like)

        self._merge_people()

    def _restart_wait(self, seconds, callback):

        if self._wait_timer_id is not None:
            GLib.source_remove(self._wait_timer_id)

        self._wait_timer_id = GLib.timeout_add_seconds(seconds, callback) if callback else None

    def _ask_each_like(self):

        self._wait_timer_id = None
        self._item_counts = {}
        self._item_likes = {}

        for item in config.sections["interests"]["likes"][:10]:
            core.interests.request_item_similar_users(item)

        self._restart_wait(10, self._on_nobody_found)
        return False

    def _on_nobody_found(self):

        self._wait_timer_id = None

        if not self.similar_users and not self._hidden_searches and not self._likes_to_search:
            self._nobody_found = True
            self._update_people_empty()

        return False

    def on_item_similar_users(self, msg):

        if msg.item not in config.sections["interests"]["likes"]:
            return

        for user in msg.users:
            if user.username != core.users.login_username:
                self._item_counts[user.username] = self._item_counts.get(user.username, 0) + 1
                items = self._item_likes.setdefault(user.username, [])

                if msg.item not in items:
                    items.append(msg.item)

        self._merge_people()

    # Who downloads from you, and who shares your artists (D-379) #

    def _load_downloaders(self):

        from pynicotine.gtkgui.sdprofile import DONE_RESULTS  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofile import _get_database  # pylint: disable=import-outside-toplevel

        database = _get_database()
        counts = {}

        for row in database.get_history("up") if database is not None else []:
            if row["result"] in DONE_RESULTS:
                counts[row["username"]] = counts.get(row["username"], 0) + 1

        self.downloaders = dict(sorted(counts.items(), key=lambda item: -item[1])[:TOP_DOWNLOADERS])

    def _start_searching(self):

        self._stop_searching()
        self.artist_matches = {}
        self._likes_to_search = self._pick_artists()
        self._search_next_like()
        self._search_timer_id = GLib.timeout_add_seconds(SEARCH_INTERVAL, self._search_next_like)

    def _pick_artists(self):
        """D-844: a few artists from your whole collection each time, rarer ones first, and not the ones of
        the last rounds; your likes (public) don't change."""

        from pynicotine.gtkgui.sdprofile import get_own_top_artists  # pylint: disable=import-outside-toplevel

        settings = config.sections["souldigger"]
        names = settings["likes_names"]
        likes = [names.get(like) or _capitalize(like) for like in config.sections["interests"]["likes"]]
        own_artists = [artist for artist, _count in get_own_top_artists(SEARCH_POOL)]
        picked = pick_searched_artists(own_artists, likes, settings["discover_artist_hits"],
                                       settings["discover_recent"], random.Random())

        for name in picked:
            self._searched_names[like_key(name)] = name

        settings["discover_recent"] = remember_searched(settings["discover_recent"], picked)
        return [like_key(name) for name in picked][:SEARCHED_LIKES]

    def _remember_hits(self, token):
        """How many people answered an artist: the next time, the rarer ones are searched more (D-844)."""

        like = self._hidden_searches.get(token)

        if like is None:
            return

        hits = config.sections["souldigger"]["discover_artist_hits"]
        hits.pop(like, None)
        hits[like] = len(self._search_users.get(token, ()))

        while len(hits) > 500:
            hits.pop(next(iter(hits)))

    def _stop_searching(self):

        if self._search_timer_id is not None:
            GLib.source_remove(self._search_timer_id)
            self._search_timer_id = None

        for token in self._hidden_searches:
            self._remember_hits(token)
            core.search.remove_hidden_search(token)

        self._hidden_searches.clear()
        self._search_users.clear()
        self._likes_to_search.clear()

    def _search_next_like(self):

        if not self._likes_to_search:
            self._search_timer_id = None
            return False

        like = self._likes_to_search.pop(0)
        token = core.search.do_hidden_search(like)

        if token is not None:
            self._hidden_searches[token] = like
            GLib.timeout_add_seconds(SEARCH_LIFETIME, self._end_search, token)

        return True

    def _end_search(self, token):

        self._remember_hits(token)
        self._search_users.pop(token, None)

        if self._hidden_searches.pop(token, None) is not None:
            core.search.remove_hidden_search(token)

        if not self._hidden_searches and not self._likes_to_search and not self.similar_users:
            self._nobody_found = True
            self._update_people_empty()

        return False

    def on_hidden_search_response(self, msg):

        like = self._hidden_searches.get(msg.token)
        username = msg.username

        if like is None or username == core.users.login_username:
            return

        users = self._search_users.setdefault(msg.token, set())
        users.add(username)

        num_files = len(msg.public_files) + len(msg.private_files)
        matches = self.artist_matches.setdefault(username, {})
        matches[like] = matches.get(like, 0) + num_files

        if len(users) >= MAX_USERS_PER_SEARCH:
            # Enough: the network stops reading more answers to it
            self._remember_hits(msg.token)
            self._hidden_searches.pop(msg.token, None)
            self._search_users.pop(msg.token, None)
            core.search.remove_hidden_search(msg.token)

        # The list is redone at most every 2 s, not at each of the hundreds of answers
        if self._merge_timer_id is None:
            self._merge_timer_id = GLib.timeout_add(2000, self._on_merge_timer)

    def _count_users(self, like):
        return sum(1 for matches in self.artist_matches.values() if like in matches)

    def _on_merge_timer(self):

        self._merge_timer_id = None
        self._merge_people()
        return False

    def _merge_people(self):
        """Everyone found, best first: each of your artists they share counts most, then how much they download
        from you, then what the server said."""

        scores = {}

        for username, count in self._item_counts.items():
            scores[username] = count

        for username, matches in self.artist_matches.items():
            scores[username] = scores.get(username, 0) + len(matches) * 10

        for username, count in self.downloaders.items():
            scores[username] = scores.get(username, 0) + min(count, 9)

        scores.pop(core.users.login_username, None)
        ranked = sorted(scores.items(), key=lambda item: -item[1])

        # Those who download from you always keep their place, however many share your artists
        kept = [item for item in ranked if item[0] in self.downloaders]
        others = [item for item in ranked if item[0] not in self.downloaders][:max(MAX_PEOPLE - len(kept), 0)]
        self.similar_users = sorted(kept + others, key=lambda item: -item[1])

        if self.similar_users:
            self._nobody_found = False

        self._fill_people()

    def _update_people_empty(self):

        if config.sections["souldigger"]["discover_countries"] and self.similar_users:
            # D-851: the chip «Country» left nobody: say so, not «Looking for people…»
            self._set_empty(self.people_empty, _("Nobody from these countries"),
                            _("Nobody found is from these countries, or we don't know their country yet. "
                              "Pick other countries, or clear the chip."))

        elif core.users.login_status == UserStatus.OFFLINE:
            self._set_empty(self.people_empty, _("You're not connected"),
                            _("When you're connected, you'll see people with tastes like yours here."))

        elif not config.sections["interests"]["likes"]:
            self._set_empty(self.people_empty, _("Tell us what you like"),
                            _("Add a few artists or genres above. Soulseek finds people who like the same."))
        elif self._nobody_found:
            self._set_empty(self.people_empty, _("Nobody found yet"),
                            _("Nobody shares your artists right now, and nobody has downloaded from you yet. "
                              "Add more artists, or try again later."))
        else:
            self._set_waiting(self.people_empty, _("Looking for people…"),
                              _("Searching for people who share your artists, one artist at a time. "
                                "The first ones show up in a few seconds."))

    def on_similar_users(self, msg):

        users = [user.username for user in msg.users if user.username != core.users.login_username]

        if not users:
            if self._wait_timer_id is not None and not self._item_counts:
                self._restart_wait(0, None)
                self._ask_each_like()
            return

        for username in users:
            self._item_counts[username] = self._item_counts.get(username, 0) + 1

        self._restart_wait(0, None)
        self._merge_people()

    def on_countries_picked(self, codes):
        config.sections["souldigger"]["discover_countries"] = codes
        self._fill_people()

    def _get_people_countries(self):
        """How many of the people found are from each country (the ones we know: D-837)."""

        from pynicotine.gtkgui.sdprofile import get_user_country  # pylint: disable=import-outside-toplevel

        counts = {}

        for username, _rating in self.similar_users:
            code = (get_user_country(username) or "").upper()

            if code:
                counts[code] = counts.get(code, 0) + 1

        return counts

    def _is_in_countries(self, username):

        codes = config.sections["souldigger"]["discover_countries"]

        if not codes:
            return True

        from pynicotine.gtkgui.sdprofile import get_user_country  # pylint: disable=import-outside-toplevel
        return (get_user_country(username) or "").upper() in codes

    def _fill_people(self):

        selected = self.selected_username
        self._filling_people = True

        while (row := self.people_list.get_row_at_index(0)) is not None:
            self.people_list.remove(row)

        people = sorted((user for user in self.similar_users if self._is_in_countries(user[0])), key=lambda user: (
            -len(self.comparisons.get(user[0], {}).get("common_artists", ())), -user[1]))

        if not people and self.similar_users:
            self._update_people_empty()

        # D-550: without tastes, the list only has who downloads from you: the title says so
        only_downloaders = bool(people) and all(
            username in self.downloaders and not self.artist_matches.get(username)
            and not self.comparisons.get(username, {}).get("common_artists")
            and username not in self._item_counts for username, _rating in people)
        self.people_title.set_text(_("They download music from you") if only_downloaders
                                   else _("People with similar tastes"))

        for username, _rating in people:
            row = Gtk.ListBoxRow()
            row.sd_username = username
            add_person_menu(row, self.window.application, lambda username=username: username)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_start=12, margin_end=12,
                          margin_top=8, margin_bottom=8)
            top = Gtk.Box(spacing=6)
            name = Gtk.Label(label=username, xalign=0, ellipsize=Pango.EllipsizeMode.END)
            add_css_class(name, "sd-person-name")
            top.append(name)
            # D-792 (repàs 70331ee): a red ⊘ after the name of someone you banned, as in Following and the
            # conversations (the same piece)
            # pylint: disable-next=import-outside-toplevel
            from pynicotine.gtkgui.sdusers import banned_mark, update_banned_mark
            row.sd_ban_icon = banned_mark(name)
            update_banned_mark(row.sd_ban_icon, username)

            if username in core.users.souldigger_users:
                top.append(Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah")))

            comparison = self.comparisons.get(username)
            # D-776 (coherence 23): no coloured badge on the row. «14 artists in common» came only for the people
            # whose list you'd opened (the one you picked), and the other rows said nothing; the grey line under
            # the name says why each one is here, as the last message under a conversation
            matches = self.artist_matches.get(username)
            item_likes = self._item_likes.get(username)
            num_downloads = self.downloaders.get(username, 0)
            names = config.sections["souldigger"]["likes_names"]

            if comparison is not None and comparison["common_artists"]:
                reason = _("You both have %s") % ", ".join(comparison["common_artists"][:4])

            elif matches:
                # «Parov Stelar» as on the chips, not «parov stelar» (PC review T7). D-844: the rarest first
                # (fewest people share it this round), so the rows don't all say the same artist
                rare_first = sorted(matches, key=lambda like: self._count_users(like))
                reason = _("Shares %s") % ", ".join(
                    names.get(like) or self._searched_names.get(like) or _capitalize(like)
                    for like in rare_first[:3])

            elif item_likes:
                # D-690: Soulseek said which of your likes they share: say it, not just «By “Likes”»
                liked = [names.get(item) or _capitalize(item) for item in item_likes]
                reason = _("Also likes: %s") % ", ".join(liked[:4])

            elif num_downloads:
                reason = ngettext("Has downloaded %s file from you", "Has downloaded %s files from you",
                                  num_downloads) % humanize(num_downloads)
            else:
                # D-794 (1): the server only says they're alike, and their artists come once you open their
                # list. «Likes some of the same things as you» was the same on almost every row and said
                # nothing: what we know (the files they share, as in Following) tells them apart
                reason = self._get_shares_text(username) or _("Likes some of the same things as you")
                row.sd_reason_is_fallback = True

            box.append(top)
            reason_label = Gtk.Label(label=reason, xalign=0, ellipsize=Pango.EllipsizeMode.END)
            add_css_class(reason_label, "sd-t2")
            box.append(reason_label)
            row.sd_reason_label = reason_label

            # D-550: the avatar of the chat, with their status when we know it
            box.set_margin_start(0)
            box.set_hexpand(True)
            row_content = Gtk.Box(spacing=10, margin_start=12)
            avatar = PersonAvatar(username, size="small", status=core.users.statuses.get(username)).widget
            avatar.set_valign(Gtk.Align.CENTER)
            row_content.append(avatar)
            row_content.append(box)
            row.set_child(row_content)
            self.people_list.append(row)

            if username == selected:
                self.people_list.select_row(row)

        self._filling_people = False
        self._update_people_empty()
        self._request_missing_stats()

        if self.selected_username is None:
            # The box on the right says «Pick someone» only when there's someone to pick (D-789)
            self._fill_folders()

        if self.selected_username is not None and self.people_list.get_selected_row() is None:
            # PC test of f3f69df: someone stayed open on the right who was no longer in the list (a new search
            # of people found others). The right side always shows someone of the list, or nobody
            self._show_person(None)

        # D-550: the first one opens by itself on the right, so the page is never half empty
        if self.selected_username is None and people and self.container.get_mapped():
            self._select_by_itself(self.people_list.get_row_at_index(0))

    def _get_shares_text(self, username):
        """«They share 3,100 files», the grey line of Following (D-794), or None while we don't know it."""

        from pynicotine import sdbrowsecache  # pylint: disable=import-outside-toplevel
        browsed_user = core.userbrowse.users.get(username)
        watched_user = core.users.watched.get(username)
        num_files = (self._num_files.get(username)
                     or (browsed_user.num_files if browsed_user is not None else 0)
                     or (watched_user.stats.num_files if watched_user is not None else 0)
                     or sdbrowsecache.get_saved_num_files(username))

        if not num_files:
            return None

        return ngettext("They share %(num)s file", "They share %(num)s files", num_files) % {
            "num": humanize(num_files)}

    def _request_missing_stats(self):
        """Ask the server, once, how many files the first people of the list share, so their grey line can
        say it instead of the same sentence on every row (D-794). One small message per person, as Soulseek
        does for the people in a room; at most 50."""

        if core.users.login_status == UserStatus.OFFLINE:
            return

        row = self.people_list.get_row_at_index(0)
        num_asked = 0

        while row is not None and num_asked < 50:
            username = getattr(row, "sd_username", None)

            if username is None:
                # Not a person's row (the list can hold other widgets)
                row = row.get_next_sibling()
                continue

            if getattr(row, "sd_reason_is_fallback", False) and username not in self._num_files:
                self._num_files[username] = 0  # asked: not again
                core.users.request_user_stats(username)

            num_asked += 1
            row = row.get_next_sibling()

    def on_user_stats(self, msg):
        """The files someone shares arrive after their row: the grey line says it then (D-794)."""

        row = self.people_list.get_row_at_index(0)

        while row is not None:
            if getattr(row, "sd_username", None) == msg.username and getattr(row, "sd_reason_is_fallback", False):
                if msg.stats is not None and msg.stats.num_files:
                    self._num_files[msg.username] = msg.stats.num_files

                text = self._get_shares_text(msg.username)

                if text:
                    row.sd_reason_label.set_text(text)
                break

            row = row.get_next_sibling()

    def on_ban_changed(self, *_args):

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel
        row = self.people_list.get_row_at_index(0)

        while row is not None:
            if getattr(row, "sd_ban_icon", None) is not None:
                update_banned_mark(row.sd_ban_icon, row.sd_username)

            row = row.get_next_sibling()

    def on_person_selected(self, _list_box, row):

        if row is None or self._filling_people:
            return

        self._picked_by_you = not self._picking_by_itself
        self._show_person(row.sd_username)

    # Their library #

    def _show_person(self, username):

        self.selected_username = username
        has_person = username is not None
        self.open_button.set_visible(has_person)
        self.profile_holder.set_visible(has_person)

        # «Records you don't have | You both have it» only once there is something to compare
        self.view_tabs.set_visible(False)

        if not has_person:
            # The standard empty screen, nothing on top (PC review V5)
            self._fill_folders()
            return

        # D-776: their short profile on top, the same view as beside a chat (it asks for their profile, as there)
        self.person_views.take_profile(username)

        if username not in self.libraries and username not in self.requested:
            self.requested.add(username)
            core.userbrowse.request_user_shares(username)
            self._start_list_timer(username)

        self._fill_folders()

    LIST_TIMEOUT = 60  # seconds: «A long list can take a minute»

    def _start_list_timer(self, username):
        """PC test of f3f69df: «Asking for X's list…» stayed on when X never answered. After a minute it says
        that they can't be reached, with «Try again»; if the list still comes later, it shows."""

        self._stop_list_timer(username)
        self._list_timers[username] = GLib.timeout_add_seconds(
            self.LIST_TIMEOUT, self._on_list_timeout, username)

    def _stop_list_timer(self, username):

        timer_id = self._list_timers.pop(username, None)

        if timer_id is not None:
            GLib.source_remove(timer_id)

    def _on_list_timeout(self, username):

        self._list_timers.pop(username, None)

        if username in self.requested and username not in self.libraries:
            self.libraries[username] = None
            self._failed_offline[username] = False

            if username == self.selected_username:
                self._fill_folders()

        return False

    def _retry_person(self, username):

        self.libraries.pop(username, None)
        self.comparisons.pop(username, None)
        self.requested.discard(username)
        self._show_person(username)

    def on_shared_file_list(self, msg):

        username = msg.username

        if username not in self.requested:
            return

        self._stop_list_timer(username)

        self.libraries[username] = {
            "public": list(msg.public_folders),
            "private": list(getattr(msg, "private_folders", []) or [])
        }
        self.comparisons[username] = self._compare(username)
        self._fill_people()

        if username == self.selected_username:
            # D-776: their artists on top come from this list
            self.person_views.take_profile(username)
            self._fill_folders()

    def on_shared_file_list_failed(self, username, is_offline=False, **_kwargs):

        if username not in self.requested:
            return

        self._stop_list_timer(username)
        self.requested.discard(username)
        self.libraries[username] = None
        self._failed_offline[username] = bool(is_offline)

        if username == self.selected_username:
            self._fill_folders()

    def _compare(self, username):

        if self.own_library is None:
            self.own_library = _get_own_library()

        own_artists, own_albums = self.own_library
        likes = {_normalize(item) for item in config.sections["interests"]["likes"]}
        library = self.libraries.get(username) or {}
        only = []
        common = []
        common_artists = {}

        for is_locked, folders in ((False, library.get("public", ())), (True, library.get("private", ()))):
            for folder_path, files in folders:
                audio_files = [file_data for file_data in files
                               if file_data.path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS]

                if not audio_files:
                    continue

                artist, album = _artist_and_album(folder_path)
                artist_key = _normalize(artist) if artist else None
                album_key = _normalize(album)
                album_name_key = _normalize(album.partition(" - ")[2] or album)
                item = {"folder": folder_path, "files": files, "audio_files": audio_files, "artist": artist,
                        "album": album, "locked": is_locked}

                # D-690: «you have it» as in Search and Browse (title and length, also what you downloaded),
                # not only a folder with the same name among your shares
                if album_key in own_albums or album_name_key in own_albums or self._is_owned(audio_files):
                    common.append(item)

                    if artist:
                        common_artists.setdefault(artist_key, artist)
                    continue

                if artist_key and artist_key in likes:
                    item["reason"] = _("You like %s") % artist
                    item["order"] = 0
                elif artist_key and artist_key in own_artists:
                    item["reason"] = _("By %s, an artist you also share") % artist
                    item["order"] = 1
                    common_artists.setdefault(artist_key, artist)
                else:
                    item["reason"] = None
                    item["order"] = 2

                only.append(item)

        only.sort(key=lambda item: (item["order"], item["album"].casefold()))
        common.sort(key=lambda item: item["album"].casefold())

        return {"only": only, "common": common, "common_artists": list(common_artists.values())}

    @staticmethod
    def _is_owned(audio_files):
        """Every song of the record is yours, as Browse says «you have it» on a folder (D-061)."""

        if core.ownedfiles is None:
            return False

        return all(core.ownedfiles.check(file_data.path.rpartition("\\")[2], file_data.size,
                                         file_data.attributes) == OWNED for file_data in audio_files)

    def _fill_folders(self):

        while (row := self.folder_list.get_row_at_index(0)) is not None:
            self.folder_list.remove(row)

        username = self.selected_username

        # D-789 (repàs 70331ee): when the list on the left says why it's empty (looking for people, nobody found,
        # not connected), this box says nothing more, as Following and Rooms
        self.folders_empty.set_visible(username is not None or self.people_list.get_row_at_index(0) is not None)

        if username is None:
            self._set_empty(self.folders_empty, _("Pick someone on the left"),
                            _("You'll see what they have that you don't, and what you have in common."))
            return

        if username not in self.libraries:
            # D-596: a list is coming, so the grey rows of Navega and Search, and the title says it once
            self.folders_empty.sd_state.show_waiting(_("Asking for %s's list…") % username,
                                                     _("A long list can take a minute."), skeleton=True)
            return

        comparison = self.comparisons.get(username)

        if comparison is None:
            # D-596: the same words as their Folders and «Why isn't it downloading?» (D-556)
            from pynicotine.gtkgui.sdstatus import describe_unreachable  # pylint: disable=import-outside-toplevel

            title, text = describe_unreachable(username, self._failed_offline.get(username, False))
            self.folders_empty.sd_state.show_error(title, text, retry_callback=lambda: self._retry_person(username))
            return

        self.view_tabs.set_visible(True)

        for view, (_button, label, count) in self.view_buttons.items():
            # Recorregut dd554e3 (new 4): «You both have it 29» counts records. D-776: «Records you don't have»
            # (it was «Only X has it»: their name is already on top, and it's what you look for here)
            label.set_text(_("Records you don't have") if view == "only" else _("You both have it"))
            count.set_text(humanize(len(comparison[view])))

        items = comparison[self.view]

        # PC test of f3f69df: «AFRO HOUSE» ten times in a row, folders of the same name in different places.
        # When a name repeats, its row also says where it is
        names = [_normalize(self._get_record_name(item)) for item in items]
        self._repeated_names = {name for name in names if names.count(name) > 1}

        if not items:
            if self.view == "only":
                self._set_empty(self.folders_empty, _("Nothing new"), _("You already have all their records."))
            else:
                self._set_empty(self.folders_empty, _("Nothing in common"),
                                _("You don't have any of the same records."))

        if self.view == "common":
            for item in items[:MAX_FOLDERS]:
                self.folder_list.append(self._create_folder_row(username, item))
            return

        # D-690: grouped by why we show them, with a header you can fold, instead of «Why:» on every row
        shown = 0

        # D-776: the groups are records, so they say «by»: «Artists you also share» listed records
        for order, group_title in ((0, _("By artists you like")), (1, _("By artists you also have")),
                                   (2, _("By artists new to you"))):
            group = [item for item in items if item["order"] == order]

            if not group:
                continue

            self.folder_list.append(self._create_group_row(order, group_title, len(group)))

            if order in self._collapsed_groups:
                continue

            for item in group[:max(MAX_FOLDERS - shown, 0)]:
                self.folder_list.append(self._create_folder_row(username, item))
                shown += 1

    def on_view_toggled(self, button, view):

        if not button.get_active():
            return

        self.view = view
        self._fill_folders()

    # The chosen person #

    def on_open_full(self, *_args):
        """D-776: ⛶, the person at full width, as a row of «Opened» (as beside a chat, D-748)."""

        if self.selected_username:
            self.window.userbrowse.sd_open_person(self.selected_username, subpage="profile")

    def refresh_own_library(self):
        """Your shares changed: compare again next time."""

        self.own_library = None
        self.comparisons = {username: self._compare(username) for username, library in self.libraries.items()
                            if library is not None}
        GLib.idle_add(self._fill_people)
