# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Users like you, opened from Following: people with similar tastes ("discover" in the code, its first name).

They come from three places:
- Background searches of your artists: who shares them, added up from one round to the next.
- Soulseek's "Likes" list: the server's similar users, for everyone.
- Their library: when you pick someone, we ask for their list (without opening a Browse tab) and compare it with
yours: what only they have, and what you have in common.

Nothing is sent anywhere else. Which of your artists each person shares is kept on this computer (sdsimilar)."""

import os
import random
import threading
import time

from collections import Counter

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui import sdpersoncard
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.filechooser import FolderChooser
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.popupmenu import popup_actions
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdidle import on_every_frame
from pynicotine.gtkgui.widgets.sdidle import on_new_width
from pynicotine.sddates import format_time_ago
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.sdrecordlist import FolderEntry
from pynicotine.gtkgui.sdrecordlist import RecordList
from pynicotine.gtkgui.sdrecordlist import WidgetEntry
from pynicotine.gtkgui.widgets.sdfade import fade_in
from pynicotine.gtkgui.widgets.sdkeyboard import FlowRow
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.gtkgui.widgets.sdnote import show_access_note
from pynicotine.gtkgui.widgets.sdnote import show_download_note
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import FLYOUT_GAP
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.i18n import elide_before_name
from pynicotine.sdcollection import DISC_FOLDER_PATTERN
from pynicotine.sdgc import let_others_go
from pynicotine.sdgc import pause_garbage_collection
from pynicotine.sdowned import OWNED
from pynicotine.sdsimilar import get_artist_pattern
from pynicotine.sdsimilar import get_match_strength
from pynicotine.sdsimilar import POINTS_PER_STEP
from pynicotine.sdsimilar import SimilarPeople
from pynicotine.sdsimilar import split_joint_artists
from pynicotine.sdsongs import count_songs
from pynicotine.sdowned import is_lossless
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsources import count_own_records
from pynicotine.sdsources import get_record_key
from pynicotine.sdsources import group_copies
from pynicotine.sdsources import quality_rank
from pynicotine.sdtastes import artist_from_folder_name
from pynicotine.sdtastes import guess_folder_artists
from pynicotine.sdtastes import guess_library_artists
from pynicotine.sdtastes import is_artist_name
from pynicotine.sdtastes import like_key
from pynicotine.sdtastes import mix_by_artist
from pynicotine.sdtastes import pick_searched_artists
from pynicotine.sdtastes import plan_auto_likes
from pynicotine.sdtastes import remember_searched
from pynicotine.sdtastes import SEARCHED_ARTISTS
from pynicotine.shares import LOCKED_FOLDER_SUFFIX
from pynicotine.slskmessages import GetUserStatus
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize

AUDIO_EXTENSIONS = {"mp3", "flac", "ogg", "oga", "opus", "m4a", "aac", "wav", "aif", "aiff", "wma", "ape", "wv", "mpc"}

LEFT_WIDTH = 360  # px at 100 %: the box of people
# Below this card width (px at 100 %) the format and the size go under the name, so the name keeps the row
FOLDER_ROWS_TWO_LINES_BELOW = 720
PERSON_MIN_WIDTH = 368  # px at 100 %: the card of the person, with only the icons of the buttons
# Narrower than this (px at 100 %), who they are goes in the header, so the albums and the songs have all the height
PERSON_COLUMN_FROM = 1320
HEAD_ICONS_BELOW = 560  # px at 100 %: the buttons of the person keep only their icon
SEEDED_LIKES = 10
# Who downloads most from you, and who shares your artists (background searches, one at a time)
TOP_DOWNLOADERS = 15
SEARCH_INTERVAL = 45     # seconds between two background searches
# The first ones go one after the other, or for the first minute every row would name the same artist
FIRST_SEARCHES = 3
FIRST_SEARCH_INTERVAL = 4
SEARCH_LIFETIME = 60     # seconds a background search keeps collecting answers
# A popular artist brings thousands of answers in a minute: once there are enough people, the search stops
MAX_USERS_PER_SEARCH = 1000  # enough to tell a famous artist; stopping sooner would make them all look as rare
MAX_ASKED_PEOPLE = 50  # people of earlier rounds we ask the server about in each one: only the connected ones show
MAX_PEOPLE = 50
MANY_FOLDERS = 3000  # a list with more is compared in a thread: some have half a million files
MAX_KEPT_FILES = 1500000  # in all the lists kept, about 1 GB of memory: past it, the ones seen longest ago go
PEOPLE_PER_ARTIST = 8  # rows that name the same artist, while there are artists left to search
ROUND_LIFETIME = 3600  # seconds: coming back to Discover after this long looks with other artists of yours
STATUS_WAIT = 3  # seconds waiting to know who's connected, before opening someone anyway


def _normalize(name):
    return " ".join(name.casefold().replace("_", " ").split())


def _split(folder_path):
    return [part for part in folder_path.replace("/", "\\").split("\\") if part and not part.endswith(":")]


def artist_and_album(folder_path, artists=None):
    """artists: {folder: artist or None}, worked out from the whole list (sdtastes.guess_library_artists): there, a
    folder with everything they have ("MP3 Muziek") isn't an artist. Without it, only the names of this path count."""

    parts = _split(folder_path)

    if not parts:
        return None, ""

    album = parts[-1]
    parents = parts[:-1]

    if len(parents) > (2 if parents and parents[0].startswith("@@") else 1) and DISC_FOLDER_PATTERN.match(album):
        # "The Wall · CD1": "CD1" alone says nothing. The folder they share ("music") isn't the name of a record
        album = f"{parents[-1]} · {album}"
        parents = parents[:-1]

    if artists is not None:
        return artists.get(folder_path), album

    artist = artist_from_folder_name(album)

    if artist is None and parents and is_artist_name(parents[-1]) and not parents[-1].startswith("@@"):
        artist = parents[-1]

    return artist, album


def has_lossless_songs(files):
    """Whether half of the songs or more are lossless, as the format their quality says first. files: [(name, bitrate)],
    or None if there are none."""

    if not files:
        return None

    return 2 * sum(is_lossless(name, bitrate) for name, bitrate in files) >= len(files)


def are_audio_files_lossless(audio_files):
    return has_lossless_songs([(file_data.path, getattr(file_data.attributes, "bitrate", None))
                               for file_data in audio_files])


def _get_own_library():
    """(artists, records) you share, from the names of your folders: {artist normalized: as you write it}, and
    count_own_records."""

    artists = {}
    file_paths = getattr(core.shares, "file_path_index", None) if core.shares is not None else None

    from pynicotine.gtkgui.sdprofile import get_share_roots  # pylint: disable=import-outside-toplevel

    num_songs = Counter(os.path.dirname(file_path) for file_path in file_paths or ()
                        if file_path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS)
    folder_paths = {os.path.dirname(file_path) for file_path in file_paths or ()}
    folder_artists = guess_folder_artists(folder_paths, get_share_roots()) if folder_paths else {}
    folders = []

    for folder_path in folder_paths:
        artist, album = artist_and_album(folder_path, folder_artists)

        if artist:
            artists.setdefault(_normalize(artist), artist)

        if album and num_songs[folder_path]:
            folders.append((album, artist, num_songs[folder_path]))

    from pynicotine.gtkgui.sdprofile import get_own_top_artists  # pylint: disable=import-outside-toplevel

    for artist, _count in get_own_top_artists(None):
        # From the tags of your songs: better written than a folder
        artists[_normalize(artist)] = artist

    return artists, count_own_records(folders)


def _capitalize(name):
    """Each word with a capital ("chase & status" → "Chase & Status"), for a like whose spelling we don't know."""
    return " ".join(word[:1].upper() + word[1:] for word in name.split())


def create_wrap_box():
    """Chips one after the other, wrapping to the next line (a FlowBox spreads them out)."""

    try:
        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Adw", "1")
        from gi.repository import Adw  # pylint: disable=import-outside-toplevel,no-name-in-module

        return Adw.WrapBox(child_spacing=8, line_spacing=8, hexpand=True)

    except (AttributeError, ImportError, ValueError):
        return FlowRow(hexpand=True, column_spacing=8, row_spacing=8,
                       max_children_per_line=30)


def create_removable_chip(text, tooltip, on_remove, *args):
    """A name with its ✕, as the artists of Discover and your Likes in "Edit profile"."""

    chip = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER, halign=Gtk.Align.START)
    add_css_class(chip, "sd-chip")
    add_css_class(chip, "sd-chip-removable")  # 24 px high with room inside, as a Fluent token

    label = Gtk.Label(label=text, ellipsize=Pango.EllipsizeMode.END, max_width_chars=30)
    sdlayout.full_text_when_cut(label)
    chip.append(label)

    remove_button = Gtk.Button(icon_name="sd-caption-close-symbolic", tooltip_text=tooltip)
    add_css_class(remove_button, "flat")
    add_css_class(remove_button, "sd-chip-remove")
    remove_button.connect("clicked", on_remove, *args)
    chip.append(remove_button)
    return chip


def get_like_name(key):
    """As it's written: "Parov Stelar", not "parov stelar". At least each word with a capital."""
    return config.sections["souldigger"]["likes_names"].get(key) or _capitalize(key)


def remove_like(key):
    """Out of your Likes, and Discover no longer looks for people by it. It doesn't come back by itself."""

    settings = config.sections["souldigger"]
    settings["likes_names"].pop(key, None)

    if key in settings["likes_auto"]:
        settings["likes_auto"].remove(key)

    if key not in settings["likes_removed"]:
        settings["likes_removed"].append(key)

    if key in config.sections["interests"]["likes"]:
        idle_add(core.interests.remove_thing_i_like, key)


class PersonBlock:
    """What the profile view needs from the card it's shown in (as the card beside a chat, sdchatperson): its widget,
    and sd_short for the head of the profile alone, in a narrow card. sd_only_header: then it's all in the header of
    the card, with nothing under it."""

    first_moment = None
    has_message_button = True

    def __init__(self, page, widget, head, on_profile_toggled):
        self.page = page
        self.widget = widget
        self.head = head
        self.sd_short = False
        self.sd_only_header = False
        self._whole_username = None
        self._on_profile_toggled = on_profile_toggled

    @property
    def sd_has_folders(self):
        """Their folders are already in the card, beside who they are."""
        return hasattr(self.page, "music_selector")

    @property
    def sd_shows_profile(self):
        """In a narrow card, whether their whole profile takes the place of their folders. Only for the one you asked
        for: with someone else, their folders come back."""
        return self._whole_username is not None and self._whole_username == self.page.selected_username

    def show_profile(self, is_shown):
        self._whole_username = self.page.selected_username if is_shown else None
        self._on_profile_toggled()


class PersonHead:
    """The header of a conversation: picture, name and a grey line in 48 px, its line level with the box on the left.
    In a narrow Discover it's also the one of the chosen person, with their buttons on the right.
    has_only_icons: the buttons never have a text, however wide it is: there are more under it.
    on_back: ← before the picture, that show_back() shows."""

    def __init__(self, on_name_clicked=None, has_only_icons=False, on_back=None):

        from pynicotine.gtkgui.sdchat import create_chat_header  # pylint: disable=import-outside-toplevel

        self.widget, self.info_label = create_chat_header("", username="", on_name_clicked=on_name_clicked)
        self.widget.set_visible(False)
        self.avatar = self.widget.sd_avatar
        add_css_class(self.avatar.widget, "sd-identity-picture")  # what beats when you ask for who is here (sdhere)
        self.name_label = self.widget.sd_name_label
        self.info_label.set_has_tooltip(True)
        self.info_label.connect("query-tooltip", self._on_info_tooltip)
        self._info_tooltip = None

        # Beside the name: whether they use Digsikah. That you banned them is in the picture and in the grey line: the
        # badge of their page left no room for the name at 1366 px
        self.program_mark = Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah"),
                                      valign=Gtk.Align.CENTER, visible=False)
        add_css_class(self.program_mark, "sd-users-mark")
        self.widget.sd_name_row.append(self.program_mark)

        self.buttons = Gtk.Box(valign=Gtk.Align.CENTER)
        self.widget.append(self.buttons)

        self.has_only_icons = has_only_icons
        self.back_button = None

        if on_back is not None:
            self.back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", tooltip_text=_("Back"),
                                          valign=Gtk.Align.CENTER, visible=False)
            self.back_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Back")])

            for css_class in ("sd-back-arrow", "flat", "sd-icon-button", "sd-header-back"):
                add_css_class(self.back_button, css_class)

            self.back_button.connect("clicked", lambda *_args: on_back())
            self.widget.prepend(self.back_button)

        self._is_narrow = False
        on_every_frame(self.widget, self._on_tick)
        on_new_width(self.widget, lambda: self._on_tick(self.widget, None))

    def show_back(self, is_shown):
        """While something they have takes the place of what the page shows: their name no longer opens it."""

        self.back_button.set_visible(is_shown)
        self.widget.sd_set_name_link(not is_shown)

    def _on_tick(self, widget, _clock):
        """In a narrow card the buttons keep only their icon, with the name in the tooltip, as a CommandBar, or there's
        no room left for the name of the person."""

        width = widget.get_width()
        is_narrow = width > 0 and (self.has_only_icons or width < round(HEAD_ICONS_BELOW * get_ui_scale()))

        if width > 0 and is_narrow != self._is_narrow:
            self._is_narrow = is_narrow
            self._update_button_texts(self.buttons)

        return True

    def _update_button_texts(self, widget, button=None):

        if isinstance(widget, Gtk.Label):
            widget.set_visible(not self._is_narrow)

            if button is not None and (button.get_tooltip_text() or widget.get_text()) == widget.get_text():
                button.set_tooltip_text(widget.get_text() if self._is_narrow else None)
                # As square as the ones that never have a text
                (add_css_class if self._is_narrow else remove_css_class)(button, "sd-pane-icon-button")
                widget.get_parent().set_halign(Gtk.Align.CENTER if self._is_narrow else Gtk.Align.FILL)
                button.update_property([Gtk.AccessibleProperty.LABEL], [widget.get_text()])
            return

        if isinstance(widget, Gtk.Button):
            button = widget
        elif isinstance(widget, Gtk.Stack):
            # Follow, Following: the tooltip is the one of the text you see
            shown = widget.get_visible_child()
            child = widget.get_first_child()

            while child is not None:
                self._update_button_texts(child, button if child is shown else None)
                child = child.get_next_sibling()
            return

        child = widget.get_first_child()

        while child is not None:
            self._update_button_texts(child, button)
            child = child.get_next_sibling()

    def _on_info_tooltip(self, label, _pos_x, _pos_y, _keyboard_mode, tooltip):
        """The whole line if it's cut, and what there is to say about it."""

        is_cut = label.get_layout().is_ellipsized()
        text = "\n".join(part for part in (label.get_text() if is_cut else None, self._info_tooltip) if part)
        tooltip.set_text(text)
        return bool(text)

    def show_person(self, username, status, line, picture, buttons=None):
        """line: (text, tooltip or None). picture: theirs, or None for their initial. buttons: None for the header of a
        conversation, whose buttons are in the card beside it."""

        self.name_label.set_text(username)
        self.avatar.set_username(username)
        self.avatar.set_status(status)

        if picture is None:
            self.avatar.widget.set_child(self.avatar.label)
        else:
            # Over an empty 32 px box, so the size of the picture (it can be 1000 px) doesn't count
            place = Gtk.Box()
            place.set_size_request(32, 32)
            frame = Gtk.Overlay(child=place, overflow=Gtk.Overflow.HIDDEN)
            add_css_class(frame, "sd-chat-profile-picture")

            key = ("person", username, getattr(picture, "sd_key", None))

            if fade_in(picture, key, on_end=lambda: frame.remove_overlay(initial)):
                # The photo appears over their initial, which was there while it came
                initial = PersonAvatar(username, size="small").widget
                frame.add_overlay(initial)

            frame.add_overlay(picture)
            self.avatar.widget.set_child(frame)

        text, self._info_tooltip = line

        if self.avatar.is_banned:
            text = " · ".join(part for part in (_("Banned by you"), text) if part)

        self.info_label.set_text(text)
        self.program_mark.set_visible(core.souldigger is not None and core.souldigger.uses_souldigger(username))

        clear_box(self.buttons)

        if buttons is not None:
            self.buttons.append(buttons)
            self._update_button_texts(buttons)


def add_person_card(page, parent, beside=None, wrap=None):
    """The card of the chosen person on the right of Discover and Banned users: the one beside a chat (sdpersoncard),
    with what the page is about in place of their folders. In a narrow window, only who they are in its header and the
    short head of their profile, so there's room for the rest, and Profile changes one for the other. Sets
    page.person_block, person_views and show_person_card (has_person). Returns the box beside who they are, for
    what the page shows. page.person_column is what shows and
    hides in a narrow window (sdchatnarrow).

    beside: what goes after it in the same card, with a line between them, while there's room (AlbumColumns). In a
    narrow window all of who they are is then in the header. wrap(widget) returns what goes beside who they are, with
    what the page shows in it."""

    from pynicotine.gtkgui.sdchatperson import PersonViews  # pylint: disable=import-outside-toplevel

    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
    add_css_class(card, "sd-card")
    add_css_class(card, "sd-discover-person")
    # Its content doesn't set the width, so Social's list beside it keeps 360 px whatever the card holds, and a window
    # made narrower elsewhere doesn't grow back for the texts of the buttons, which go once the card is narrow
    frame = Gtk.ScrolledWindow(
        child=card, width_request=PERSON_MIN_WIDTH, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
        vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=False, hexpand=True, vexpand=True)

    # The page has its own margin on the right
    page.person_column = frame
    frame.set_margin_start(12)
    parent.append(frame)

    # As in a conversation, the name opens the profile. It goes in place of what the page shows, and ← brings it back
    head = PersonHead(on_name_clicked=lambda: page.person_block.show_profile(True), has_only_icons=True,
                      on_back=lambda: page.person_block.show_profile(False))
    card.append(head.widget)
    page.person_block = PersonBlock(page, card, head, on_profile_toggled=lambda: on_profile_toggled())
    page.person_views = PersonViews(page.window, page.person_block)
    profile_holder = page.person_views.profile_holder

    content = main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)

    def on_profile_toggled():

        update()

        if page.selected_username is not None:
            page.person_views.refresh_profile()

    def on_stacked(is_stacked):

        page.person_block.sd_short = is_stacked
        page.person_block.sd_only_header = is_stacked and beside is not None
        on_profile_toggled()

    def update():

        has_person = page.selected_username is not None
        is_short = page.person_block.sd_short
        shows_music = not (is_short and page.person_block.sd_shows_profile)
        columns.show_person(has_person and (not is_short or beside is None or not shows_music))
        columns.show_main(shows_music)

        if beside is not None:
            # With nobody chosen, the empty box of every other page: no line and no title of songs
            page.album_columns.set_has_songs(has_person)

        head.widget.set_visible(has_person and is_short)
        head.show_back(has_person and is_short and page.person_block.sd_shows_profile)
        reference.set_visible(has_person and not is_short)

        if beside is not None:
            # Beside the profile, that has no header, the ones of their music have the tone of every other box
            (add_css_class if has_person and not is_short else remove_css_class)(main, "sd-headed-part")

    if beside is None:
        columns = sdpersoncard.PersonColumns(profile_holder, content, is_whole=False, on_stacked=on_stacked)
    else:
        page.album_columns = sdpersoncard.AlbumColumns(content, beside, on_change=page.on_album_columns_changed)
        main = page.album_columns if wrap is None else wrap(page.album_columns)
        columns = sdpersoncard.PersonColumns(profile_holder, main, is_whole=False, on_stacked=on_stacked,
                                             stacked_width=PERSON_COLUMN_FROM)

    overlay, reference = sdpersoncard.with_header_reference(columns)
    card.append(overlay)
    page.show_person_card = update
    update()
    return content


class RecordRows:
    """The rows of someone's records in Following and Users like you: group headers you can fold and one row per record.
    The page has view, record_list, _collapsed_groups, _repeated_names and _fill_folders()."""

    @staticmethod
    def _count_records(count):
        return ngettext("%s record", "%s records", count) % humanize(count)

    def _create_group_row(self, order, title, count):

        is_open = order not in self._collapsed_groups
        # The chevron on the column of the folders' icons and the title on the column of their names, with the same
        # Fluent chevrons as every other list that folds (not GTK's own arrows)
        content = Gtk.Box(spacing=12)
        content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic" if is_open else "sd-chevron-right-symbolic"))
        label = Gtk.Label(label=title, xalign=0)
        add_css_class(label, "sd-body-strong")
        content.append(label)
        number = Gtk.Label(label=self._count_records(count), xalign=0)
        add_css_class(number, "sd-t2")
        content.append(number)
        button = Gtk.Button(child=content, halign=Gtk.Align.START, margin_start=4, margin_top=8)
        add_css_class(button, "flat")
        add_css_class(button, "sd-discover-group")
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"{title}, {number.get_text()}"])
        # An int: "boolean or undefined" goes as a number to GTK (a bool gave a GLib warning)
        button.update_state([Gtk.AccessibleState.EXPANDED], [int(is_open)])
        button.connect("clicked", self.on_group_clicked, order)
        return button

    def _add_group(self, entries, order, title, count):

        entries.append(WidgetEntry(("group", order), (
            "group", order, title, self._count_records(count), order in self._collapsed_groups),
                                   lambda: self._create_group_row(order, title, count)))

    def on_group_clicked(self, _button, order):

        if order in self._collapsed_groups:
            self._collapsed_groups.remove(order)
        else:
            self._collapsed_groups.add(order)

        self._fill_folders()
        self._focus_row(("group", order))

    def _focus_row(self, key):
        """The row was built again: the focus stays on it."""

        widget = self.record_list.get_row(key)

        if widget is not None:
            widget.grab_focus()

    @staticmethod
    def _get_record_name(item):

        if "name" in item:
            return item["name"]

        album = item.get("title") or item["album"]

        if item["artist"] and not _normalize(album).startswith(_normalize(item["artist"])):
            # "Thelonious Monk — Brilliant Corners" when the artist is the folder above, unless the name already starts
            # with them
            album = f"{item['artist']} — {album}"

        return album

    @staticmethod
    def get_quality_text(item):

        from pynicotine.gtkgui.widgets.columnview import format_album_quality  # pylint: disable=import-outside-toplevel

        # What you downloaded keeps only its quality text in the history; a new folder of someone whose list isn't here
        # only has its number of files
        if item.get("quality") is not None:
            return item["quality"]

        if item["audio_files"]:
            return format_album_quality(get_album_quality(
                [(file_data.path, file_data.attributes) for file_data in item["audio_files"]]))

        return ngettext("%s file", "%s files", item.get("num_files", 0)) % humanize(item.get("num_files", 0))

    def _find_repeated_names(self, records):

        names = [_normalize(item["album"]) if len(copies) > 1 else item.get("name_key") or _normalize(
            self._get_record_name(item)) for copies in records for item in copies]
        self._repeated_names = {name for name, count in Counter(names).items() if count > 1}

    def _get_place(self, item, title):
        """"Music › 2023", when another record of theirs has the same name."""

        if _normalize(title) not in self._repeated_names:
            return None

        return " › ".join([part for part in _split(item["folder"])[:-1] if not part.startswith("@@")][-2:]) or None

    @staticmethod
    def _mark_quality(label, is_lossless_record):
        """Lossless in the colour of the text and the rest in grey, to tell them apart while you scroll."""

        if not is_lossless_record:
            add_css_class(label, "sd-t2")

    @staticmethod
    def on_download_folder(button, username, item, files=None, download_folder_path=None):
        """files: only some of the record's; None for the whole of it or, if you have a part, for the rest. Downloading
        something with a lock is what sends the request. button: the one clicked, or None from a menu.
        download_folder_path: where you chose; the record keeps its folder inside, and a song on its own goes straight
        there."""

        is_loose = bool(download_folder_path and files)

        if files is None and core.ownedfiles is not None:
            files = core.ownedfiles.get_missing_files(item)

        destination = download_folder_path if is_loose else core.downloads.get_folder_destination(
            username, item["folder"], download_folder_path=download_folder_path)
        results = []
        num_songs = count_songs(file_data.path for file_data in item["files"]) if files is None else 0

        for file_data in files or item["files"]:
            if item["locked"] and core.accessrequests is not None:
                # A request you sent
                core.accessrequests.mark_locked_download(username, "\\".join([item["folder"], file_data.path]))

            results.append(core.downloads.enqueue_download(
                username, virtual_path="\\".join([item["folder"], file_data.path]), folder_path=destination,
                size=file_data.size, file_attributes=file_data.attributes, num_folder_songs=num_songs,
                from_folder=not is_loose))

        if button is not None:
            button.set_sensitive(False)

        if item["locked"]:
            show_access_note(username, results)
        else:
            show_download_note(results)


class PeopleRecords(RecordRows):
    """What Following and Discover share: a list of people on the left (people_card, people_list) and, on the right, the
    chosen one (add_person_card) with some of their records, and the songs of the one you pick (record_songs)."""

    def __init__(self):

        self.selected_username = None
        self.own_library = None
        self._collapsed_groups = set()  # the groups you folded
        self._repeated_names = set()    # record names that show more than once in the list
        self._selected_folder = None    # the record whose songs show on the right
        self._filling_folders = False
        self._open_copies = set()       # keys of the records with several copies you unfolded
        self.libraries = {}             # username: {"public": [(folder, files)], "private": [...]}, None if it failed
        self.requested = set()
        self.comparisons = {}           # username: comparison
        self.common_artists = {}        # username: the artists you both have, also once their list isn't kept
        self.list_dates = {}            # username: when their list was saved, if it's the copy we keep
        self._failed_offline = {}       # username: whether they were offline when their list failed
        self._ask_on_login = set()      # whose list couldn't be asked for because you weren't connected
        self._list_timers = {}          # username: timer that gives up waiting for their list
        self._comparing = {}            # username: the library that a thread is comparing
        events.connect("shared-file-list-response", self.on_shared_file_list)
        events.connect("shared-file-list-failed", self.on_shared_file_list_failed)
        events.connect("shared-file-list-progress", self.on_shared_file_list_progress)
        events.connect("server-login", self.on_login_ask_again)

    # Only the lossless ones #

    def _add_lossless_chip(self, header):
        """The filter of Search, over the albums. It's one choice for Following and Users like you, and it stays."""

        self.lossless_chip = Gtk.ToggleButton(
            label=_("Lossless"), valign=Gtk.Align.CENTER, visible=False,
            active=config.sections["souldigger"]["albums_lossless_only"])
        add_css_class(self.lossless_chip, "sd-quiet-toggle")
        self.lossless_chip.connect("toggled", self.on_lossless_only)
        header.append(self.lossless_chip)

    def on_lossless_only(self, chip):

        if chip.get_active() != config.sections["souldigger"]["albums_lossless_only"]:
            config.sections["souldigger"]["albums_lossless_only"] = chip.get_active()
            self._fill_folders()

    def _update_lossless_chip(self, has_records):
        """The other page may have changed it."""

        self.lossless_chip.set_visible(has_records)
        self.lossless_chip.set_active(config.sections["souldigger"]["albums_lossless_only"])

    @staticmethod
    def _filter_records(records):
        """Only the lossless copies, with the chip on. The ones we don't know the format of stay. A record that stays
        whole is the same list: its row isn't made again."""

        if not config.sections["souldigger"]["albums_lossless_only"]:
            return records

        lossless = ([item for item in copies if item.get("is_lossless") is not False] for copies in records)
        return [kept if len(kept) < len(copies) else copies for kept, copies in zip(lossless, records) if kept]

    def _show_no_lossless(self, num_hidden):

        self.folders_state.show_empty(
            _("No lossless records"),
            ngettext("There's %s in another format.", "There are %s in other formats.", num_hidden)
            % humanize(num_hidden),
            icon_name="sd-music-note-symbolic", button_label=_("Show them all"),
            callback=lambda *_args: self.lossless_chip.set_active(False))

    def _add_folder_list(self, parent):

        from pynicotine.gtkgui.widgets.sdclamp import WidthWatcher  # pylint: disable=import-outside-toplevel

        self.folders_state = StateView("sd-search-symbolic", is_large=True)
        self.record_list = RecordList(self, self.folders_state)
        # The rows change to two lines when the card is narrow, and back when it's wide again
        parent.append(WidthWatcher(self.record_list.widget, FOLDER_ROWS_TWO_LINES_BELOW, self.record_list.set_narrow))

    def on_album_columns_changed(self):
        """The songs are beside the records, in their place or hidden: ← goes with them when they're alone."""
        self.record_songs.set_alone(self.album_columns.shows_only_songs)

    def show_columns(self, shows_list, shows_detail):
        """The list and the chosen person, side by side or one at a time (sdchatnarrow)."""

        self.people_card.set_visible(shows_list)
        self.people_card.set_hexpand(not shows_detail)
        self.person_column.set_visible(shows_detail)
        self.people_list.set_activate_on_single_click(not shows_detail)
        # The space between the two is the margin of the person's box; alone, it starts at the edge of the page
        self.person_column.set_margin_start(12 if shows_list else 0)

    def on_record_selected(self, entry):

        if self._filling_folders:
            return

        self._selected_folder = entry.item["folder"]
        self.record_songs.show_record(self.selected_username, entry.item, entry.title)

    def on_record_clicked(self, entry):
        """With no room for the songs beside them, they take the place of the records."""

        self.on_record_selected(entry)
        self.album_columns.open_songs()

    def get_open_folder(self):
        """The folder of the record whose songs show, or None when it isn't among what they share now."""

        library = self.libraries.get(self.selected_username) or {}
        is_shared = any(folder_path == self._selected_folder
                        for folders in library.values() for folder_path, _files in folders)

        return self._selected_folder if is_shared else None

    def on_record_menu(self, row, entry, pos_x, pos_y):
        """The same commands as their folders have beside, for what you can do now with the record."""

        username, item = entry.username, entry.item
        is_shared = bool(item["files"])
        download_items = []

        def download(download_folder_path=None):
            self.record_list.show_asked(entry)
            self.on_download_folder(None, username, item, download_folder_path=download_folder_path)

        if is_shared and entry.can_download and not entry.is_asked:
            if item["locked"]:
                download_items.append((_("Request access"), download, None, None))
            else:
                if core.ownedfiles is not None and core.ownedfiles.get_missing_files(item):
                    texts = (_("Download what's missing"), _("Download what's missing to…"))
                elif item["audio_files"]:
                    texts = (_("Download record"), _("Download record to…"))
                else:
                    texts = (_("Download the folder"), _("Download the folder to…"))

                download_items += [
                    (texts[0], download, None, None),
                    (texts[1], lambda: self.choose_download_folder(download), None, None)]

        return popup_actions(row, (download_items, [
            # Enter does it only when the songs are already beside
            (_("Show in their folders"), lambda: self._show_in_folders(username, item), None,
             "Return" if self.album_columns.shows_both else None),
            (_("Copy slsk:// link"), lambda: clipboard.copy_text(
                core.userbrowse.get_soulseek_url(username, item["folder"])), None, None)
        ] if is_shared else []), pos_x, pos_y)

    def choose_download_folder(self, callback):
        """callback(folder path), once you pick one. The next time, it starts there."""

        application = self.window.application

        def on_selected(selected_folder_paths, _data):

            folder_path = next(iter(selected_folder_paths), None)

            if folder_path:
                application.previous_file_download_folder = folder_path
                callback(folder_path)

        FolderChooser(
            application=application, title=_("Select Destination Folder for Files"), callback=on_selected,
            initial_folder=application.previous_file_download_folder or core.downloads.get_default_download_folder()
        ).present()

    @staticmethod
    def _show_in_folders(username, item):
        core.userbrowse.browse_user(username, path=item["folder"] + "\\")

    def on_record_activated(self, entry):
        """Enter or a double click: the folder among everything they share."""

        if self.album_columns.shows_both:
            self._show_in_folders(self.selected_username, entry.item)
        else:
            self.on_record_clicked(entry)

    def _compare(self, library, owned_titles):
        """library: {"public": [(folder path, files)], "private": the locked ones}. Its records you don't have, the ones
        you do, and the artists you share. owned_titles: OwnedFiles.get_titles(). It may run in a thread."""

        own_artists, own_records = self.own_library
        likes = {_normalize(item) for item in config.sections["interests"]["likes"]}
        folder_artists = guess_library_artists(
            folder_path for key in ("public", "private") for folder_path, _files in library.get(key, ()))
        records = []
        only = []
        common = []
        common_artists = {}

        for is_locked, folders in ((False, library.get("public", ())), (True, library.get("private", ()))):
            for folder_path, files in folders:
                let_others_go()
                audio_files = [file_data for file_data in files
                               if file_data.path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS]

                if not audio_files:
                    continue

                # The locked half of a folder shared by Digsikah has the name of the folder
                artist, album = artist_and_album(folder_path.removesuffix(LOCKED_FOLDER_SUFFIX), folder_artists)
                name, _separator, disc = album.rpartition(" · ")

                if not name or not DISC_FOLDER_PATTERN.match(disc):
                    name, disc = album, ""

                records.append(({"folder": folder_path, "files": files, "audio_files": audio_files, "album": album,
                                 "locked": is_locked, "is_lossless": are_audio_files_lossless(audio_files)},
                                (name, disc, artist)))

        # People keep the same record more than once, each time with another name: its copies go together
        for (item, (_name, disc, _artist)), (artist, title, year, key) in zip(
                records, group_copies([record for _item, record in records])):
            item["artist"] = artist
            item["title"] = f"{title} ({year})" if year else title
            item["copies_key"] = key or item["folder"]

            if disc:
                item["title"] += f" · {disc}"
                item["disc"] = disc

            # Worked out here, once: the rows are filled again and again, and some people have 300,000 records
            item["name"] = self._get_record_name(item)
            item["name_key"] = _normalize(item["name"])
            artist_key = _normalize(artist) if artist else None
            own_name = own_artists.get(artist_key, artist)

            # "you have it" as in Search and Browse (title and length, also what you downloaded), or the same record
            # by the same artist among your shares, with as many songs. The name of the folder alone isn't enough
            if (own_records.get(get_record_key(key), 0) >= len(item["audio_files"])
                    or self._is_owned(item["audio_files"], owned_titles)):
                item["is_owned"] = True
                common.append(item)

                if artist:
                    common_artists[artist_key] = own_name
                continue

            if artist_key and artist_key in likes:
                item["order"] = 0
            elif artist_key and artist_key in own_artists:
                item["order"] = 1
                common_artists[artist_key] = own_name
            else:
                item["order"] = 2

            only.append(item)

        only.sort(key=lambda item: (item["order"], item["name"].casefold()))
        common.sort(key=lambda item: item["name"].casefold())

        records = {"only": self._get_records(only), "common": self._get_records(common)}

        return {"only": only, "common": common, "records": records, "common_artists": list(common_artists.values())}

    @staticmethod
    def _is_owned(audio_files, owned_titles):
        """Every song of the record is yours, as Browse says "you have it" on a folder."""

        if owned_titles is None:
            return False

        return all(core.ownedfiles.check(file_data.path.rpartition("\\")[2], file_data.size,
                                         file_data.attributes, titles=owned_titles) == OWNED
                   for file_data in audio_files)

    # Their list of folders #

    LIST_TIMEOUT = 60  # seconds: "A long list can take a minute"

    def _ask_for_list(self, username):

        if username not in self.libraries and username not in self.requested:
            self.requested.add(username)
            core.userbrowse.request_user_shares(username)
            self._start_list_timer(username)

    def _start_list_timer(self, username):
        """If nothing of their list has come for a minute, say they can't be reached, with "Try again", instead of
        "Asking for X's list…" for ever; if the list still comes later, it shows."""

        self._stop_list_timer(username)
        self._list_timers[username] = GLib.timeout_add_seconds(
            self.LIST_TIMEOUT, self._on_list_timeout, username)

    def _stop_list_timer(self, username):

        timer_id = self._list_timers.pop(username, None)

        if timer_id is not None:
            GLib.source_remove(timer_id)

    def on_shared_file_list_progress(self, username, _sock, _position, _total):
        """It's coming: a very long list can take more than a minute."""

        if username in self._list_timers:
            self._start_list_timer(username)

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
        self._comparing.pop(username, None)
        self.requested.discard(username)
        self._show_person(username)

    def on_login_ask_again(self, msg):
        """The lists that couldn't be asked for without a connection: now the one on screen, and the others when you
        go to them."""

        if not msg.success:
            return

        for username in self._ask_on_login:
            if self.libraries.get(username, ()) is None:
                del self.libraries[username]

                if username == self.selected_username:
                    self._retry_person(username)

        self._ask_on_login.clear()

    def on_shared_file_list(self, msg):

        username = msg.username

        if username not in self.requested:
            return

        self._stop_list_timer(username)
        self.list_dates[username] = getattr(msg, "sd_saved_time", None)
        self._keep_list(username, msg.public_folders, getattr(msg, "private_folders", None) or [],
                        self._on_list_kept)

    def _on_list_kept(self, username):

        self._on_list_came(username)

        if username == self.selected_username:
            # Their artists on top come from this list
            self.person_views.take_profile(username)
            self._fill_folders()

    def _keep_list(self, username, public_folders, private_folders, callback):
        """Compares their list with yours, and then callback(username): at once or, with a long list, when a thread has
        finished. Until then their list is still on its way."""

        if self.own_library is None:
            self.own_library = _get_own_library()

        library = {"public": list(public_folders), "private": list(private_folders)}
        owned_titles = core.ownedfiles.get_titles() if core.ownedfiles is not None else None
        self._comparing[username] = library

        def on_compared(comparison):
            if self._comparing.get(username) is not library:
                # Asked for again, or a newer list came
                return

            del self._comparing[username]
            self.libraries.pop(username, None)
            self.libraries[username] = library
            self.comparisons[username] = comparison
            self.common_artists[username] = comparison["common_artists"]
            self._forget_old_lists(username)
            callback(username)

        if len(library["public"]) + len(library["private"]) < MANY_FOLDERS:
            on_compared(self._compare(library, owned_titles))
            return

        def compare():
            with pause_garbage_collection():
                comparison = self._compare(library, owned_titles)

            call_from_thread(on_compared, comparison)

        threading.Thread(target=compare, name="DigsikahCompareList", daemon=True).start()

    def _forget_old_lists(self, username):
        """Some people share a million files, and everyone you look at adds theirs. Past MAX_KEPT_FILES, the oldest
        lists go, except the one that just came and the one you're looking at; they're asked for again if you return."""

        num_files = 0

        for other_name, library in reversed(list(self.libraries.items())):
            if library is None:
                continue

            num_files += sum(len(files) for folders in library.values() for _folder_path, files in folders)

            if num_files > MAX_KEPT_FILES and other_name not in {username, self.selected_username}:
                del self.libraries[other_name]
                self.comparisons.pop(other_name, None)
                self.requested.discard(other_name)

    def _on_list_came(self, username):
        """What the page does with the list of someone besides showing it."""

    def on_shared_file_list_failed(self, username, is_offline=False, **_kwargs):

        if username not in self.requested or username in self._comparing:
            return

        self._stop_list_timer(username)
        self.requested.discard(username)
        self._on_list_failed(username, bool(is_offline))

    def _on_list_failed(self, username, is_offline):

        self.libraries[username] = None
        self._failed_offline[username] = is_offline

        if core.users.login_status == UserStatus.OFFLINE:
            self._ask_on_login.add(username)

        if username == self.selected_username:
            self._fill_folders()

    # One row per record #

    @staticmethod
    def _get_records(items, is_one_group=False):
        """[[the copies of a record, the best and most complete first]], in the order of the list. is_one_group: all of
        them show together, whatever their "order"."""

        records = {}

        for item in items:
            records.setdefault((None if is_one_group else item.get("order"), item["copies_key"]), []).append(item)

        for copies in records.values():
            if len(copies) < 2:
                continue

            copies.sort(key=lambda item: (
                quality_rank(item["audio_files"][0].path.rpartition(".")[2].lower(), item["audio_files"][0].attributes),
                len(item["audio_files"]), sum(file_data.size for file_data in item["files"])), reverse=True)

        return list(records.values())

    def _add_records(self, entries, username, records, facts=None):
        """One row per record; the ones they have more than once unfold their copies. facts: {folder path: (grey line,
        whether there's something to download)}, or None if there's nothing to say about them: then only the unfolded
        ones have their row already, and create_record_entry() makes the others as they come into sight."""

        if facts is None and not self._open_copies:
            entries += records
            return

        is_simple = facts is None
        facts = facts or {}

        def add_record(item, title, **kwargs):
            line, can_download = facts.get(item["folder"], (None, None))
            entries.append(FolderEntry(
                username, item, title, place=self._get_place(item, title),
                can_download=not item.get("is_owned") if can_download is None else can_download,
                **{"line": line, **kwargs}))

        for copies in records:
            if is_simple and (len(copies) == 1 or copies[0]["copies_key"] not in self._open_copies):
                entries.append(copies)
                continue

            if len(copies) == 1:
                add_record(copies[0], self._get_record_name(copies[0]))
                continue

            key = copies[0]["copies_key"]
            is_open = key in self._open_copies
            entries.append(self._create_copies_entry(key, copies, is_open))

            if is_open:
                for item in copies:
                    # Here the name of the folder is what tells one from another
                    add_record(item, item["album"], indent=28, line=None)

    def create_record_entry(self, copies):
        """The row of a record, for the list."""

        if len(copies) > 1:
            return self._create_copies_entry(copies[0]["copies_key"], copies, is_open=False)

        item = copies[0]
        title = self._get_record_name(item)
        return FolderEntry(self.selected_username, item, title, place=self._get_place(item, title),
                           can_download=not item.get("is_owned"))

    def _create_copies_entry(self, key, copies, is_open):

        # The shortest way they wrote it: "Asymmetry (2013)", not "Asymmetry (AU) (CD) (2013)"
        name = min((self._get_record_name(item) for item in copies), key=len)
        return WidgetEntry(("copies", key), ("copies", key, name, len(copies), is_open, copies[0].get("is_lossless")),
                           lambda: self._create_copies_row(key, name, copies, is_open))

    def _create_copies_row(self, key, name, copies, is_open):

        content = Gtk.Box(spacing=12)
        content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic" if is_open else "sd-chevron-right-symbolic"))
        label = sdlayout.full_text_when_cut(Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END))
        add_css_class(label, "sd-folder-name")
        content.append(label)
        number = Gtk.Label(label=ngettext("%s version", "%s versions", len(copies)) % humanize(len(copies)), xalign=0)
        add_css_class(number, "sd-t2")
        content.append(number)
        # The best one's, that is the first
        quality = sdlayout.full_text_when_cut(Gtk.Label(
            label=self.get_quality_text(copies[0]), xalign=0, ellipsize=Pango.EllipsizeMode.END))
        self._mark_quality(quality, copies[0].get("is_lossless"))
        content.append(quality)
        button = Gtk.Button(child=content, hexpand=True, margin_start=4, margin_end=4)
        add_css_class(button, "flat")
        add_css_class(button, "sd-discover-copies")
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"{name}, {number.get_text()}"])
        button.update_state([Gtk.AccessibleState.EXPANDED], [int(is_open)])
        button.connect("clicked", self.on_copies_clicked, key)
        return button

    def on_copies_clicked(self, _button, key):

        if key in self._open_copies:
            self._open_copies.remove(key)
        else:
            self._open_copies.add(key)

        self._fill_folders()
        self._focus_row(("copies", key))


class DiscoverPage(PeopleRecords):
    """Your tastes on top, similar people on the left, what they have on the right."""

    def __init__(self, searches):

        super().__init__()
        self.searches = searches
        self.window = searches.window
        self.similar_users = []          # [(username, rating)]
        # Whether you opened the one on the right yourself. If it opened by itself (the
        # first of the list), entering Discover opens the first of the list again: the list is sorted again
        # while you're away, and the one that opened by itself ended up far down (MadTiger972)
        self._picked_by_you = False
        self._picking_by_itself = False
        self._rows = {}  # username: their row
        self._order = {}  # username: their place in the list
        self._statuses = {}  # username: status, for the people Nicotine+ isn't watching
        self._asked_statuses = set()
        self._status_timer_id = None
        self.view = "only"
        self._filling_people = False
        self._wait_timer_id = None
        self._item_counts = {}          # username: how many of your likes they share (from ItemSimilarUsers)
        self._item_likes = {}  # username: which of your likes, to say it
        self._is_new_round = False
        self._nobody_found = False
        self.downloaders = {}  # username: files they downloaded from you
        self.sources = {}  # username: (folders, files, last time), those you downloaded from and don't follow
        self._num_files = {}  # username: files they share, asked for the rows' grey line
        self.similar_people = SimilarPeople()
        self.similar_people.load()
        self._answered = set()          # who has answered a search since you connected, so they're there
        self._asked_people = set()      # people of earlier rounds we asked the server about in this one
        self._artists = []              # the artists of this round, by key, as the chips over the people
        self._artist_chips = {}         # like key: its chip
        self._lacks_own_artists = False  # the tags of your folders were still being read when the round started
        self._round_started_at = None
        self._likes_to_search = []
        self._hidden_searches = {}      # token: like
        self._searched_names = {}       # like key: "Parov Stelar", for artists that aren't among your likes
        self._search_timer_id = None
        self._merge_timer_id = None
        self._search_users = {}         # token: usernames that share the artist
        self._search_patterns = {}      # token: what tells the artist's name in a path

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
            ("add-interest", self.on_likes_changed),
            ("remove-interest", self.on_likes_changed),
            ("server-login", self.on_server_login),
            # The mark of a banned user comes and goes at once, as in the conversations
            ("ban-user", self.on_ban_changed),
            ("unban-user", self.on_ban_changed),
            ("ignore-user", self.on_ban_changed),
            ("unignore-user", self.on_ban_changed),
            ("user-stats", self.on_user_stats),
            ("user-status", self.on_user_status)
        ):
            events.connect(event_name, callback)

        self.container.connect("map", self.on_map)

    # Building #

    def _create_toolbar(self):

        # The artists of this round open from a button over the people, so the list starts right under it. Without
        # tastes, the box itself asks for some, with the field in the open
        self.artists_area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=16,
                                    margin_end=16, margin_bottom=12)
        self.artists_area.append(self._create_call_to_action())
        self.artists_box = create_wrap_box()

        if hasattr(self.artists_box, "set_natural_line_length"):
            self.artists_box.set_natural_line_length(self._get_chips_width())

        self.artists_flyout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.artists_flyout.append(self.artists_box)
        self.artists_label = Gtk.Label()
        content = Gtk.Box(spacing=8)
        content.append(self.artists_label)
        content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic", css_classes=["sd-field-arrow"]))
        popover = Gtk.Popover(child=self.artists_flyout, has_arrow=False, halign=Gtk.Align.START)
        add_css_class(popover, "sd-artists-flyout")
        set_flyout_gap(popover, FLYOUT_GAP)
        self.artists_button = Gtk.MenuButton(child=content, popover=popover, valign=Gtk.Align.CENTER, tooltip_text=_(
            "The artists we use to look for users like you: remove some or add others"))

        for css_class in ("sd-country-picker", "sd-chevron-menu"):
            # The same button as the countries beside it
            add_css_class(self.artists_button, css_class)

        self.add_entry = Gtk.Entry(placeholder_text=_("Add an artist or a genre"), hexpand=True,
                                   primary_icon_name="sd-heart-symbolic", valign=Gtk.Align.CENTER)
        # As wide as the box of people leaves it, instead of widening it
        self.add_entry.set_width_chars(1)
        self.add_entry.set_max_width_chars(1)
        self.add_entry.connect("activate", self.on_add_like)

        confirm_button = with_icon(Gtk.Button(label=_("Add"), valign=Gtk.Align.CENTER), "sd-add-symbolic")
        # The main action in the accent colour, right after the field
        add_css_class(confirm_button, "suggested-action")
        confirm_button.connect("clicked", self.on_add_like)

        self.add_row = Gtk.Box(spacing=8)
        self.add_row.append(self.add_entry)
        self.add_row.append(confirm_button)

        self.refresh_button = Gtk.Button(icon_name="sd-retry-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(self.refresh_button, "flat")
        add_css_class(self.refresh_button, "sd-icon-button")
        self.refresh_button.connect("clicked", self.on_refresh)

        self._update_artists()

    @staticmethod
    def _get_chips_width():
        """The box of people, less 16 px at each side and its border."""
        return int((LEFT_WIDTH - 2 * 16 - 2) * get_ui_scale())

    def _create_call_to_action(self):
        """Without tastes, Soulseek finds nobody like you: a box asks for a few, with the artists you share most as
        chips one click away. It goes away once you have tastes."""

        card = self.call_to_action = Gtk.Box(spacing=16, visible=False)
        add_css_class(card, "sd-discover-call")

        icon = Gtk.Image(icon_name="sd-heart-symbolic", pixel_size=24, valign=Gtk.Align.START)
        add_css_class(icon, "accent")
        card.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        title = Gtk.Label(label=_("Tell us what you like"), xalign=0)
        add_css_class(title, "sd-body-strong")
        texts.append(title)
        self.call_to_action_text = Gtk.Label(xalign=0, wrap=True, max_width_chars=1, hexpand=True)
        add_css_class(self.call_to_action_text, "sd-t2")
        texts.append(self.call_to_action_text)
        self.call_to_action_chips = create_wrap_box()
        self.call_to_action_chips.set_margin_top(4)

        if hasattr(self.call_to_action_chips, "set_natural_line_length"):
            # Beside the icon, instead of widening the box of people
            self.call_to_action_chips.set_natural_line_length(self._get_chips_width() - round(40 * get_ui_scale()))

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
        self.add_artist(artist)

    def _create_body(self):

        # The space between the boxes is the margin of the ones on the right, as in the conversations
        body = self.body = Gtk.Box(vexpand=True, margin_start=12, margin_bottom=12)
        self.content.append(body)

        # Left: similar people, 360 px as every side box, so the title, your tastes and "Look again" fit
        left = self.people_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=LEFT_WIDTH, hexpand=False)
        add_css_class(left, "sd-card")
        add_css_class(left, "sd-side")
        header, _title = sdlayout.card_header(left, _("Users like you"))
        add_css_class(header, "sd-template-header")
        back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", tooltip_text=_("Back to Following"),
                                 valign=Gtk.Align.CENTER)
        back_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Back to Following")])

        for css_class in ("sd-back-arrow", "flat", "sd-icon-button"):
            add_css_class(back_button, css_class)

        back_button.connect("clicked", lambda *_args: self.window.sd_users.leave_subpage())
        header.prepend(back_button)
        header.append(self.refresh_button)
        artists_row = Gtk.Box(margin_start=16, margin_end=16, margin_top=8, margin_bottom=8)
        artists_row.append(self.artists_button)
        artists_row.append(Gtk.Box(hexpand=True))

        # The same country picker as the filters of Search: only the people of these countries
        from pynicotine.gtkgui.widgets.sdcountrypicker import CountryPicker  # pylint: disable=import-outside-toplevel
        self.country_picker = CountryPicker(self.on_countries_picked, get_counts=self._get_people_countries)
        add_css_class(self.country_picker.widget, "sd-quiet-filter")
        self.country_picker.set_codes(config.sections["souldigger"]["discover_countries"])
        artists_row.append(self.country_picker.widget)
        left.append(artists_row)
        left.append(self.artists_area)
        left.append(Gtk.Separator())

        # As in Banned users: a click picks someone; double click or Enter opens them
        self.people_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False)
        add_css_class(self.people_list, "sd-discover-people")
        self.people_list.set_sort_func(lambda row, other_row: (
            self._order.get(row.sd_username, 0) - self._order.get(other_row.sd_username, 0)))
        self.people_list.connect("row-selected", self.on_person_selected)
        self.people_list.connect("row-activated", self.on_person_activated)
        self.people_empty = self._create_empty_state("sd-users-symbolic", "", "")
        self.people_list.set_placeholder(self.people_empty)
        scrolled = Gtk.ScrolledWindow(child=self.people_list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.people_scrolled = scrolled
        left.append(scrolled)
        body.append(left)

        # Right: the chosen person, with their albums in place of their folders. In a narrow window, only the short head
        # of their profile: here you came to pick music, and the whole card would leave room for 4 albums on a 1366×768
        # screen. After it, the songs of the album you pick
        from pynicotine.gtkgui.sdrecordsongs import RecordSongs  # pylint: disable=import-outside-toplevel
        self.record_songs = RecordSongs(
            self.on_download_folder, lambda: self.album_columns.open_songs(False), self.choose_download_folder,
            lambda file_path: self.window.sd_users.show_in_collection(file_path))
        right = add_person_card(self, body, beside=self.record_songs.widget)
        self.albums_header, _title = sdpersoncard.music_header(_("Albums"))
        right.append(self.albums_header)

        tabs = self.view_tabs = SelectorBar(valign=Gtk.Align.CENTER, halign=Gtk.Align.END)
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
            tabs.append(button)
            # After append(), so the piece is already on its way when the rows are built
            button.connect("notify::active", self.on_view_toggled, view)
            self.view_buttons[view] = (button, label, count)
            group = group or button

        self._add_lossless_chip(self.albums_header)
        self.albums_header.append(sdlayout.shrinkable(tabs))

        self._add_folder_list(right)

        self.view_buttons["only"][0].set_active(True)
        self._show_person(None)

    def _on_list_came(self, username):

        row = self._rows.get(username)

        if row is not None:
            # Only their line: opening someone doesn't move the list
            self._update_person_row(row, self.similar_people.get_rarest_first().get(username))

    def _on_list_failed(self, username, is_offline):

        super()._on_list_failed(username, is_offline)

        if username == self.selected_username and is_offline:
            # Someone who opened by itself and has just left: the next one who's connected
            self._open_first_connected()

    @staticmethod
    def _create_empty_state(icon_name, _title_text, _text):
        # The same empty, waiting and error screens as the rest of the program
        state = StateView(icon_name)
        state.widget.sd_state = state
        return state.widget

    @staticmethod
    def _set_empty(box, title, text, icon_name=None):
        box.sd_state.show_empty(title, text, icon_name=icon_name)

    @staticmethod
    def _set_waiting(box, title, text):
        box.sd_state.show_waiting(title, text)

    # The artists of this round #

    def _get_artist_name(self, key):
        """An artist of your collection isn't among your Likes: its name comes from your folders."""

        if key in config.sections["souldigger"]["likes_names"]:
            return get_like_name(key)

        return self._searched_names.get(key) or get_like_name(key)

    def _update_artists(self):
        """The artists this round looks for, behind the button over the people."""

        names = config.sections["souldigger"]["likes_names"]

        # Likes saved before the names were remembered: the spelling of the artists you share
        if any(item not in names for item in config.sections["interests"]["likes"]):
            from pynicotine.gtkgui.sdprofile import get_own_top_artists  # pylint: disable=import-outside-toplevel

            # When the tags are still being read, this runs again when they are
            for artist, _count in get_own_top_artists(SEEDED_LIKES * 20, self._update_artists):
                key = like_key(artist)

                if key != artist and key in config.sections["interests"]["likes"]:
                    names[key] = " ".join(artist.split())

        has_likes = bool(config.sections["interests"]["likes"])
        has_artists = has_likes and bool(self._artists)

        while (child := self.artists_box.get_first_child()) is not None:
            self.artists_box.remove(child)

        for chip in self._artist_chips.values():
            # A tooltip shown over a chip that goes away stayed in the corner of the window
            chip.set_has_tooltip(False)
            chip.get_last_child().set_has_tooltip(False)

        self._artist_chips = {
            key: create_removable_chip(self._get_artist_name(key), _("Don't look for users by this artist"),
                                       self.on_remove_artist, key)
            for key in self._artists} if has_artists else {}

        for chip in self._artist_chips.values():
            self.artists_box.append(chip)

        self._update_waiting_artists()
        self._update_call_to_action()

        self.artists_label.set_label(ngettext("%s artist searched", "%s artists searched", len(self._artist_chips))
                                     % humanize(len(self._artist_chips)))
        self.artists_button.set_visible(has_likes)
        self.artists_box.set_visible(has_artists)
        self.artists_area.set_visible(not has_likes)
        parent = self.artists_flyout if has_likes else self.artists_area

        if self.add_row.get_parent() is not parent:
            if self.add_row.get_parent() is not None:
                self.add_row.get_parent().remove(self.add_row)

            parent.append(self.add_row)

        self.refresh_button.set_sensitive(has_likes)
        self.refresh_button.set_tooltip_text(
            _("Look with other artists of yours") if has_likes else _("Add some tastes to be able to look"))

    def _update_waiting_artists(self):
        """They're searched one at a time: the ones whose turn hasn't come are dimmed."""

        is_online = core.users.login_status != UserStatus.OFFLINE

        for key, chip in self._artist_chips.items():
            is_waiting = is_online and key in self._likes_to_search
            label = chip.get_first_child()

            if is_waiting:
                add_css_class(chip, "sd-waiting")
                label.set_tooltip_text(_("Its turn comes soon: artists are searched one at a time"))
            else:
                remove_css_class(chip, "sd-waiting")
                label.set_tooltip_text(None)

            label.set_has_tooltip(True)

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
        self.add_artist(item)

    def add_artist(self, name):
        """One you add by hand is searched at once, before the rest of the round."""

        key = like_key(name)

        if not key:
            return

        self._searched_names.setdefault(key, " ".join(name.split()))
        self.add_like(name)

        if core.users.login_status == UserStatus.OFFLINE:
            self._update_artists()
            return

        if not self._artists:
            self.on_refresh()

        self._nobody_found = False
        self._artists = [key] + [artist for artist in self._artists if artist != key]

        if key not in self._hidden_searches.values():
            self._likes_to_search = [key] + [artist for artist in self._likes_to_search if artist != key]

            if self._search_timer_id is not None:
                GLib.source_remove(self._search_timer_id)

            self._search_next_like()

        self._update_artists()
        self._update_people_empty()

    def on_remove_artist(self, _button, key):
        """The ✕ means one thing: don't look for people by this artist, now or in the next rounds."""

        remove_like(key)

        if key not in self._artists:
            self.similar_people.remove_like(key)
            self.similar_people.save()
            return

        self._artists = [artist for artist in self._artists if artist != key]
        self._likes_to_search = [artist for artist in self._likes_to_search if artist != key]

        for token in [token for token, artist in self._hidden_searches.items() if artist == key]:
            self._hidden_searches.pop(token)
            self._search_users.pop(token, None)
            self._search_patterns.pop(token, None)
            core.search.remove_hidden_search(token)

        self.similar_people.remove_like(key)
        self.similar_people.save()

        if not self._artists:
            self.on_refresh()
            return

        # After the click, so the button isn't destroyed while it's being clicked
        idle_add(self._update_artists)
        self._merge_people()

    def seed_likes(self, *_args):
        """The artists you share most are your Likes by themselves, and follow your shares. The ones you add by hand
        stay; the ones you remove don't come back by themselves."""

        from pynicotine.gtkgui.sdprofile import get_own_top_artists  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofile import own_artists_pending  # pylint: disable=import-outside-toplevel

        top_artists = get_own_top_artists(SEEDED_LIKES, self.seed_likes)

        if own_artists_pending() or not top_artists:
            # Called again when the tags have been read; with nothing shared (or not scanned yet), nothing changes
            return

        settings = config.sections["souldigger"]
        before = (settings["likes_auto_migrated"], list(settings["likes_auto"]), list(settings["likes_removed"]))

        if not settings["likes_auto_migrated"]:
            # "likes_seeded" from older versions also listed what was gone without anyone knowing why: only what is
            # still in your likes counts as having come by itself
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
            # Only when something changed, not every time Discover is shown
            config.write_configuration()

        if to_add or to_remove:
            self.on_refresh()

        self.own_library = None

    def on_likes_changed(self, *_args):
        self._update_artists()

    # Similar people #

    def on_map(self, *_args):

        # Your artists follow your shares; checked right after the first frame, not before it
        after_first_frame(self.container, self.seed_likes)

        if self._round_started_at is not None and time.monotonic() - self._round_started_at > ROUND_LIFETIME:
            # Back after a while: other artists of yours, and the list opens as the first time
            self._picked_by_you = False
            self.on_refresh()

        elif not self.similar_users:
            self.on_refresh()

        self._update_people_empty()

        if self.selected_username is not None:
            # There's only one profile view: a chat or Social may have taken it while you were away
            self.person_views.take_profile(self.selected_username)
            after_first_frame(self.container, self.window.sd_users.person_profile.return_focus)

        if self.selected_username is not None and self.people_list.get_selected_row() is None:
            self._show_person(None)

        self._open_first_connected()

        # The one you opened is always in sight in the list, also when the list was sorted again while you were away
        # (someone who downloads from you can end up far down)
        self._scroll_tries = 0
        idle_add(self._scroll_to_selected)

    # Who's connected, and who opens by itself #

    def _get_status(self, username):
        return core.users.statuses.get(username, self._statuses.get(username))

    def _is_connected(self, username):
        """None while we don't know."""

        status = self._get_status(username)

        if status is not None:
            return status != UserStatus.OFFLINE

        if self._failed_offline.get(username):
            return False

        # Someone who has just answered a search is there
        return True if username in self._answered else None

    def _request_missing_statuses(self):
        """Ask the server, once, who of the list is connected: one small message per person."""

        if core.users.login_status == UserStatus.OFFLINE:
            return

        for username in self._rows:
            if self._get_status(username) is None and username not in self._asked_statuses:
                self._asked_statuses.add(username)
                core.send_message_to_server(GetUserStatus(username))

                if self._status_timer_id is None:
                    self._status_timer_id = GLib.timeout_add_seconds(STATUS_WAIT, self._on_status_timeout)

    def _on_status_timeout(self):

        self._status_timer_id = None
        self._open_first_connected()
        return False

    def on_user_status(self, msg):

        row = self._rows.get(msg.username)

        if row is None:
            if msg.username in self._asked_people:
                self._statuses[msg.username] = msg.status

                if msg.status != UserStatus.OFFLINE:
                    self._merge_soon()
            return

        self._statuses[msg.username] = msg.status
        row.sd_avatar.set_status(msg.status)

        if msg.status != UserStatus.OFFLINE and self._failed_offline.pop(msg.username, False):
            # They're back: their list can be asked for again
            if msg.username == self.selected_username:
                self._retry_person(msg.username)
            else:
                self.libraries.pop(msg.username, None)

        self._open_first_connected()

    def _open_first_connected(self):
        """The page is never half empty: the first person of the list who's connected opens by itself, until you pick
        someone. Only when nobody is, the first one."""

        if not self.container.get_mapped() or not self._rows:
            return

        selected = self.selected_username

        if selected is not None and (
                self._picked_by_you or self._is_connected(selected) or self.libraries.get(selected)):
            return

        usernames = sorted(self._rows, key=self._order.get)
        connected = {username: self._is_connected(username) for username in usernames}
        username = next((username for username in usernames if connected[username]), None)

        if username is None and selected is None:
            if self._status_timer_id is not None and None in connected.values():
                # The answers are on their way
                return

            username = next((username for username in usernames if connected[username] is None), usernames[0])

        if username is None:
            return

        self._select_by_itself(self._rows[username])
        self._sort_people()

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
            # Right after entering, the list isn't laid out yet and this gave up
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
            # Your tastes follow your shares even if you never open Discover
            self.seed_likes()

        if msg.success and self.container.get_mapped():
            self.on_refresh()

    def on_server_disconnect(self, *_args):

        self._stop_searching()
        self._statuses.clear()
        self._asked_statuses.clear()
        self._asked_people.clear()
        self._answered.clear()

        for row in self._rows.values():
            row.sd_avatar.set_status(None)

        # "You're not connected" instead of still looking for people
        self._update_waiting_artists()
        self._update_people_empty()

    def on_refresh(self, *_args):

        self._load_downloaders()
        self._order.clear()

        if core.users.login_status == UserStatus.OFFLINE:
            self._merge_people()
            return

        self._nobody_found = False
        self._is_new_round = True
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
        self._forget_last_round()

        for item in config.sections["interests"]["likes"][:10]:
            core.interests.request_item_similar_users(item)

        self._restart_wait(10, self._on_nobody_found)
        return False

    def _forget_last_round(self):
        """The server's first answer in each round replaces those of the last one. Added up, the same people went up in
        the list each time you looked again, and those who had left never went away."""

        if self._is_new_round:
            self._is_new_round = False
            self._item_counts = {}
            self._item_likes = {}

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

    # Who downloads from you, and who shares your artists #

    def _load_downloaders(self):

        from pynicotine.gtkgui.sdprofile import DONE_RESULTS  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdcommon import get_database  # pylint: disable=import-outside-toplevel

        database = get_database()
        counts = {}

        for row in database.get_history("up") if database is not None else []:
            if row["result"] in DONE_RESULTS:
                counts[row["username"]] = counts.get(row["username"], 0) + 1

        self.downloaders = dict(sorted(counts.items(), key=lambda item: -item[1])[:TOP_DOWNLOADERS])
        self.sources = self.window.sd_users.get_suggestions(database)

    def _start_searching(self):

        self._stop_searching()
        self._forget_offline()
        self._artists = self._pick_artists()
        self._likes_to_search = list(self._artists)
        self._round_started_at = time.monotonic()
        self._num_searched = 0
        self._search_next_like()
        self._update_artists()

    def _forget_offline(self):
        """Each round asks again about the people of earlier ones: who was offline an hour ago may be back."""

        for username in [username for username, status in self._statuses.items() if status == UserStatus.OFFLINE]:
            del self._statuses[username]
            self._asked_statuses.discard(username)

        self._asked_people.clear()
        self._answered.clear()

    def _pick_artists(self):
        """A few artists from your whole collection each time, rarer ones first, and not the ones of the last rounds;
        your likes (public) don't change."""

        from pynicotine.gtkgui.sdprofile import get_own_top_artists  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofile import own_artists_pending  # pylint: disable=import-outside-toplevel

        settings = config.sections["souldigger"]
        names = settings["likes_names"]
        likes = [names.get(like) or _capitalize(like) for like in config.sections["interests"]["likes"]]
        own_artists = split_joint_artists(
            [artist for artist, _count in get_own_top_artists(None, self._on_own_artists_read)])
        self._lacks_own_artists = own_artists_pending() and len(own_artists) < 3 * SEARCHED_ARTISTS
        picked = pick_searched_artists(own_artists, likes, self.similar_people.artist_people,
                                       settings["discover_recent"], random.Random(),
                                       removed=settings["likes_removed"])

        for name in own_artists:
            # Also the artists of earlier rounds that the rows name
            self._searched_names.setdefault(like_key(name), name)

        for name in picked:
            self._searched_names[like_key(name)] = name

        return [like_key(name) for name in picked]

    def _on_own_artists_read(self):
        """A collection with its artists only in the tags: the first round had little more than your likes."""

        if self._lacks_own_artists and not self._picked_by_you and self.container.get_mapped():
            self.on_refresh()

    def _close_search(self, token):
        """An artist searched to the end: how many people share it says how rare it is, and the next rounds search the
        rarer ones more. One cut short isn't counted, or it would look rare."""

        like = self._hidden_searches.pop(token, None)
        users = self._search_users.pop(token, ())
        self._search_patterns.pop(token, None)

        if like is None:
            return

        core.search.remove_hidden_search(token)
        self.similar_people.artist_people[like] = len(users)

    def _stop_searching(self):

        if self._search_timer_id is not None:
            GLib.source_remove(self._search_timer_id)
            self._search_timer_id = None

        if self._is_searching():
            self.similar_people.save()

        for token in self._hidden_searches:
            core.search.remove_hidden_search(token)

        self._hidden_searches.clear()
        self._search_users.clear()
        self._search_patterns.clear()
        self._likes_to_search.clear()

    def _search_next_like(self):

        self._search_timer_id = None

        if not self._likes_to_search:
            return False

        like = self._likes_to_search.pop(0)
        self._num_searched += 1
        token = core.search.do_hidden_search(like)
        # Only what was really searched waits for the next rounds, not the ones you left before their turn
        settings = config.sections["souldigger"]
        settings["discover_recent"] = remember_searched(settings["discover_recent"], [like])

        if token is not None:
            self._hidden_searches[token] = like
            self._search_patterns[token] = get_artist_pattern(like)
            GLib.timeout_add_seconds(SEARCH_LIFETIME, self._end_search, token)

        if self._likes_to_search:
            self._search_timer_id = GLib.timeout_add_seconds(
                FIRST_SEARCH_INTERVAL if self._num_searched < FIRST_SEARCHES else SEARCH_INTERVAL,
                self._search_next_like)

        self._update_waiting_artists()
        return False

    def _end_search(self, token):

        self._close_search(token)

        if not self._is_searching():
            self.similar_people.save()

            if self.similar_users:
                # The people left out while there were artists to search
                self._merge_people()
            else:
                self._nobody_found = True
                self._update_people_empty()

        return False

    def _is_searching(self):
        return bool(self._hidden_searches or self._likes_to_search)

    def on_hidden_search_response(self, msg):

        like = self._hidden_searches.get(msg.token)
        username = msg.username

        if like is None or username == core.users.login_username:
            return

        self._answered.add(username)
        strength = get_match_strength(
            like, [file_data.path for file_data in (*msg.public_files, *msg.private_files)],
            self._search_patterns.get(msg.token))

        if not strength:
            # The words were in something else ("Aaron Taos" for "Taos")
            return

        users = self._search_users.setdefault(msg.token, set())
        users.add(username)
        self.similar_people.add(username, like, strength)

        if len(users) >= MAX_USERS_PER_SEARCH:
            # Enough: the network stops reading more answers to it
            self._close_search(msg.token)

        self._merge_soon()

    def _merge_soon(self):
        """The list is redone at most every 2 s, not at each of the hundreds of answers."""

        if self._merge_timer_id is None:
            self._merge_timer_id = GLib.timeout_add(2000, self._on_merge_timer)

    def _get_connected_people(self, points):
        """Who of those that share your artists can be in the list: whoever has answered now, and the best ones of
        earlier rounds that the server says are connected. It's asked about a few in each round, one small message per
        person."""

        connected = set()
        is_online = core.users.login_status != UserStatus.OFFLINE

        for username in sorted(points, key=points.get, reverse=True):
            status = self._get_status(username)

            if username in self._answered or username == self.selected_username:
                connected.add(username)

            elif status is not None:
                if status != UserStatus.OFFLINE:
                    connected.add(username)

            elif username in self._rows:
                # Already in the list, which asks for their status itself
                connected.add(username)

            elif is_online and username not in self._asked_people and len(self._asked_people) < MAX_ASKED_PEOPLE:
                self._asked_people.add(username)
                core.send_message_to_server(GetUserStatus(username))

        return connected

    def _on_merge_timer(self):

        self._merge_timer_id = None
        self._merge_people()
        return False

    def _merge_people(self):
        """Everyone found, best first: your artists they share count most, the rare ones more, then how much they
        download from you, then what the server said. Those with a similar score take turns by artist."""

        scores = {}

        for username, count in self._item_counts.items():
            scores[username] = count

        points = self.similar_people.get_points()
        connected = self._get_connected_people(points)

        for username, score in points.items():
            if username in connected or username in self.downloaders or username in self.sources:
                scores[username] = scores.get(username, 0) + score

        for username, count in self.downloaders.items():
            scores[username] = scores.get(username, 0) + min(count, 9)

        for username, (num_folders, _num_files, _last_at) in self.sources.items():
            scores[username] = scores.get(username, 0) + min(num_folders, 9)

        scores.pop(core.users.login_username, None)
        ranked = sorted(scores.items(), key=lambda item: -item[1])

        steps = [(username, int(score // POINTS_PER_STEP)) for username, score in ranked]
        artists = {username: matches[0] for username, matches in self.similar_people.get_rarest_first().items()}
        # Those who download from you, or you from them, always keep their place, however many share your artists, and
        # so does everyone in the list once you've picked someone in it
        kept = set(self.downloaders).union(self.sources)

        if self._picked_by_you and self.selected_username is not None:
            kept.update(username for username in self._order if username in scores)

        mixed = mix_by_artist(steps, artists, PEOPLE_PER_ARTIST if self._is_searching() else None, keep=kept)
        others = [username for username, _score in mixed if username not in kept]
        shown = kept.union(others[:max(MAX_PEOPLE - len(kept), 0)])
        self.similar_users = [item for item in mixed if item[0] in shown]

        if self.similar_users:
            self._nobody_found = False

        self._fill_people()

    def _update_people_empty(self):

        if config.sections["souldigger"]["discover_countries"] and self.similar_users:
            # The Country chip left nobody: say so, not "Looking for people…"
            self._set_empty(self.people_empty, _("Nobody from these countries"),
                            _("Nobody found is from these countries, or we don't know their country yet. "
                              "Pick other countries, or clear the chip."), "sd-filter-symbolic")

        elif core.users.login_status == UserStatus.OFFLINE:
            self._set_empty(self.people_empty, _("You're not connected"),
                            _("When you're connected, you'll see people with tastes like yours here."),
                            "sd-globe-symbolic")

        elif not config.sections["interests"]["likes"]:
            # The box above already asks for them
            self._set_empty(self.people_empty, _("Nobody found yet"),
                            _("Add a few artists or genres above."))
        elif self._nobody_found:
            self._set_empty(self.people_empty, _("Nobody found yet"),
                            _("Add more artists, or try again later."))
        else:
            self._set_waiting(self.people_empty, _("Looking for people…"),
                              _("Searching for people who share your artists, one artist at a time. "
                                "The first ones show up in a few seconds."))

    def on_similar_users(self, msg):

        users = [user.username for user in msg.users if user.username != core.users.login_username]

        if not users:
            if self._wait_timer_id is not None and (self._is_new_round or not self._item_counts):
                self._restart_wait(0, None)
                self._ask_each_like()
            return

        self._forget_last_round()

        for username in users:
            self._item_counts[username] = self._item_counts.get(username, 0) + 1

        self._restart_wait(0, None)
        self._merge_people()

    def on_countries_picked(self, codes):
        config.sections["souldigger"]["discover_countries"] = codes
        self._fill_people()

    def _get_people_countries(self):
        """How many of the people found are from each country (the ones we know)."""

        from pynicotine.gtkgui.sdstatsdata import get_user_country  # pylint: disable=import-outside-toplevel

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

        from pynicotine.gtkgui.sdstatsdata import get_user_country  # pylint: disable=import-outside-toplevel
        return (get_user_country(username) or "").upper() in codes

    def _fill_people(self):
        """Brings the list up to date. The rows of the people who stay are kept, so the place you're looking at, the
        chosen row and the keyboard focus don't move."""

        people = [username for username, _rating in self.similar_users if self._is_in_countries(username)]
        matches = self.similar_people.get_rarest_first()
        self._filling_people = True

        for username in set(self._rows).difference(people):
            self.people_list.remove(self._rows.pop(username))

        for username in people:
            row = self._rows.get(username)

            if row is None:
                row = self._rows[username] = self._create_person_row(username)

            self._update_person_row(row, matches.get(username))

        self._sort_people(people)

        for row in self._rows.values():
            if row.get_parent() is None:
                self.people_list.append(row)

        if self.selected_username in self._rows and self.people_list.get_selected_row() is None:
            self.people_list.select_row(self._rows[self.selected_username])

        self._filling_people = False
        self._update_people_empty()
        self._request_missing_stats()
        self._request_missing_statuses()

        if self.selected_username is None:
            # The box on the right says "Pick someone" only when there's someone to pick
            self._fill_folders()

        if self.selected_username is not None and self.people_list.get_selected_row() is None:
            # Someone who's no longer in the list (a new search of people found others) mustn't stay open on the right:
            # it always shows someone of the list, or nobody
            self._show_person(None)

        self._open_first_connected()

    def _sort_people(self, people=None):
        """people: everyone in the list, best first. Once you've picked someone, the ones already in the list keep their
        place and the new ones go after them; before, whoever opened by itself is the first."""

        if people is None:
            people = sorted(self._rows, key=self._order.get)

        if self.selected_username is not None:
            if self._picked_by_you:
                people = sorted(people, key=lambda username: self._order.get(username, len(self._order)))
            else:
                people = sorted(people, key=lambda username: username != self.selected_username)

        self._order = {username: index for index, username in enumerate(people)}
        self.people_list.invalidate_sort()

    def _create_person_row(self, username):

        from pynicotine.gtkgui.sdlistdetail import picture_row_box  # pylint: disable=import-outside-toplevel

        row = Gtk.ListBoxRow()
        row.sd_username = username
        add_person_menu(row, self.window.application, lambda: username)
        # The avatar of the chat, with their status when we know it
        row.sd_avatar = PersonAvatar(username, size="small")
        row_content, box, top = picture_row_box(row.sd_avatar.widget)
        row.set_child(row_content)
        name = Gtk.Label(label=username, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(name, "sd-person-name")
        top.append(name)
        row.sd_name_label = name
        row.sd_reason = ""
        row.sd_logo = Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah"), visible=False)
        top.append(row.sd_logo)

        # No coloured badge on the row: it could only say something for the people whose list you'd opened. The grey
        # line under the name says why each one is here, as the last message under a conversation
        row.sd_reason_label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(row.sd_reason_label, "sd-t2")
        box.append(row.sd_reason_label)
        return row

    def _update_person_row(self, row, matches):
        """matches: your artists they share, the rarest first."""

        username = row.sd_username
        row.sd_logo.set_visible(username in core.users.souldigger_users)
        row.sd_avatar.set_status(self._get_status(username))
        row.sd_reason_is_fallback = False

        common_artists = self.common_artists.get(username)
        item_likes = self._item_likes.get(username)
        num_downloads = self.downloaders.get(username, 0)
        names = config.sections["souldigger"]["likes_names"]

        if common_artists or matches:
            # Said the same way before and after opening their folders, and as in their profile
            if common_artists:
                artists = common_artists[:4]
                num_artists = len(common_artists)
            else:
                # "Parov Stelar" as on the chips, not "parov stelar"
                artists = [self._get_artist_name(like) for like in matches[:3]]
                num_artists = len(matches)

            reason = ngettext("%(num)s artist in common: %(names)s", "%(num)s artists in common: %(names)s",
                              num_artists) % {"num": humanize(num_artists), "names": ", ".join(artists)}

        elif item_likes:
            # Soulseek said which of your likes they share: say it, not just "By Likes"
            liked = [names.get(item) or _capitalize(item) for item in item_likes]
            reason = _("Also likes: %s") % ", ".join(liked[:4])

        elif username in self.sources:
            num_folders, num_files, last_at = self.sources[username]

            if num_folders > 1 or num_files == 1:
                reason = ngettext("You downloaded %(num)s folder from them", "You downloaded %(num)s folders from them",
                                  num_folders) % {"num": humanize(num_folders)}
            else:
                reason = ngettext("You downloaded %(num)s file from them", "You downloaded %(num)s files from them",
                                  num_files) % {"num": humanize(num_files)}

            if last_at:
                reason = f"{reason} · {format_time_ago(last_at)}"

        elif num_downloads:
            reason = ngettext("Has downloaded %s file from you", "Has downloaded %s files from you",
                              num_downloads) % humanize(num_downloads)
        else:
            # The server only says they're alike, and their artists come once you open their list. The same sentence on
            # almost every row would say nothing: what we know (the files they share, as in Users) tells them
            # apart
            reason = self._get_shares_text(username) or _("Likes some of the same things as you")
            row.sd_reason_is_fallback = True

        self._set_reason(row, reason)

    @staticmethod
    def _set_reason(row, reason):
        """Why they're here, or that you banned them, as in the conversations."""

        from pynicotine.gtkgui.sdusers import update_banned_name  # pylint: disable=import-outside-toplevel

        row.sd_reason = reason
        is_banned = update_banned_name(row.sd_name_label, row.sd_username)
        row.sd_reason_label.set_text(_("Banned by you") if is_banned else reason)
        (add_css_class if is_banned else remove_css_class)(row.sd_reason_label, "sd-banned-line")

    def _get_shares_text(self, username):
        """The grey line of Users ("They share 3,100 files"), or None while we don't know it."""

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
        """Ask the server, once, how many files the first people of the list share, so their grey line can say it
        instead of the same sentence on every row. One small message per person, as Soulseek does for the people
        in a room; at most 50."""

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
        """The files someone shares arrive after their row: the grey line says it then."""

        row = self.people_list.get_row_at_index(0)

        while row is not None:
            if getattr(row, "sd_username", None) == msg.username and getattr(row, "sd_reason_is_fallback", False):
                if msg.stats is not None and msg.stats.num_files:
                    self._num_files[msg.username] = msg.stats.num_files

                text = self._get_shares_text(msg.username)

                if text:
                    self._set_reason(row, text)
                break

            row = row.get_next_sibling()

    def on_ban_changed(self, *_args):

        row = self.people_list.get_row_at_index(0)

        while row is not None:
            if getattr(row, "sd_name_label", None) is not None:
                self._set_reason(row, row.sd_reason)

            row = row.get_next_sibling()

    def on_person_selected(self, _list_box, row):

        if row is None or self._filling_people:
            return

        self._picked_by_you = not self._picking_by_itself
        self._show_person(row.sd_username)

    def on_person_activated(self, _list_box, row):

        if not self.person_column.get_visible():
            # In a narrow window, the one you clicked takes the place of the list
            self.window.sd_chrome.chat_sidebar.narrow.show_detail()
            return

        core.privatechat.show_user(row.sd_username)

    # Their library #

    def _show_person(self, username):

        if username != self.selected_username:
            self._selected_folder = None
            self._open_copies.clear()

        self.selected_username = username
        has_person = username is not None
        self.show_person_card()
        self.albums_header.set_visible(has_person)

        # "Records you don't have | You both have it" only once there is something to compare
        self.view_tabs.set_visible(False)

        if not has_person:
            # The standard empty screen, nothing on top
            self._fill_folders()
            return

        # Their short profile on top, the same view as beside a chat (it asks for their profile, as there)
        self.person_views.take_profile(username)

        self._ask_for_list(username)
        self._fill_folders()

    def _fill_folders(self):

        self._filling_folders = True
        self._fill_folder_rows()
        self._filling_folders = False
        entry = self.record_list.get_selected()

        if entry is None:
            comparison = self.comparisons.get(self.selected_username)
            self.record_songs.show_record(None, has_records=bool(
                comparison and self._filter_records(comparison["records"][self.view])))
        else:
            self.on_record_selected(entry)

    def _fill_folder_rows(self):

        self.record_list.show(self._get_entries(), self._selected_folder, self.selected_username)
        self.record_list.allow_asking()

    def _get_entries(self):  # pylint: disable=too-many-return-statements
        """The rows of the list, with none the state that says why."""

        entries = []
        username = self.selected_username
        self._update_lossless_chip(bool(self.comparisons.get(username) and any(
            self.comparisons[username]["records"].values())))

        # When the list on the left says why it's empty (looking for people, nobody found, not connected), this box says
        # nothing more, as in Rooms
        self.folders_state.widget.set_visible(username is not None or self.people_list.get_row_at_index(0) is not None)

        if username is None:
            self.folders_state.show_empty(
                _("Pick someone on the left"),
                _("You'll see what they have that you don't, and what you have in common."), "sd-users-symbolic")
            return entries

        if username not in self.libraries:
            # A list is coming, so the grey rows of Browse and Search, and the title says it once
            self.folders_state.show_waiting(
                elide_before_name(_("Asking for %s's list…") % username, username),
                _("A long list can take a minute."), skeleton=True)
            return entries

        comparison = self.comparisons.get(username)

        if comparison is None:
            # The same words as their Folders and "Why isn't it downloading?"
            from pynicotine.gtkgui.sdstatus import show_unreachable  # pylint: disable=import-outside-toplevel

            show_unreachable(self.folders_state, username, self._failed_offline.get(username, False),
                             lambda: self._retry_person(username))
            return entries

        if not comparison["only"] and not comparison["common"]:
            # Not "You already have all their records": there are none
            self._show_no_records(username)
            return entries

        self.view_tabs.set_visible(True)

        records = {view: self._filter_records(copies) for view, copies in comparison["records"].items()}

        for view, (_button, label, count) in self.view_buttons.items():
            # "You both have it 29" counts records. "Records you don't have": their name is already on top, and it's
            # what you look for here
            label.set_text(_("Records you don't have") if view == "only" else _("You both have it"))
            count.set_text(humanize(len(records[view])))
            count.set_visible(bool(records[view]))

        items = [item for copies in records[self.view] for item in copies]
        folders = {item["folder"] for item in items}

        if records[self.view] and self._selected_folder not in folders:
            # The first one opens by itself, so its songs are already there. One you had folded stays folded
            first = next((copies for copies in records[self.view]
                          if copies[0].get("order", 0) not in self._collapsed_groups or self.view == "common"), None)

            if first is not None:
                self._selected_folder = first[0]["folder"]

                if len(first) > 1:
                    self._open_copies.add(first[0]["copies_key"])

        # Folders of the same name in different places would look like the same row ten times: when a name
        # repeats, its row also says where it is
        self._find_repeated_names(records[self.view])

        if not items:
            if comparison[self.view]:
                self._show_no_lossless(len(comparison["records"][self.view]))
            elif self.view == "only":
                self.folders_state.show_empty(
                    _("Nothing new"), _("You already have all their records."), "sd-sparkle-symbolic")
            else:
                self.folders_state.show_empty(_("No albums in common"), "", "sd-heart-symbolic")

        if self.view == "common":
            self._add_records(entries, username, records["common"])
            return entries

        # Grouped by why we show them, with a header you can fold, instead of "Why:" on every row
        # The groups are records, so they say "by"
        for order, group_title in ((0, _("By artists you like")), (1, _("By artists you also have")),
                                   (2, _("By artists new to you"))):
            group = [copies for copies in records["only"] if copies[0]["order"] == order]

            if not group:
                continue

            self._add_group(entries, order, group_title, len(group))

            if order not in self._collapsed_groups:
                self._add_records(entries, username, group)

        return entries

    def _show_no_records(self, username):
        """Their list came without music. The same words as in Following."""

        from pynicotine.gtkgui.sdstatus import describe_empty_list  # pylint: disable=import-outside-toplevel

        library = self.libraries[username]

        if library["public"] or library["private"]:
            self.folders_state.show_empty(_("There's no music in their folders"), icon_name="sd-folder-symbolic")
            return

        title, text = describe_empty_list(username)
        self.folders_state.show_empty(title, text, icon_name="sd-folder-symbolic", button_label=_("Try again"),
                                      callback=lambda: self._retry_person(username))

    def on_view_toggled(self, button, _pspec, view):
        if button.get_active():
            self.view_tabs.call_when_there(lambda: self._show_view(view))

    def _show_view(self, view):
        self.view = view
        self._fill_folders()
