# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Someone else's profile, in the card beside a chat, in a room and in Discover.

What they wrote, their numbers, what's between you two (your private rating and note), what you're looking for and the
artists they share most. Who they are goes in the header of the conversation or of the card."""

import time

from collections import Counter

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import WidthWatcher
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdprofile import _section
from pynicotine.gtkgui.sdprofile import chips
from pynicotine.gtkgui.sdprofile import no_picture
from pynicotine.gtkgui.sdprofile import rule_row
from pynicotine.gtkgui.sdprofile import section_header
from pynicotine.gtkgui.sdprofile import sections_grid
from pynicotine.gtkgui.sdprofile import long_text
from pynicotine.gtkgui.sdprofile import collection_blocks
from pynicotine.gtkgui.sdprofile import get_own_top_artists
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdtastes import guess_library_artists
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sddates import format_date_ago
from pynicotine.sddates import format_when
from pynicotine.search import SearchMode
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size
from pynicotine.utils import human_speed
from pynicotine.utils import humanize


def get_browsed_folders(username, users_view=None):
    """{folder path: [file names]} of their list, if you've browsed it, or if Discover already asked for it to
    compare it with yours; None if not."""

    browsed_user = core.userbrowse.users.get(username) if core.userbrowse is not None else None
    folders = {}

    if browsed_user is not None and browsed_user.num_files:
        for shared_folders in (browsed_user.public_folders, browsed_user.private_folders):
            for folder_path, files in shared_folders.items():
                folders.setdefault(folder_path, []).extend(file_data.path for file_data in files)

        return folders

    discover_page = getattr(users_view, "discover_page", None)
    library = discover_page.libraries.get(username) if discover_page is not None else None

    if not library:
        return None

    for key in ("public", "private"):
        for folder_path, files in library.get(key, ()):
            folders.setdefault(folder_path, []).extend(file_data.path for file_data in files)

    return folders or None


_ARTIST_COUNTS = {}  # username: (size of their list, files per artist), for the last few people


def get_artist_counts(username, users_view=None):
    """Files per artist in their list, if you've browsed it: the folder above each album."""

    folders = get_browsed_folders(username, users_view)

    if not folders:
        return None

    size = (len(folders), sum(len(files) for files in folders.values()))
    known_size, counts = _ARTIST_COUNTS.pop(username, (None, None))

    if known_size != size:
        # The same rules as your own artists: "Artist - Album", or the folder above if it can be an artist (never
        # "[VA]", "OST", a genre such as "jazz", nor a folder with everything they have)
        counts = Counter()

        for folder_path, artist in guess_library_artists(folders).items():
            if artist and folders[folder_path]:
                counts[artist] += len(folders[folder_path])

    _ARTIST_COUNTS[username] = (size, counts)

    while len(_ARTIST_COUNTS) > 10:
        del _ARTIST_COUNTS[next(iter(_ARTIST_COUNTS))]

    return counts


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


def _skeleton_value(width=56):
    """A short grey bar that pulses where a number will go, as the rows of the lists."""

    bar = Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.END, accessible_role=Gtk.AccessibleRole.PRESENTATION)
    bar.set_size_request(width, -1)
    add_css_class(bar, "sd-skeleton-bar")
    return bar


def _split_number(text):
    """Splits "18.240 files" into ("18.240", "files"): the number big, the rest beside it in grey."""

    number, _separator, rest = text.partition(" ")
    rest = rest.lstrip("· ")
    return (number, rest) if number[:1].isdigit() else (text, "")


MAX_ARTIST_CHIPS = 12


class PersonProfileView:

    WIDE = 640  # four columns in the boxes and two under them; narrower, two and one
    CONTENT_WIDTH = 1000  # as your own profile
    MAX_HEIGHT = 560
    ANSWER_TIMEOUT = 20  # seconds without their profile before we say they didn't answer

    def __init__(self, users_view):

        self.users_view = users_view
        self.username = None
        self.user_info = {}  # username: (num_upload_slots, num_queued_uploads, slot_available)
        self.interests = {}  # username: their "I like" list on Soulseek, in their order
        self._asked_at = {}  # username: when we asked for their profile
        self._asked_offline = set()  # asked while they were offline, to ask again when they connect
        self._answer_timer = None
        self._built_username = None
        self._note_entry = None
        self._waits_for_note = False  # something changed while you were typing the note

        # The folders go under the profile, in the same card: the profile takes the height it needs (a long text scrolls
        # past MAX_HEIGHT) and the folders the rest
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=12, margin_end=12,
                              hexpand=True)
        add_css_class(self.widget, "sd-own-profile")

        # 16 px from the header of the card
        self.page_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, margin_top=16, hexpand=True,
                                valign=Gtk.Align.START)
        self._is_wide = True
        self._on_wide = []  # what each block does when the card gets wide or narrow
        watcher = WidthWatcher(self.page_box, self.WIDE, self.on_narrow)
        self.scrolled = Gtk.ScrolledWindow(child=Clamp(watcher, self.CONTENT_WIDTH, start=True),
                                           hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                           max_content_height=self.MAX_HEIGHT)
        self.widget.append(self.scrolled)

    def on_narrow(self, is_narrow):

        self._is_wide = not is_narrow

        for callback in self._on_wide:
            callback(self._is_wide)

    def _when_wide(self, callback):
        """Runs callback(is_wide) now and whenever it changes, until the profile is built again."""

        self._on_wide.append(callback)
        callback(self._is_wide)

    # Showing #

    def show(self, username):

        self.username = username

        if core.users.login_status != UserStatus.OFFLINE:
            # Their picture, text and upload slots
            core.userinfo.show_user(username, refresh=True, switch_page=False)

            if username not in core.users.countries:
                # The country comes from their address, as in the rooms
                core.users.request_ip_address(username)

            self._asked_at[username] = time.monotonic()
            # Asked while they're offline, nothing will come; asked again when they connect (refresh)
            self._asked_offline.discard(username)

            if self._is_known_offline(username):
                self._asked_offline.add(username)

            # If no answer comes, say so instead of waiting for ever
            if self._answer_timer is not None:
                GLib.source_remove(self._answer_timer)

            self._answer_timer = GLib.timeout_add_seconds(self.ANSWER_TIMEOUT + 1, self._on_answer_timeout)

        self.refresh()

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
                self._waits_for_note = True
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
        self._waits_for_note = False
        self._on_wide.clear()
        clear_box(self.page_box)
        database = get_database()
        person = database.get_person(username) if database is not None else None

        description = self.users_view.descriptions.get(username)

        from pynicotine.sdprofiletext import split_profile_text  # pylint: disable=import-outside-toplevel
        description, blocks = split_profile_text(description or "")
        city = (blocks.get("city") or [""])[0]

        self._build_beside(username, description, blocks, city, person, database)

        if note_position is not None:
            # You were in the note without having typed anything yet
            self._note_entry.grab_focus_without_selecting()
            self._note_entry.set_position(note_position)

    def _is_in_note(self):

        root = self.widget.get_root()
        focus = root.get_focus() if root is not None else None
        return self._note_entry is not None and focus is not None and focus.is_ancestor(self._note_entry)

    # Who they are #

    def _get_status_line(self, username, city="", extra=None, status=None):
        """("Barcelona, Spain · Online now", its tooltip or None). status: only for yourself, that nobody watches."""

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

    def _get_picture(self, username):
        """Their picture, or None if they have none or it can't be read."""

        picture_bytes = self.users_view.pictures.get(username)

        if not picture_bytes:
            return None

        try:
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(picture_bytes))
        except GLib.Error:
            return None

        picture = Gtk.Picture(paintable=texture, can_shrink=True, content_fit=Gtk.ContentFit.COVER)
        picture.sd_key = hash(picture_bytes)
        add_css_class(picture, "sd-profile-picture")
        return picture

    # Beside a chat #

    def _build_beside(self, username, description, blocks, city, person, database):
        """The profile in the card beside a private chat or in a room: what they wrote, their numbers, then what's yours
        (between you, your note) and what's theirs (what you're looking for, their albums), and the artists they share
        most at the end. What has nothing to say isn't there."""

        pane = self.get_chat_pane()

        is_short = getattr(pane, "sd_short", False)
        # Beside a conversation the whole card scrolls (ChatPersonPane), so nothing of the profile is cut
        self.scrolled.set_policy(Gtk.PolicyType.NEVER,
                                 Gtk.PolicyType.AUTOMATIC if is_short else Gtk.PolicyType.NEVER)

        if is_short:
            # In Discover, the head alone: who, in the header of the card, then their numbers and the artists they share
            # most (in colour the ones you have too, the reason they're there). The rest is in their whole profile,
            # behind the full-width button
            pane.head.show_person(
                username, status=self.users_view._get_status(username),  # pylint: disable=protected-access
                line=self._get_status_line(username, city), picture=self._get_picture(username),
                buttons=self._build_beside_buttons(username))

            self._append_group(self._build_beside_facts(username), self._build_artist_chips(username))
            return

        folders = get_browsed_folders(username, self.users_view)
        first_moment = getattr(pane, "first_moment", None) if pane is not None else None
        first_text = None

        if first_moment:
            first_text = _("First message: %s") % format_date_ago(first_moment)

        if pane is not None:
            # Beside their conversation, who they are is in its header, and the buttons in the header of this card. In a
            # room and at full width, both are in the header of the card
            pane.show_head(
                status=self.users_view._get_status(username),  # pylint: disable=protected-access
                line=self._get_status_line(username, city, first_text),
                get_picture=lambda: self._get_picture(username))
            pane.show_buttons(self._build_beside_buttons(username))

        if getattr(pane, "is_full", False):
            self._build_full(pane.side_box, username, description, blocks, city, first_text, person, database)
            return

        # Four groups, 24 px apart: what they wrote, their numbers (what you look at first, so the only large text),
        # what's between you two and the rest of what they say about themselves, which can be long. Their folders come
        # under them
        self._append_group(self._build_about(username, description))
        self._append_group(self._build_beside_facts(username))
        self._append_group(self._build_between(username, person, database),
                           self.users_view.build_sent_requests(username))
        self._append_group(
            self._build_side_by_side(
                sections_grid(blocks["sections"]) if blocks.get("sections") else None,
                self._build_rules(blocks["rules"]) if blocks.get("rules") else None,
                self._build_recommended(blocks["recommended"], folders) if blocks.get("recommended") else None,
                self._build_collection(blocks["collection"]) if blocks.get("collection") else None,
                self._build_wishes(blocks["wishes"]) if blocks.get("wishes") else None,
                self._build_wish_matches(folders)),
            self._build_artist_chips(username))

    def _build_full(self, side_box, username, description, blocks, city, first_text, person, database):
        """At full width, the shape of your own profile: in the column on the left (side_box, of the card) who they are,
        what they wrote and their numbers; here on the right their music and what's between you two, over their
        folders."""

        clear_box(side_box)

        for block in (
            self._build_identity(username, city, first_text), Gtk.Separator(),
            self._build_about(username, description, has_title=True),
            sections_grid(blocks["sections"]) if blocks.get("sections") else None,
            self._build_rules(blocks["rules"]) if blocks.get("rules") else None,
            self._build_wishes(blocks["wishes"]) if blocks.get("wishes") else None,
            self._build_side_artists(username)
        ):
            if block is not None:
                side_box.append(block)

        facts = self._build_side_facts(username)

        if facts is not None:
            side_box.append(Gtk.Separator())
            side_box.append(facts)

        folders = get_browsed_folders(username, self.users_view)

        self._append_group(self._build_side_by_side(
            self._build_recommended(blocks["recommended"], folders) if blocks.get("recommended") else None,
            self._build_collection(blocks["collection"]) if blocks.get("collection") else None,
            self._build_wish_matches(folders)))
        self._append_group(self._build_between(username, person, database),
                           self.users_view.build_sent_requests(username))

    def _build_identity(self, username, city, first_text):
        """Their picture, name, where they are and whether they're online, centred as in your own profile."""

        from pynicotine.gtkgui.sdpicturedialog import PictureFrame  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import banned_mark  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        picture = self._get_picture(username)
        frame = PictureFrame(picture) if picture is not None else no_picture(username, size=PictureFrame.SIZE)[0]
        frame.set_halign(Gtk.Align.CENTER)
        box.append(frame)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        name_row = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        name_label = full_text_when_cut(new_label(username, css_classes=("sd-user-card-name",)))
        name_row.append(name_label)
        status = self.users_view._get_status(username)  # pylint: disable=protected-access
        dot = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(dot, "sd-status-dot")
        add_css_class(dot, {UserStatus.ONLINE: "sd-status-online", UserStatus.AWAY: "sd-status-away"}.get(
            status, "sd-status-offline"))
        name_row.append(dot)

        if core.souldigger is not None and core.souldigger.uses_souldigger(username):
            mark = Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah"), valign=Gtk.Align.CENTER)
            add_css_class(mark, "sd-users-mark")
            name_row.append(mark)

        update_banned_mark(banned_mark(name_label), username)
        texts.append(name_row)
        status_text, tooltip = self._get_status_line(username, city)

        for text in (status_text, first_text):
            if text:
                label = new_label(text, css_classes=("sd-t2",), wrap=True, xalign=0.5)
                label.set_justify(Gtk.Justification.CENTER)
                label.set_tooltip_text(tooltip if text is status_text else None)
                texts.append(label)

        box.append(texts)
        return box

    def _build_side_artists(self, username):
        """The artists they share most or, before you open their folders, the ones they say they like."""

        wrap = self._build_artist_chips(username, has_note=False)

        if wrap is None:
            return None

        section = _section(spacing=8)
        section.append(section_header(_("Artists they share most") if get_artist_counts(username, self.users_view)
                                      else _("They like")))
        section.append(wrap)
        return section

    def _build_side_facts(self, username):
        """Their numbers, one per line, as in your own profile."""

        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        add_css_class(grid, "sd-profile-facts")
        is_offline = self._is_known_offline(username)
        icon_names = ("sd-folder-symbolic", "sd-arrow-upload-symbolic", "sd-fl-server-symbolic", "sd-history-symbolic")
        not_measured = _("Not measured yet")
        num_rows = 0

        for icon_name, (title, (value, detail)) in zip(icon_names, self._beside_number_tiles(username)):
            if is_offline and value == "—":
                continue

            icon = Gtk.Image(icon_name=icon_name)
            add_css_class(icon, "sd-t2")
            grid.attach(icon, 0, num_rows, 1, 1)
            title_label = new_label(title, css_classes=("sd-t2",), hexpand=True)
            full_text_when_cut(title_label)
            grid.attach(title_label, 1, num_rows, 1, 1)

            if isinstance(value, str):
                is_measured = detail != not_measured
                # "1,770 files", but "3 · one free now"
                separator = " · " if icon_name == "sd-fl-server-symbolic" else " "
                text = separator.join(part for part in (value, detail) if part) if is_measured else value
                value = new_label(text, xalign=1, css_classes=("sd-profile-value",), ellipsize=False)

                if not is_measured:
                    value.set_tooltip_text(
                        f"{not_measured}. " + _("The server measures it when someone downloads from them."))

            grid.attach(value, 2, num_rows, 1, 1)
            num_rows += 1

        return grid if num_rows else None

    def _build_side_by_side(self, *blocks):
        """The short lists about them in two columns, each under a half of the boxes above; in a narrow card, one."""

        blocks = [block for block in blocks if block is not None]

        if not blocks:
            return None

        columns = Gtk.Box(spacing=32, homogeneous=True)

        for start in range(min(len(blocks), 2)):
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
            columns.append(column)

            for block in blocks[start::2]:
                column.append(block)

        def on_wide(is_wide):
            columns.set_homogeneous(is_wide)
            columns.set_spacing(32 if is_wide else 16)  # the second starts where the third fact above it
            columns.set_orientation(Gtk.Orientation.HORIZONTAL if is_wide else Gtk.Orientation.VERTICAL)

        self._when_wide(on_wide)
        return columns

    def _append_group(self, *blocks):
        """What goes together, 12 px apart. A block with nothing to say is None."""

        blocks = [block for block in blocks if block is not None]

        if not blocks:
            return

        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        for block in blocks:
            group.append(block)

        self.page_box.append(group)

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
        """Your own profile as others see it, for "Edit profile": the card beside a conversation, made with the same
        pieces and the text they get. Without their numbers and what's between you two, which aren't yours to edit."""

        from pynicotine.gtkgui.sddiscover import PersonHead  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import split_profile_text  # pylint: disable=import-outside-toplevel

        description, blocks = split_profile_text(text)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-chat-person")
        head = PersonHead(lambda *_args: None)
        head.open_button.set_visible(False)
        head.widget.set_visible(True)
        head.show_person(username, status, self._get_status_line(
            username, (blocks.get("city") or [""])[0], status=status), picture)
        head.program_mark.set_visible(True)
        card.append(head.widget)

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=16, margin_bottom=16,
                       margin_start=16, margin_end=16)

        if description:
            about = _section()
            add_css_class(about, "sd-person-about")
            about.append(long_text(description))
            page.append(about)

        for kind, build in (
            ("sections", sections_grid),
            ("rules", self._build_rules),
            ("recommended", lambda titles: self._build_recommended(titles, None)),
            ("collection", self._build_collection),
            ("wishes", self._build_wishes)
        ):
            if blocks.get(kind):
                page.append(build(blocks[kind]))

        if likes:
            page.append(self._build_chips(likes[:MAX_ARTIST_CHIPS], set(), from_likes=True))

        card.append(page)
        return card

    def _build_beside_buttons(self, username):
        """Follow, the bell and ···. No "Message" beside a chat: you're already talking; in Discover and at full width
        it's the first one. No "Folders": their list is under the profile."""

        users_view = self.users_view
        icon_and_label = users_view._icon_and_label  # pylint: disable=protected-access
        row = Gtk.Box(spacing=8)
        pane = self.get_chat_pane()

        if getattr(pane, "sd_short", False) or getattr(pane, "is_full", False):
            message_button = Gtk.Button(child=icon_and_label("sd-chat-symbolic", _("Message")))
            message_button.connect("clicked", self.users_view.on_message, username)
            row.append(message_button)

        from pynicotine.gtkgui.sdusers import is_alerting  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import is_following  # pylint: disable=import-outside-toplevel

        # As wide as the longer of its two texts, so nothing beside it moves when you click
        follow_texts = Gtk.Stack(hhomogeneous=True)

        for name, icon_name, text in (("follow", "sd-person-add-symbolic", _("Follow")),
                                      ("following", "sd-checkmark-symbolic", _("Following"))):
            follow_text = icon_and_label(icon_name, text)
            follow_text.set_halign(Gtk.Align.CENTER)
            follow_texts.add_named(follow_text, name)

        follow_button = Gtk.Button(child=follow_texts)

        if is_following(username):
            follow_texts.set_visible_child_name("following")
            follow_button.set_tooltip_text(_("Click to stop following them"))
            follow_button.connect("clicked", self.on_unfollow, username)
        else:
            follow_button.connect("clicked", self.on_follow, username)

        row.append(follow_button)

        alerting = is_alerting(username)
        bell_button = Gtk.ToggleButton(icon_name="sd-activity-symbolic", active=alerting,
                                       tooltip_text=(_("Stop alerting me when they come online") if alerting
                                                     else _("Alert me when they come online")))
        bell_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Alert me when they come online")])
        add_css_class(bell_button, "sd-pane-icon-button")
        bell_button.connect("toggled", self.on_bell_toggled, username)
        row.append(bell_button)

        more_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"))
        more_button.update_property([Gtk.AccessibleProperty.LABEL], [_("More")])
        add_css_class(more_button, "sd-pane-icon-button")
        users_view.update_more_menu(username)
        users_view.more_menu.set_menu_button(more_button)
        row.append(more_button)
        return row

    def _beside_number_tiles(self, username):
        """Their four numbers: [(title, (value, what it counts))]."""

        users_view = self.users_view
        num_files = users_view._get_num_files(username)  # pylint: disable=protected-access
        watched_user = core.users.watched.get(username)
        speed = watched_user.stats.upload_speed if watched_user is not None else 0
        info = self.user_info.get(username)
        waiting = self._is_waiting(username)

        known = self._server_numbers_known(username)

        def value_or_wait(text):
            # A grey bar while their answer is on its way, "—" if it didn't come
            return _split_number(text) if text else ((_skeleton_value(), "") if waiting else ("—", ""))

        # The server sends 0 files and speed 0 when they share nothing or nobody has downloaded from them yet: that's an
        # answer. Without a speed, "—" and why
        tiles = [
            (_("They share"), value_or_wait(ngettext("%(num)s file", "%(num)s files", num_files or 0)
                                            % {"num": humanize(num_files or 0)} if num_files or known else None)),
            (_("Upload speed"), ("—", _("Not measured yet")) if known and not speed
             else value_or_wait(human_speed(speed) if speed else None))
        ]

        if info is not None:
            num_slots, num_queued, slot_available = info
            # "3 · one free now": the number, and the rest under it without its dot
            number, _separator, rest = ((_("%s · one free now") if slot_available else _("%s · all busy"))
                                        % humanize(num_slots)).partition(" ")
            tiles.append((_("Upload slots"), (number, rest.removeprefix("· ")) if number[:1].isdigit()
                          else (number + " " + rest, "")))
            tiles.append((_("In Queue"), (humanize(num_queued), "")))
        else:
            tiles.append((_("Upload slots"), value_or_wait(None)))
            tiles.append((_("In Queue"), value_or_wait(None)))

        return tiles

    @staticmethod
    def _build_fact(title, value, detail, value_class):
        """What it is, its value and, small under it, what it counts. The value: a text or a widget."""

        fact = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        title_label = new_label(title, css_classes=("sd-t2", "sd-small"))
        full_text_when_cut(title_label)
        fact.append(title_label)

        # Every value of a box is as tall, so a number that comes doesn't move anything
        holder = Gtk.Box()
        add_css_class(holder, "sd-person-fact")

        if isinstance(value, str):
            value = new_label(value, css_classes=(value_class,), ellipsize=False)

        value.set_valign(Gtk.Align.CENTER)
        holder.append(value)
        fact.append(holder)

        if detail is not None:
            detail_label = new_label(detail, css_classes=("sd-t2", "sd-small"))
            full_text_when_cut(detail_label)
            fact.append(detail_label)

        return fact

    def _build_beside_facts(self, username):
        """Their four numbers in a box, as the figures of Statistics, in four equal columns. In a narrow card each one
        takes the width of its texts."""

        line = Gtk.Box()
        add_css_class(line, "sd-person-facts")
        is_offline = self._is_known_offline(username)
        not_measured = _("Not measured yet")

        for title, (value, detail) in self._beside_number_tiles(username):
            if is_offline and value == "—":
                # Offline, a number nobody sent isn't shown
                continue

            fact = self._build_fact(title, value, detail, "sd-profile-tile-value")

            if detail == not_measured:
                fact.set_tooltip_text(_("The server measures it when someone downloads from them."))

            line.append(fact)

        if line.get_first_child() is None:
            return None

        def on_wide(is_wide):
            line.set_homogeneous(is_wide)
            (remove_css_class if is_wide else add_css_class)(line, "sd-narrow")

        self._when_wide(on_wide)

        # In a narrow card the end of the box is cut, instead of taking width from the conversation beside it
        from pynicotine.gtkgui.sdlayout import shrinkable  # pylint: disable=import-outside-toplevel
        return shrinkable(line)

    def _build_between(self, username, person, database):
        """What each of you has downloaded from the other, with its history, and your stars and note."""

        rows = database.get_transfers(username=username, limit=5000) if database is not None else []
        done_up = [row for row in rows if row["direction"] == "up" and row["result"] == "done"]
        done_down = [row for row in rows if row["direction"] == "down" and row["result"] == "done"]

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        header = Gtk.Box(spacing=16)
        add_css_class(header, "sd-person-group-header")
        header.append(new_label(_("Between you two"), css_classes=("sd-box-title",), hexpand=True))

        if rows:
            link = Gtk.Button(valign=Gtk.Align.CENTER, halign=Gtk.Align.END)
            content = Gtk.Box(spacing=4)
            content.append(Gtk.Label(label=_("History")))
            content.append(Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER))
            link.set_child(content)
            add_css_class(link, "flat")
            add_css_class(link, "sd-link")
            add_css_class(link, "sd-dash-link")
            link.connect("clicked", self.on_show_history, username, rows[0]["direction"])
            header.append(link)

        section.append(header)

        stars_box, note_entry = self._build_rating_and_note(username, person, database)
        no_size = "" if done_up or done_down else None  # the line is kept while the other one has a size
        facts = [
            self._build_fact(title, humanize(number), human_size(size) if size else no_size, "sd-body-strong")
            for title, number, size in (
                (_("They downloaded"), len(done_up), sum(row["size"] or 0 for row in done_up)),
                (_("You downloaded"), len(done_down), sum(row["size"] or 0 for row in done_down)))
        ]
        facts.append(self._build_fact(_("Your rating"), stars_box, _("only you can see it"), None))
        facts.append(self._build_fact(_("Your note (private)"), note_entry, None, None))

        # The same four columns as their numbers above; two and two in a narrow card
        box = Gtk.Box(homogeneous=True)
        add_css_class(box, "sd-person-facts")

        for pair in (facts[:2], facts[2:]):
            half = Gtk.Box(homogeneous=True)
            box.append(half)

            for fact in pair:
                half.append(fact)

        def on_wide(is_wide):
            box.set_homogeneous(is_wide)
            box.set_orientation(Gtk.Orientation.HORIZONTAL if is_wide else Gtk.Orientation.VERTICAL)
            (remove_css_class if is_wide else add_css_class)(box, "sd-narrow")

        self._when_wide(on_wide)

        # It doesn't widen the card, which takes half of the width
        from pynicotine.gtkgui.sdlayout import shrinkable  # pylint: disable=import-outside-toplevel
        section.append(shrinkable(box))
        return section

    def _build_artist_chips(self, username, has_note=True):
        """The artists they share most as chips, in colour the ones you have too; nothing until something is known."""

        counts = get_artist_counts(username, self.users_view)
        # Before you open their Folders, their "I like" list on Soulseek (in Digsikah it's filled with the artists they
        # share most); their folders, once open, say it better
        likes = [] if counts else [like for like in self.interests.get(username, []) if like.strip()][:MAX_ARTIST_CHIPS]

        if not counts and not likes:
            return None

        from pynicotine.gtkgui.sddiscover import get_like_name  # pylint: disable=import-outside-toplevel

        own_artists = {artist.lower() for artist, _count in get_own_top_artists(100000)}
        # The server only knows the likes in lower case
        artists = [artist for artist, _count in counts.most_common(MAX_ARTIST_CHIPS)] if counts \
            else [get_like_name(like) for like in likes]
        return self._build_chips(artists, own_artists, from_likes=bool(likes) and has_note)

    def _build_chips(self, artists, own_artists, from_likes):

        from pynicotine.gtkgui.sddiscover import create_wrap_box  # pylint: disable=import-outside-toplevel

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add_css_class(content, "sd-person-chips")
        wrap = create_wrap_box()
        wrap.set_size_request(-1, -1)
        has_common = False

        for artist in artists:
            button = Gtk.Button(label=artist, tooltip_text=_("Search their folders for this artist"))
            add_css_class(button, "sd-chat-tag")

            if artist.lower() in own_artists:
                add_css_class(button, "sd-chat-tag-common")
                has_common = True

            button.connect("clicked", self.on_artist_clicked, artist)
            wrap.append(button)

        content.append(wrap)

        if from_likes:
            note = (_("From their interests on Soulseek. In color, the ones you have too.") if has_common
                    else _("From their interests on Soulseek."))
            content.append(readable_text(new_label(note, css_classes=("sd-t2",), wrap=True)))

        elif has_common:
            content.append(readable_text(new_label(
                _("In color, the ones you have too."), css_classes=("sd-t2",), wrap=True)))

        return content

    def _build_about(self, username, description, has_title=False):

        card = _section(spacing=4 if has_title else 6)
        add_css_class(card, "sd-person-about")

        if description:
            if has_title:
                card.append(section_header(_("About me")))

            card.append(long_text(description, selectable=True))
        else:
            asked_at = self._asked_at.get(username)
            waiting = no_answer = False

            if username in self.users_view.descriptions:
                text = _("Their profile is empty.")
            elif core.users.login_status == UserStatus.OFFLINE:
                text = _("Connect to see their profile.")
            elif self._is_known_offline(username):
                # Offline, nothing is on its way: say so, without the ring
                text = _("They're offline. You'll see their profile when they connect.")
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
                spinner = Gtk.Spinner(spinning=True, valign=Gtk.Align.CENTER)
                add_css_class(spinner, "sd-inline-spinner")
                row.append(spinner)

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

    def _build_rating_and_note(self, username, person, database):
        """(The five stars, the field of the note)."""

        users_view = self.users_view

        # They're saved by themselves
        stars_box = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER, accessible_role=Gtk.AccessibleRole.GROUP)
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

        note_entry = Gtk.Entry(text=(person["private_note"] if person is not None else None) or "",
                               sensitive=database is not None, hexpand=True, width_chars=1)
        note_entry.update_property([Gtk.AccessibleProperty.LABEL], [_("Your note (private)")])
        note_entry.sd_saved_text = note_entry.get_text()
        self._note_entry = note_entry
        add_css_class(note_entry, "sd-note-entry")

        def save_note(*_args):

            users_view.on_note_changed(note_entry, username)
            note_entry.sd_saved_text = note_entry.get_text()

            if self._waits_for_note:
                users_view.queue_refresh()

        note_entry.connect("activate", save_note)
        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", save_note)
        note_entry.add_controller(focus_controller)
        return stars_box, note_entry

    def on_show_history(self, _button, username, direction):
        self.users_view.own_profile.show_person_history(username, direction)

    def _build_wish_matches(self, folders):
        """The line that says they have N things from your Wishes, once you've browsed their list. Nothing if not."""

        if not folders:
            return None

        from pynicotine.sdprofiletext import find_wish_matches  # pylint: disable=import-outside-toplevel

        database = get_database()
        wishes = [row["query"] for row in database.get_wishes() if row["state"] in {"pending", "found"}] \
            if database is not None else list(core.search.wishlist)
        matches = find_wish_matches(wishes, folders)

        if not matches:
            return None

        card = _section()
        card.append(section_header(_("Things you're looking for")))
        card.append(readable_text(new_label(
            ngettext("They have %(num)s thing from your Wishes.",
                     "They have %(num)s things from your Wishes.",
                     len(matches)) % {"num": humanize(len(matches))},
            css_classes=("sd-t2",), wrap=True)))

        for wish, folder_paths in matches[:8]:
            line = Gtk.Box(spacing=8)
            line.append(Gtk.Image(icon_name="sd-star-symbolic", valign=Gtk.Align.CENTER))
            button = Gtk.Button(label=wish, tooltip_text=folder_paths[0])
            add_css_class(button, "flat")
            add_css_class(button, "sd-profile-name-button")
            button.get_child().set_xalign(0)
            button.get_child().set_ellipsize(Pango.EllipsizeMode.END)
            button.set_hexpand(True)
            button.connect("clicked", self.on_folder_clicked, folder_paths[0])
            line.append(button)
            line.append(new_label(ngettext("%(num)s folder", "%(num)s folders", len(folder_paths))
                                  % {"num": humanize(len(folder_paths))}, css_classes=("sd-t2",), ellipsize=False))
            card.append(line)

        return card

    def _build_recommended(self, titles, folders, card=None):
        """The folders they recommend. With their list browsed, each one opens in Folders."""

        if card is None:
            card = _section()
            card.append(section_header(_("Albums they recommend")))

        for title in titles:
            line = Gtk.Box(spacing=8)
            icon = Gtk.Image(icon_name="sd-fl-album-symbolic", valign=Gtk.Align.CENTER)
            add_css_class(icon, "sd-accent")  # the same icon as in your own profile
            line.append(icon)
            folder_path = find_folder_by_title(folders, title) if folders else None
            button = Gtk.Button(label=title, hexpand=True,
                                tooltip_text=folder_path or _("Open their Folders to find it"))
            add_css_class(button, "flat")
            add_css_class(button, "sd-profile-name-button")
            button.get_child().set_xalign(0)
            button.get_child().set_ellipsize(Pango.EllipsizeMode.END)
            button.connect("clicked", self.on_folder_clicked, folder_path)
            line.append(button)
            card.append(line)

        return card

    def _is_known_offline(self, username):
        """The server has told us they're offline (and we're connected): nothing we ask will come."""

        return (core.users.login_status != UserStatus.OFFLINE
                and core.users.statuses.get(username, UserStatus.ONLINE) == UserStatus.OFFLINE)

    def _server_numbers_known(self, username):
        """The server has sent their files and speed (when you watch them, or from a room you're both in)."""

        if self._is_known_offline(username):
            # For someone offline the server sends 0 files and speed 0, which isn't an answer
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

        from pynicotine.gtkgui.sdusers import follow  # pylint: disable=import-outside-toplevel
        follow(username)
        self.users_view.queue_refresh()

    def on_unfollow(self, _button, username):

        from pynicotine.gtkgui.sdusers import unfollow  # pylint: disable=import-outside-toplevel
        unfollow(username)
        self.users_view.queue_refresh()

    def on_bell_toggled(self, button, username):

        from pynicotine.gtkgui.sdusers import set_alert  # pylint: disable=import-outside-toplevel
        set_alert(username, button.get_active())
        self.users_view.queue_refresh()

    def on_star_clicked(self, button, username, number):
        self.users_view.on_star_clicked(button, username, number)

    def get_chat_pane(self):
        """The card beside a private chat this view is shown in, if it is."""

        pane = getattr(self, "sd_borrowed_by", None)
        return pane if pane is not None and self.widget.is_ancestor(pane.widget) else None

    def on_folder_clicked(self, _button, folder_path):

        # The path ends with "\\": Folders opens that folder with no file chosen
        path = (folder_path + "\\") if folder_path else None
        pane = self.get_chat_pane()

        if pane is not None:
            pane.show_mode("folders", path=path)
            return

        core.userbrowse.browse_user(self.username, path=path)

    def on_artist_clicked(self, _button, artist):

        core.search.do_search(artist, SearchMode.USER, users=[self.username])
