# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Someone else's profile, the same wherever it's shown (sdpersoncard), with the shape of the card of your own.

Who they are and their numbers, what they wrote, the artists you have in common, the albums they recommend, and what's
between you two (what each has downloaded from the other, your private rating and note)."""

import threading
import time

from collections import Counter

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.widgets import sdhere
from pynicotine.gtkgui.widgets.sdclamp import form_field
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdfollowicon import FollowIcon
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import ChoiceBox
from pynicotine.gtkgui.widgets.sdpersonpicture import get_picture
from pynicotine.gtkgui.widgets.sdrelease import release_children
from pynicotine.gtkgui.sdpersoncard import corner_button
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdprofile import _section
from pynicotine.gtkgui.sdprofile import chips
from pynicotine.gtkgui.sdprofile import create_only_you
from pynicotine.gtkgui.sdprofile import no_picture
from pynicotine.gtkgui.sdprofile import rule_row
from pynicotine.gtkgui.sdprofile import section_header
from pynicotine.gtkgui.sdprofile import sections_grid
from pynicotine.gtkgui.sdprofile import long_text
from pynicotine.gtkgui.sdprofile import collection_blocks
from pynicotine.gtkgui.sdprofileheader import PICTURE_SIZE
from pynicotine.gtkgui.sdprofileheader import create_artist_chips
from pynicotine.gtkgui.sdprofileheader import create_name_label
from pynicotine.gtkgui.sdprofileheader import create_profile_header
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdtastes import guess_library_artists
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sddates import format_date_ago
from pynicotine.sddates import format_when
from pynicotine.search import SearchMode
from pynicotine.sdsongs import count_songs
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_speed
from pynicotine.utils import humanize


def get_browsed_folders(username, users_view=None):
    """{folder path: [file names]} of their list, if you've browsed it, or if Following or Discover already asked
    for it; None if not."""

    browsed_user = core.userbrowse.users.get(username) if core.userbrowse is not None else None
    folders = {}

    if browsed_user is not None and browsed_user.num_files:
        for shared_folders in (browsed_user.public_folders, browsed_user.private_folders):
            for folder_path, files in shared_folders.items():
                folders.setdefault(folder_path, []).extend(file_data.path for file_data in files)

        return folders

    library = users_view.get_library(username) if users_view is not None else None

    if not library:
        return None

    for key in ("public", "private"):
        for folder_path, files in library.get(key, ()):
            folders.setdefault(folder_path, []).extend(file_data.path for file_data in files)

    return folders or None


MANY_FOLDERS = 3000   # a list with more is read in a thread: some have half a million files

_ARTIST_COUNTS = {}   # username: (size of their list, files per artist), for the last few people
_COUNTING = {}        # username: size of the list that a thread is reading


def _get_list_size(username, users_view):
    """(folders, files) of the list of get_browsed_folders(), without going through it, or None."""

    browsed_user = core.userbrowse.users.get(username) if core.userbrowse is not None else None

    if browsed_user is not None and browsed_user.num_files:
        return len(browsed_user.public_folders) + len(browsed_user.private_folders), browsed_user.num_files

    library = users_view.get_library(username) if users_view is not None else None

    if not library:
        return None

    folders = [files for key in ("public", "private") for _folder_path, files in library.get(key, ())]
    return (len(folders), sum(map(len, folders))) if folders else None


def _count_artists(folders):
    """The same rules as your own artists: "Artist - Album", or the folder above if it can be an artist (never "[VA]",
    "OST", a genre such as "jazz", nor a folder with everything they have)."""

    # Only the music: "Books\\Isaac Asimov" isn't an artist they share
    num_songs = {folder_path: count_songs(files) for folder_path, files in folders.items()}
    num_songs = {folder_path: count for folder_path, count in num_songs.items() if count}
    counts = Counter()

    for folder_path, artist in guess_library_artists(num_songs).items():
        if artist:
            counts[artist] += num_songs[folder_path]

    return counts


def _keep_artist_counts(username, size, counts):

    _ARTIST_COUNTS.pop(username, None)
    _ARTIST_COUNTS[username] = (size, counts)

    while len(_ARTIST_COUNTS) > 10:
        del _ARTIST_COUNTS[next(iter(_ARTIST_COUNTS))]


def get_artist_counts(username, users_view=None, callback=None):
    """Files per artist in their list, if you've browsed it: the folder above each album. A long list is read in a
    thread: None for now, and callback(username) when it's done."""

    size = _get_list_size(username, users_view)

    if size is None:
        return None

    known_size, counts = _ARTIST_COUNTS.get(username, (None, None))

    if known_size == size:
        _keep_artist_counts(username, size, counts)
        return counts

    if size[0] < MANY_FOLDERS or callback is None:
        counts = _count_artists(get_browsed_folders(username, users_view) or {})
        _keep_artist_counts(username, size, counts)
        return counts

    if _COUNTING.get(username) != size:
        folders = get_browsed_folders(username, users_view)
        _COUNTING[username] = size

        def on_counted(counts):
            if _COUNTING.get(username) == size:
                del _COUNTING[username]
                _keep_artist_counts(username, size, counts)
                callback(username)

        threading.Thread(target=lambda: call_from_thread(on_counted, _count_artists(folders)),
                         name="DigsikahCountArtists", daemon=True).start()

    return None


def find_folder_by_title(folders, title):
    """A folder they recommend, from its name as their profile says it: "Artist - Album", "Album" or
    "Artist - Album - CD1"."""

    wanted = title.strip().lower()
    # The artist can come from their tags, and not be in the names of the folders
    without_artist = wanted.partition(" - ")[2].strip()
    found = []

    for folder_path in folders:
        parts = [part for part in folder_path.lower().split("\\") if part]
        names = {" - ".join(parts[-num_parts:]) for num_parts in (1, 2, 3)}

        if parts and wanted in names:
            return folder_path

        if without_artist and without_artist in names:
            found.append(folder_path)

    return found[0] if len(found) == 1 else None


def _skeleton_value(width=56, halign=Gtk.Align.END):
    """A short grey bar that pulses where a number will go, as the rows of the lists."""

    bar = Gtk.Box(valign=Gtk.Align.CENTER, halign=halign, accessible_role=Gtk.AccessibleRole.PRESENTATION)
    bar.set_size_request(width, -1)
    add_css_class(bar, "sd-skeleton-bar")
    return bar


MAX_ARTIST_CHIPS = 12
MAX_OTHER_ARTISTS = 20  # by their name, over how many more there are
MAX_WISH_MATCHES = 4


class PersonProfileView:

    CARD_WIDTH = 320  # the narrowest place it's shown in with all it has (PersonColumns)
    HEAD_MAX_HEIGHT = 560  # the short head over their albums, in a narrow card
    ANSWER_TIMEOUT = 20  # seconds without their profile before we say they didn't answer

    def __init__(self, users_view):

        self.users_view = users_view
        self.username = None
        self.user_info = {}  # username: (num_upload_slots, num_queued_uploads, slot_available)
        self.interests = {}  # username: their "I like" list on Soulseek, in their order
        self._asked_at = {}  # username: when we asked for their profile
        self._folders_button = None
        self._left_from_folders = None  # whose Folders you opened from here, to come back to its button
        self._asked_offline = set()  # asked while they were offline, to ask again when they connect
        self._answer_timer = None
        self._built_username = None
        self._note_entry = None
        self._note_button = None
        self._is_editing_note = False
        self._shown_follow_state = None  # (username, if you follow them) in the button: when it changes, its icon moves
        self._waiting_ring = None  # kept while the card is built again, or it would start over each time, unseen
        self._open_about = None  # whose whole text you're reading: a new status or their numbers don't fold it

        # The column scrolls by itself beside their folders. Over them, it's as tall as it needs (PersonColumns)
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        add_css_class(self.widget, "sd-own-profile")
        self.page_box = self._create_page_box()
        self.page_box.set_valign(Gtk.Align.START)
        self.scrolled = Gtk.ScrolledWindow(child=self.page_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           propagate_natural_height=True, vexpand=True)
        # What's rarely used, in the corner, out of the way of the buttons under the name
        self.more_button = corner_button("sd-more-symbolic", _("More"), None)
        add_css_class(self.more_button, "sd-over-band")
        self.widget.append(Gtk.Overlay(child=self.scrolled, vexpand=True))
        self.widget.get_first_child().add_overlay(self.more_button)

    @staticmethod
    def _create_page_box():

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)

        for css_class in ("sd-profile-card", "sd-profile-left", "sd-own-sheet", "sd-person-sheet"):
            add_css_class(box, css_class)

        return box

    # Showing #

    def show(self, username):

        if username != self.username:
            self._is_editing_note = False
            self._open_about = None

        self.username = username

        if core.users.login_status != UserStatus.OFFLINE:
            self.ask(username)
            # Asked while they're offline, nothing will come; asked again when they connect (refresh)
            self._asked_offline.discard(username)

            if self._is_known_offline(username):
                self._asked_offline.add(username)

            # If no answer comes, say so instead of waiting for ever
            if self._answer_timer is not None:
                GLib.source_remove(self._answer_timer)

            self._answer_timer = GLib.timeout_add_seconds(self.ANSWER_TIMEOUT + 1, self._on_answer_timeout)

        self.refresh()

    def ask(self, username):
        """Their picture, text, upload slots and country."""

        core.userinfo.show_user(username, refresh=True, switch_page=False)

        if username not in core.users.countries:
            # The country comes from their address, as in the rooms
            core.users.request_ip_address(username)

        self._asked_at[username] = time.monotonic()

    def on_server_login(self):
        """What was asked before you lost the connection isn't coming."""
        self._asked_at.clear()

    def refresh(self):

        username = self.username

        if not username:
            return

        note_position = None

        if self._built_username == username and self._is_in_note():
            if self._note_entry.get_text() != self._note_entry.sd_saved_text:
                # Typing the note: a new status or their numbers wait until you leave it, not to lose what you wrote
                return

            note_position = self._note_entry.get_position()

        if username not in self.users_view.descriptions and core.users.login_status != UserStatus.OFFLINE:
            if self._is_known_offline(username):
                self._asked_offline.add(username)

            elif username in self._asked_offline or username not in self._asked_at:
                # They've just connected, or you have: ask for what couldn't come before
                self.show(username)
                return

        self._built_username = username

        if self._waiting_ring is not None and self._waiting_ring.get_parent() is not None:
            # It may be used again: what goes is taken apart
            self._waiting_ring.get_parent().remove(self._waiting_ring)

        release_children(self.page_box)
        database = get_database()
        person = database.get_person(username) if database is not None else None

        description = self.users_view.descriptions.get(username)

        from pynicotine.sdprofiletext import split_profile_text  # pylint: disable=import-outside-toplevel
        description, blocks = split_profile_text(description or "")
        city = (blocks.get("city") or [""])[0]

        self._note_entry = self._note_button = None
        self._build(username, description, blocks, city, person, database)

        if note_position is not None and self._note_entry is not None:
            # You were in the note without having typed anything yet
            self._note_entry.grab_focus_without_selecting()
            self._note_entry.set_position(note_position)

    def _is_in_note(self):

        root = self.widget.get_root()
        focus = root.get_focus() if root is not None else None
        return self._note_entry is not None and focus is not None and focus.is_ancestor(self._note_entry)

    # Who they are #

    def _get_status_line(self, username, city="", extra=None, status=None, says_online=True):
        """("Barcelona, Spain · Online now", its tooltip or None). status: only for yourself, that nobody watches.
        says_online: False where the dot beside their name says it."""

        users_view = self.users_view

        if status is None:
            status = users_view._get_status(username)  # pylint: disable=protected-access

        # While you're not connected, "Reconnecting…" instead of a status nobody knows
        from pynicotine.gtkgui.sdstatus import describe_person_status  # pylint: disable=import-outside-toplevel
        status_text = describe_person_status(status, getattr(users_view, "window", None))

        if (status == UserStatus.OFFLINE and core.souldigger is not None
                and core.users.login_status != UserStatus.OFFLINE):
            # Only what this program saw, for the people you follow
            last_seen = core.souldigger.get_last_seen(username)

            if last_seen:
                status_text = _("Last seen %s") % format_when(last_seen)

        if status == UserStatus.ONLINE and not says_online:
            status_text = None

        # "Barcelona, Spain · Online now": the country from their address, the city if they wrote it. If they're offline
        # now, the last country we saw them connect from
        country_code = core.users.countries.get(username) or (
            core.souldigger.get_country(username) if core.souldigger is not None else None)
        country = core.network_filter.COUNTRIES.get(country_code) if country_code else None
        place = ", ".join(part for part in (city, country) if part)
        place = format_country(country_code, place) if country else place  # "🇪🇸 Barcelona, Spain"
        status_text = " · ".join(part for part in (place, status_text, extra) if part)
        tooltip = _("The country comes from their address. With a VPN it may be another one.") if country_code else None
        return status_text, tooltip

    def get_whole_line(self, username):
        """Where they are and their numbers in one line, for the header of their folders: (text, tooltip or None)."""

        from pynicotine.sdprofiletext import split_profile_text  # pylint: disable=import-outside-toplevel

        _description, blocks = split_profile_text(self.users_view.descriptions.get(username) or "")
        text, tooltip = self._get_status_line(username, (blocks.get("city") or [""])[0])
        parts, details = self._get_numbers(username)
        return " · ".join(part for part in (text, *parts) if part), "\n".join(
            part for part in (*details, tooltip) if part) or None

    def _get_header_line(self, username, city):
        """Over their albums, only what helps to download from them: "800 kB/s · a free slot". That they're online is in
        the dot of their picture, and their files, beside their name in the list. The rest is in the tooltip."""

        text, tooltip = self._get_status_line(username, city)
        parts, details = self._get_numbers(username)
        numbers = " · ".join(self._get_numbers(username, has_files=False)[0])
        status = self.users_view._get_status(username)  # pylint: disable=protected-access

        if not numbers or status == UserStatus.OFFLINE:
            return text, "\n".join(part for part in (" · ".join(parts), *details, tooltip) if part) or None

        return numbers, "\n".join(part for part in (" · ".join((text, *parts[:1])), *details, tooltip) if part)

    def get_picture(self, username):
        """Their picture, the last one they sent if they're offline, or None if they have none or it can't be read."""

        picture_bytes = get_picture(username)

        if not picture_bytes:
            return None

        try:
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(picture_bytes))
        except GLib.Error:
            return None

        picture = Gtk.Picture(paintable=texture, can_shrink=True, content_fit=Gtk.ContentFit.COVER)
        picture.sd_key = hash(picture_bytes)
        picture.sd_source = picture_bytes
        add_css_class(picture, "sd-profile-picture")
        return picture

    def show_head(self, head, username, first_moment, is_whole):
        """Who they are in the header of their conversation. Beside their card, only what the card doesn't say: when you
        started talking. is_whole: the card isn't on screen."""

        first_text = _("First message: %s") % format_date_ago(first_moment) if first_moment else None
        line = (first_text or "", None)
        picture = None

        if is_whole:
            from pynicotine.sdprofiletext import split_profile_text  # pylint: disable=import-outside-toplevel

            _description, blocks = split_profile_text(self.users_view.descriptions.get(username) or "")
            line = self._get_status_line(username, (blocks.get("city") or [""])[0], first_text)
            picture = self.get_picture(username)

        head.show_person(username, status=self.users_view._get_status(username),  # pylint: disable=protected-access
                         line=line, picture=picture)
        head.avatar.widget.set_visible(is_whole)
        head.info_label.set_visible(bool(line[0]))

    # The card #

    def _build(self, username, description, blocks, city, person, database):
        """In the order of your own: who they are, what they say, the music you have in common and the one they
        recommend. After a line, what's between you two. What has nothing to say isn't there."""

        pane = self.get_chat_pane()
        is_short = getattr(pane, "sd_short", False)
        only_header = is_short and getattr(pane, "sd_only_header", False)
        self.more_button.set_visible(not is_short)
        shows_whole = not is_short or pane.sd_shows_profile
        self.scrolled.set_max_content_height(-1 if shows_whole else round(self.HEAD_MAX_HEIGHT * get_ui_scale()))

        if is_short:
            # In a narrow card their albums need the room: who, in the header of the card, then their numbers and the
            # artists they share most. Their name brings the rest in place of the albums
            line = self._get_header_line(username, city) if only_header else self._get_status_line(username, city)
            pane.head.show_person(
                username, status=self.users_view._get_status(username),  # pylint: disable=protected-access
                line=line, picture=self.get_picture(username),
                buttons=self._build_buttons(username))

            if only_header and not shows_whole:
                # Nothing under it: their albums have all the height
                return

        if not shows_whole:
            self._fill_card(self.page_box, None, [self._build_numbers(username), *self._build_artists(username)])
            return

        header = None

        if is_short:
            who = [] if only_header else [self._build_numbers(username)]
        else:
            self.users_view.update_more_menu(username)
            self.users_view.more_menu.set_menu_button(self.more_button)
            buttons = self._build_buttons(username)
            buttons.set_halign(Gtk.Align.START)
            who = [buttons]
            header = self._build_header(
                username, self._get_status_line(username, city, says_online=False),
                self.users_view._get_status(username),  # pylint: disable=protected-access
                self.get_picture(username), self._build_number_lines(username))

        folders = get_browsed_folders(username, self.users_view)
        self._fill_card(
            self.page_box, header,
            [*who, self._build_about(username, description), *self._build_texts(blocks),
             self._build_wish_matches(folders), *self._build_artists(username),
             self._build_recommended(blocks.get("recommended"), folders)],
            [self._build_between(username, person, database), self.users_view.build_sent_requests(username)])

    @staticmethod
    def _fill_card(box, header, *groups):
        """The header with the band, if there's one, and each group after a line. A block with nothing to say is
        None."""

        if header is not None:
            box.append(header)

        for blocks in groups:
            blocks = [block for block in blocks if block is not None]

            if not blocks:
                continue

            if box.get_first_child() is not None:
                box.append(Gtk.Separator())

            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
            add_css_class(body, "sd-profile-body")
            box.append(body)

            for block in blocks:
                body.append(block)

    def _build_texts(self, blocks):
        """What they wrote about themselves, besides the text."""

        sections = None

        if blocks.get("sections"):
            sections = _section(spacing=4)
            sections.append(section_header(_("More about them")))
            sections.append(sections_grid(blocks["sections"]))

        return [sections] + [build(blocks[kind]) if blocks.get(kind) else None for kind, build in (
            ("rules", self._build_rules), ("collection", self._build_collection), ("wishes", self._build_wishes))]

    def point_at_picture(self):
        """You asked for someone who is already in front of you."""
        # On their card or, with the card closed, in the header over their albums
        sdhere.beat_inside(self.users_view.following_page.container, "sd-identity-picture")

    @staticmethod
    def _build_header(username, line, status, picture, number_lines=()):
        """Their picture over the band and, beside it, their name and what's known of them, as in your own profile."""

        from pynicotine.gtkgui.sdpicturedialog import PictureFrame  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import banned_badge  # pylint: disable=import-outside-toplevel

        badge = banned_badge(username)
        frame = PictureFrame(picture, PICTURE_SIZE) if picture is not None else no_picture(
            username, size=PICTURE_SIZE)[0]
        add_css_class(frame, "sd-identity-picture")

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        name_row = Gtk.Box(spacing=8)
        name_row.append(create_name_label(username))

        if badge is not None:
            # The badge goes under their name, instead of whether they're online
            add_css_class(frame, "sd-banned-picture")
        else:
            dot = Gtk.Box(valign=Gtk.Align.CENTER)

            if status == UserStatus.ONLINE:
                dot.set_tooltip_text(_("Online now"))  # it isn't written under their name

            add_css_class(dot, "sd-status-dot")
            add_css_class(dot, {UserStatus.ONLINE: "sd-status-online", UserStatus.AWAY: "sd-status-away"}.get(
                status, "sd-status-offline"))
            # Not known yet: nothing instead of "offline", which can be wrong, and the name doesn't move when it's known
            dot.set_opacity(int(status is not None))
            name_row.append(dot)

        texts.append(name_row)
        lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(lines, "sd-profile-lines")
        texts.append(lines)
        text, tooltip = line

        if text:
            label = new_label(text, css_classes=("sd-t2",), wrap=True)
            label.set_tooltip_text(tooltip)
            lines.append(label)

        for number_line in number_lines:
            lines.append(number_line)

        if core.souldigger is not None and core.souldigger.uses_souldigger(username):
            # In words, since there's room: here's where you learn what the logo beside a name means in the lists
            program_row = Gtk.Box(spacing=8)
            program_row.append(new_label(_("Uses Digsikah"), css_classes=("sd-t2",)))
            mark = Gtk.Image(icon_name="sd-logo-symbolic", accessible_role=Gtk.AccessibleRole.PRESENTATION)
            add_css_class(mark, "sd-users-mark")
            program_row.append(mark)
            lines.append(program_row)

        if badge is not None:
            badge.set_halign(Gtk.Align.START)
            texts.append(badge)

        return create_profile_header(frame, getattr(picture, "sd_source", None), username, texts)

    def _get_own_tastes(self):
        """The artists you share and what you like, normalized: the same ones Discover compares with."""

        from pynicotine.gtkgui.sddiscover import _get_own_library, _normalize  # pylint: disable=import-outside-toplevel

        discover_page = getattr(self.users_view, "discover_page", None)

        if discover_page is None:
            own_artists, _own_albums = _get_own_library()
        else:
            if discover_page.own_library is None:
                discover_page.own_library = _get_own_library()

            own_artists, _own_albums = discover_page.own_library

        return set(own_artists) | {_normalize(like) for like in config.sections["interests"]["likes"]}

    def _build_artists(self, username):
        """The artists you have in common, from what they share or, before you open their folders, from what they say
        they like. With nothing in common, the ones they share most."""

        from pynicotine.gtkgui.sddiscover import _normalize, get_like_name  # pylint: disable=import-outside-toplevel

        counts = get_artist_counts(username, self.users_view, callback=self._on_artists_counted)

        if counts:
            artists = [artist for artist, _count in counts.most_common()]
            title = _("Artists they share most")
        else:
            # The server only knows them in lower case
            artists = [get_like_name(like) for like in self.interests.get(username, []) if like.strip()]
            title = _("They like")

        if not artists:
            return []

        own_tastes = self._get_own_tastes()
        # "System of a Down" and "System Of A Down" are the same: the way they write it most
        by_name = {}

        for artist in artists:
            by_name.setdefault(_normalize(artist), artist)

        artists = list(by_name.values())
        common = [artist for name, artist in by_name.items() if name in own_tastes]

        if not common:
            return [self._build_chips(title, artists[:MAX_ARTIST_CHIPS], has_initials=bool(counts))]

        if counts:
            common_title = ngettext("%s artist in common", "%s artists in common", len(common)) % humanize(len(common))
        else:
            common_title = _("In common")

        return [self._build_chips(
            common_title, common[:MAX_ARTIST_CHIPS], common[MAX_ARTIST_CHIPS:], has_initials=bool(counts))]

    def _on_artists_counted(self, username):
        if username == self.username:
            self.refresh()

    def _build_chips(self, title, artists, others=(), has_initials=False):
        """others: the ones that don't fit, counted at the end, since the title says how many there are. has_initials:
        they are all artists. What they say they like can be a genre."""

        section = _section(spacing=8)
        section.append(section_header(title))
        # In the same order in a wider card, beside a conversation
        width = round((self.CARD_WIDTH - 32) * get_ui_scale())
        wrap = create_artist_chips(
            artists, self.users_view.own_profile.covers, width, has_initials, self.on_artist_clicked,
            _("Search their folders for this artist"))

        if others:
            names = [*others[:MAX_OTHER_ARTISTS], *(["…"] if len(others) > MAX_OTHER_ARTISTS else [])]
            label = new_label(f"+{humanize(len(others))}", css_classes=("sd-t2", "sd-small"))
            label.set_tooltip_text("\n".join(names))
            wrap.append(label)

        section.append(wrap)
        return section

    def _get_numbers(self, username, has_files=True, has_locked=True):
        """What they share, how fast they upload and whether they can upload to you now: (["1,770 files", "2.3 MB/s", "a
        free slot"], [the rest, a line each])."""

        users_view = self.users_view
        num_files = users_view._get_num_files(username)  # pylint: disable=protected-access
        watched_user = core.users.watched.get(username)
        speed = watched_user.stats.upload_speed if watched_user is not None else 0
        info = self.user_info.get(username)
        known = self._server_numbers_known(username)
        parts = []
        details = []

        # The server sends 0 files and speed 0 when they share nothing or nobody has downloaded from them yet: that's an
        # answer
        if has_files and (num_files or known):
            parts.append(ngettext("%(num)s file", "%(num)s files", num_files or 0) % {"num": humanize(num_files or 0)})

        if has_locked and (num_locked := users_view.get_num_locked_files(username)):
            parts.append(_("%(num)s locked") % {"num": humanize(num_locked)})

        if speed:
            parts.append(human_speed(speed))
            details.append(_("Upload speed") + ": " + human_speed(speed))
        elif known:
            details.append(_("Upload speed") + ": " + _("Not measured yet"))

        if info is not None and not self._is_known_offline(username):
            num_slots, num_queued, slot_available = info
            parts.append(_("a free slot") if slot_available else _("no free slots"))
            details.append(_("Upload slots") + ": " + humanize(num_slots))

            if num_queued:
                details.append(_("In Queue") + ": " + humanize(num_queued))

        return parts, details

    def _build_number_lines(self, username):
        """What they share in a line, and how fast and whether they can upload to you now in another. While they're
        offline the second one says nothing you can use: it's in the tooltip."""

        parts, details = self._get_numbers(username)
        num_uploads = len(self._get_numbers(username, has_files=False, has_locked=False)[0])
        texts = [" · ".join(parts[:len(parts) - num_uploads])]

        if not self._is_known_offline(username):
            texts.append(" · ".join(parts[len(parts) - num_uploads:]))

        lines = []

        for text in texts:
            if text:
                line = new_label(text, css_classes=("sd-t2",), wrap=True)
                line.set_tooltip_text("\n".join(details) or None)
                lines.append(line)

        if lines or not self._is_waiting(username):
            return lines

        # As high as the lines that come, with any font, so nothing under them moves then
        for width in (72, 128):
            lines.append(self._build_waiting_line(width))

        return lines

    @staticmethod
    def _build_waiting_line(width):

        place = Gtk.Overlay(child=new_label(" ", css_classes=("sd-t2",)))
        place.add_overlay(_skeleton_value(width, Gtk.Align.START))
        return place

    def _build_numbers(self, username):
        """Their numbers in a grey line under the header of a narrow card, with the rest in its tooltip. None if
        there's nothing to say."""

        parts, details = self._get_numbers(username)

        if not parts:
            if not self._is_waiting(username):
                return None

            return self._build_waiting_line(160)

        label = new_label(" · ".join(parts), css_classes=("sd-t2",), wrap=True)
        label.set_tooltip_text("\n".join(details) or None)
        return label

    @staticmethod
    def _build_rules(rules):

        section = _section()
        section.append(section_header(_("Their rules")))

        for rule in rules:
            section.append(rule_row(rule))

        return section

    @staticmethod
    def _build_collection(lines):

        section = _section()
        section.append(section_header(_("Their collection")))
        section.append(collection_blocks(lines))
        return section

    @staticmethod
    def _build_wishes(wishes):
        """What they're looking for: maybe you have it."""

        section = _section()
        section.append(section_header(_("They're looking for"), _("From their Wishes")))
        section.append(chips(wishes))
        return section

    def build_preview(self, username, text, likes, status, picture):
        """Your own profile as others see it, for "Edit profile": the same card, made with the same pieces and the
        text they get. Without their numbers and what's between you two, which aren't yours to edit."""

        from pynicotine.gtkgui.sddiscover import get_like_name  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import split_profile_text  # pylint: disable=import-outside-toplevel

        description, blocks = split_profile_text(text)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-card")
        page = self._create_page_box()
        self._fill_card(
            page,
            self._build_header(username, self._get_status_line(
                username, (blocks.get("city") or [""])[0], status=status, says_online=False), status, picture),
            [self._build_about(username, description) if description else None, *self._build_texts(blocks),
             self._build_chips(_("They like"), [get_like_name(like) for like in likes[:MAX_ARTIST_CHIPS]])
             if likes else None, self._build_recommended(blocks.get("recommended"), None)])
        card.append(page)
        return card

    def _build_buttons(self, username):
        """Message, Folders and Follow, always in the same order. Beside a conversation there's no "Message": you're
        already writing to them. With the three, or in the header of a narrow card, Follow keeps only its icon."""

        users_view = self.users_view
        icon_and_label = users_view._icon_and_label  # pylint: disable=protected-access
        row = Gtk.Box(spacing=8)
        pane = self.get_chat_pane()

        has_message_button = getattr(pane, "has_message_button", False)

        if has_message_button:
            message_button = Gtk.Button(child=icon_and_label("sd-chat-symbolic", _("Message")))
            message_button.connect("clicked", self.users_view.on_message, username)
            row.append(message_button)

        self._folders_button = None

        if not getattr(pane, "sd_has_folders", False):
            self._folders_button = Gtk.Button(child=icon_and_label("sd-folder-symbolic", _("Folders")))
            self._folders_button.connect("clicked", self.on_folders_clicked)
            row.append(self._folders_button)

        from pynicotine.gtkgui.sdusers import is_following  # pylint: disable=import-outside-toplevel

        is_followed = is_following(username)
        has_changed = self._shown_follow_state == (username, not is_followed)
        self._shown_follow_state = (username, is_followed)
        has_icon = has_message_button and (self._folders_button is not None or getattr(pane, "sd_short", False))
        build_follow = self._build_follow_icon if has_icon else self._build_follow_button
        row.append(build_follow(username, is_followed, has_changed))

        if getattr(pane, "sd_short", False):
            row.append(self._build_more_button(username))

        return row

    def _build_follow_icon(self, username, is_followed, has_changed):

        from pynicotine.gtkgui.sdusers import will_be_told  # pylint: disable=import-outside-toplevel

        # With no name beside the icon, the tooltip also says how it is now
        if is_followed:
            text = _("You follow them. Click to stop.")
        else:
            text = _("Follow. They'll get a notice.") if will_be_told(username) else _("Follow")

        button = Gtk.Button(child=FollowIcon(is_followed, has_changed), tooltip_text=text)
        button.update_property([Gtk.AccessibleProperty.LABEL], [_("Following") if is_followed else _("Follow")])
        add_css_class(button, "sd-pane-icon-button")
        button.connect("clicked", self.on_unfollow if is_followed else self.on_follow, username)
        return button

    def _build_follow_button(self, username, is_followed, has_changed):

        from pynicotine.gtkgui.sdusers import will_be_told  # pylint: disable=import-outside-toplevel

        # As wide as the longer of its two texts, so nothing beside it moves when you click
        follow_texts = Gtk.Stack(hhomogeneous=True)

        for name, icon, text in (
            ("follow", FollowIcon(False, has_changed and not is_followed), _("Follow")),
            ("following", FollowIcon(True, has_changed and is_followed), _("Following"))
        ):
            follow_text = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
            follow_text.append(icon)
            follow_text.append(Gtk.Label(label=text))
            follow_texts.add_named(follow_text, name)

        button = Gtk.Button(child=follow_texts)

        if is_followed:
            follow_texts.set_visible_child_name("following")
            button.set_tooltip_text(_("Click to stop following them"))
        elif will_be_told(username):
            button.set_tooltip_text(_("They'll get a notice"))

        button.connect("clicked", self.on_unfollow if is_followed else self.on_follow, username)
        return button

    def _build_more_button(self, username):

        more_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"))
        more_button.update_property([Gtk.AccessibleProperty.LABEL], [_("More")])
        add_css_class(more_button, "sd-pane-icon-button")
        self.users_view.update_more_menu(username)
        self.users_view.more_menu.set_menu_button(more_button)
        return more_button

    def _build_between(self, username, person, database):
        """What each of you has downloaded from the other, that opens its history, and your stars and note."""

        rows = database.get_transfers(username=username, limit=5000) if database is not None else []
        num_done = Counter(row["direction"] for row in rows if row["result"] == "done")

        section = _section(spacing=8)
        header = section_header(_("Between you two"))
        header.append(create_only_you())
        section.append(header)

        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        add_css_class(grid, "sd-profile-facts")
        section.append(grid)
        num_rows = 0

        def add_row(title, value):

            nonlocal num_rows

            grid.attach(new_label(title, css_classes=("sd-t2",), ellipsize=False), 0, num_rows, 1, 1)
            value.set_halign(Gtk.Align.END)
            value.set_hexpand(True)
            grid.attach(value, 1, num_rows, 1, 1)
            num_rows += 1

        for direction, title in (("up", _("They downloaded")), ("down", _("You downloaded"))):
            if num_done[direction]:
                text = ngettext("%(num)s file", "%(num)s files", num_done[direction]) % {
                    "num": humanize(num_done[direction])}
                button = self._value_button(text, icon_name="sd-chevron-right-symbolic")
                button.connect("clicked", self.on_show_history, username, direction)
                add_row(title, button)

        add_row(_("Your rating"), self._build_rating(username, person, database))

        note = (person["private_note"] if person is not None else None) or ""
        self._note_button = self._value_button(note or _("Add one"), is_text=bool(note), is_link=not note)
        self._note_button.set_sensitive(database is not None)
        self._note_button.set_visible(not self._is_editing_note)
        self._note_button.connect("clicked", self.on_edit_note)
        add_row(_("Your note"), self._note_button)

        if note:
            full_text_when_cut(self._note_button.get_child().get_first_child())

        if self._is_editing_note:
            section.append(form_field(self._build_note_entry(username, note)))

        return section

    @staticmethod
    def _value_button(text, icon_name=None, is_text=False, is_link=False):
        """A value of the card that opens something, on the line of the ones that don't."""

        content = Gtk.Box(spacing=4)
        content.append(new_label(text))

        if icon_name is not None:
            content.append(Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER))

        button = Gtk.Button(child=content)
        add_css_class(button, "flat")
        add_css_class(button, "sd-value-button")

        if is_text:
            add_css_class(button, "sd-value-text")

        if is_link:
            add_css_class(button, "sd-value-link")

        return button

    def _build_about(self, username, description):

        card = _section(spacing=4)

        if description:
            # Without a title: right under their name, it's clear what it is
            card.append(long_text(
                description, selectable=True, is_open=(self._open_about == username),
                on_toggled=lambda is_open: self._on_about_toggled(username, is_open)))
        else:
            asked_at = self._asked_at.get(username)
            waiting = no_answer = False

            if username in self.users_view.descriptions:
                text = _("Their profile is empty.")
            elif core.users.login_status == UserStatus.OFFLINE:
                text = _("Connect to see their profile.")
            elif self._is_known_offline(username):
                # Nothing is on its way: no ring. That they're offline is already under their name
                text = _("You'll see their profile when they connect.")
            elif asked_at is not None and time.monotonic() - asked_at > self.ANSWER_TIMEOUT:
                # An error says what happened, the likely cause and what you can do
                text = _("They didn't answer. They may have just gone offline.")
                no_answer = True
            else:
                text = _("Asking for their profile…")
                waiting = True

            row = Gtk.Box(spacing=8)

            if waiting:
                # The progress ring of every wait, small, next to the text
                if self._waiting_ring is None:
                    self._waiting_ring = Spinner("sd-inline-spinner", valign=Gtk.Align.CENTER)
                    self._waiting_ring.start()

                row.append(self._waiting_ring)

            row.append(readable_text(new_label(text, css_classes=("sd-t2",), wrap=True)))

            if no_answer:
                retry = Gtk.Button(label=_("Try again"), valign=Gtk.Align.CENTER)
                with_icon(retry, "sd-retry-symbolic")
                add_css_class(retry, "flat")
                add_css_class(retry, "sd-link-button")
                retry.connect("clicked", lambda *_args: self.show(username))
                row.append(retry)

            card.append(row)

        return card

    def _on_about_toggled(self, username, is_open):
        self._open_about = username if is_open else None

    def _build_rating(self, username, person, database):
        """The five stars."""

        users_view = self.users_view

        # They're saved by themselves
        stars_box = ChoiceBox(spacing=2, valign=Gtk.Align.CENTER, accessible_role=Gtk.AccessibleRole.GROUP)
        stars_box.update_property([Gtk.AccessibleProperty.LABEL], [_("Your rating")])
        add_css_class(stars_box, "sd-rating-stars")
        stars = (person["stars"] if person is not None else None) or 0
        star_buttons = []
        paint_stars = users_view._paint_stars  # pylint: disable=protected-access

        for number in range(1, 6):
            star = Gtk.Button(icon_name="sd-star-symbolic", tooltip_text=ngettext(
                "%(num)s star", "%(num)s stars", number) % {"num": humanize(number)})
            add_css_class(star, "flat")
            add_css_class(star, "sd-rating-star")
            star.set_sensitive(database is not None)
            star.connect("clicked", self.on_star_clicked, username, number)
            motion = Gtk.EventControllerMotion()
            motion.connect("enter", lambda _controller, _x, _y, number=number: paint_stars(star_buttons, number))
            star.add_controller(motion)
            stars_box.append(star)
            star_buttons.append(star)

        leave_motion = Gtk.EventControllerMotion()
        leave_motion.connect("leave", lambda *_args: paint_stars(star_buttons, stars))
        stars_box.add_controller(leave_motion)
        users_view._paint_stars(star_buttons, stars)  # pylint: disable=protected-access

        return stars_box

    def _build_note_entry(self, username, note):
        """The field of your note, under its row while you write. It's saved with Enter or when you leave it; Esc leaves
        it as it was."""

        note_entry = Gtk.Entry(text=note, hexpand=True, width_chars=1)
        note_entry.update_property([Gtk.AccessibleProperty.LABEL], [_("Your note (private)")])
        note_entry.sd_saved_text = note
        self._note_entry = note_entry
        add_css_class(note_entry, "sd-note-entry")

        def close(has_focus, is_saved):

            if self._note_entry is not note_entry or not self._is_editing_note:
                return

            if is_saved:
                self.users_view.on_note_changed(note_entry, username)

            self._is_editing_note = False
            note_entry.sd_saved_text = note_entry.get_text()  # nothing left to wait for (refresh)

            if has_focus:
                # The field goes away: without this GTK gives the focus to the first button of the window
                self._note_button.set_visible(True)
                self._note_button.grab_focus()

            idle_add(self._close_note, has_focus)

        def on_key(_controller, keyval, *_args):

            if keyval != Gdk.KEY_Escape:
                return False

            close(has_focus=True, is_saved=False)
            return True

        note_entry.connect("activate", lambda *_args: close(has_focus=True, is_saved=True))
        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", lambda *_args: close(has_focus=False, is_saved=True))
        note_entry.add_controller(focus_controller)
        key_controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", on_key)
        note_entry.add_controller(key_controller)
        return note_entry

    def on_edit_note(self, *_args):

        pane = self.get_chat_pane()
        self._is_editing_note = True

        if getattr(pane, "sd_short", False) and not pane.sd_shows_profile:
            pane.show_profile(True)

        self.refresh()

        if self._note_entry is not None:
            self._note_entry.grab_focus()

    def _close_note(self, has_focus):

        if not self._is_editing_note:
            self.refresh()

            if has_focus and self._note_button is not None:
                self._note_button.grab_focus()

        return False

    def on_show_history(self, _button, username, direction):
        self.users_view.own_profile.show_person_history(username, direction)

    def _build_wish_matches(self, folders):
        """What they have from your Wishes, once you've browsed their list. Nothing if not."""

        if not folders:
            return None

        from pynicotine.sdprofiletext import find_wish_matches  # pylint: disable=import-outside-toplevel

        database = get_database()
        wishes = [row["query"] for row in database.get_wishes() if row["state"] in {"pending", "found"}] \
            if database is not None else list(core.search.wishlist)

        return self._build_albums(_("Things you're looking for"), [
            (wish, ngettext("%(num)s folder", "%(num)s folders", len(folder_paths))
             % {"num": humanize(len(folder_paths))}, folder_paths[0], folder_paths[0])
            for wish, folder_paths in find_wish_matches(wishes, folders)[:MAX_WISH_MATCHES]])

    def _build_recommended(self, titles, folders):
        """The albums they recommend. With their list browsed, each one opens in Folders."""

        albums = []

        for title in titles or ():
            artist, _separator, album = title.partition(" - ")
            folder_path = find_folder_by_title(folders, title) if folders else None
            albums.append((album or title, artist if album else "",
                           folder_path or _("Open their Folders to find it"), folder_path))

        return self._build_albums(_("Albums they recommend"), albums)

    def _build_albums(self, title, albums):
        """albums: [(name, grey line, tooltip, folder that opens or None)]. Nothing if there aren't any."""

        if not albums:
            return None

        section = _section(spacing=8)
        section.append(section_header(title))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        section.append(box)

        for name, line, tooltip, folder_path in albums:
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            texts.append(new_label(name))

            if line:
                texts.append(new_label(line, css_classes=("sd-t2", "sd-small")))

            button = Gtk.Button(child=texts, tooltip_text=tooltip)
            add_css_class(button, "flat")
            add_css_class(button, "sd-person-album")
            button.connect("clicked", self.on_folder_clicked, folder_path)
            box.append(button)

        return section

    def _is_known_offline(self, username):
        """The server has told us they're offline (and we're connected): nothing we ask will come."""

        return (core.users.login_status != UserStatus.OFFLINE
                and core.users.statuses.get(username, UserStatus.ONLINE) == UserStatus.OFFLINE)

    def _server_numbers_known(self, username):
        """The server has sent their files and speed (when you watch them, or from a room you're both in)."""

        if core.users.login_status == UserStatus.OFFLINE or self._is_known_offline(username):
            # For someone offline the server sends 0 files and speed 0, which isn't an answer. And while you're not
            # connected, what it said is gone
            return False

        if username in getattr(self.users_view, "stats_received", ()):
            return True

        return any(username in room.users for room in core.chatrooms.joined_rooms.values()) \
            if core.chatrooms is not None else False

    def _is_waiting(self, username):
        """Their profile was asked for and hasn't come yet, and it isn't late."""

        if (username in self.users_view.descriptions or core.users.login_status == UserStatus.OFFLINE
                or self._is_known_offline(username)):
            return False

        asked_at = self._asked_at.get(username)
        return asked_at is not None and time.monotonic() - asked_at <= self.ANSWER_TIMEOUT

    def _on_answer_timeout(self):

        self._answer_timer = None

        if self.username and self.username not in self.users_view.descriptions:
            self.refresh()

        return False

    def on_user_info_response(self, msg):
        self.user_info[msg.username] = (msg.num_upload_slots, msg.num_queued_uploads, msg.slot_available)

    def on_user_interests(self, msg):
        self.interests[msg.username] = list(msg.likes or [])

    def on_follow(self, _button, username):

        from pynicotine.gtkgui.sdusers import follow_and_tell  # pylint: disable=import-outside-toplevel
        follow_and_tell(username)
        self.users_view.queue_refresh()

    def on_unfollow(self, _button, username):

        from pynicotine.gtkgui.sdusers import unfollow_and_tell  # pylint: disable=import-outside-toplevel
        unfollow_and_tell(username)
        self.users_view.queue_refresh()

    def on_star_clicked(self, button, username, number):
        self.users_view.on_star_clicked(button, username, number)

    def get_chat_pane(self):
        """The card beside a private chat this view is shown in, if it is."""

        pane = getattr(self, "sd_borrowed_by", None)
        return pane if pane is not None and self.widget.is_ancestor(pane.widget) else None

    def is_on_screen(self):
        """Also when all there is of them is the header of the card (sd_only_header)."""

        pane = self.get_chat_pane()
        return self.widget.get_mapped() or (getattr(pane, "sd_only_header", False) and pane.head.widget.get_mapped())

    def on_folders_clicked(self, button):
        """Their folders, at the record whose songs you're looking at, if there's one."""

        page = getattr(self.get_chat_pane(), "page", None)
        self._left_from_folders = self.username
        self.on_folder_clicked(button, page.get_open_folder() if page is not None else None)

    def return_focus(self):
        """Back from their folders, the keyboard is on the button you left from: the row of buttons is a new one."""

        username, self._left_from_folders = self._left_from_folders, None

        if (username is not None and username == self.username and self._folders_button is not None
                and self._folders_button.get_mapped()):
            self._folders_button.grab_focus()

    def on_folder_clicked(self, _button, folder_path):

        # The path ends with "\\": Folders opens that folder with no file chosen
        path = (folder_path + "\\") if folder_path else None
        core.userbrowse.browse_user(self.username, path=path)

    def on_artist_clicked(self, _button, artist):

        core.search.do_search(artist, SearchMode.USER, users=[self.username])
