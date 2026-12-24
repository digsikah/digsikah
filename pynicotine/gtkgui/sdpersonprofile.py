# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Someone else's profile, the whole page wide.

The same layout as your own profile: on the left their picture, name, status and numbers with the buttons; on the
right what's between you two (your private rating and note, what you've downloaded from each other), what you're
looking for, the artists they share most and your relationship. The card beside a chat is the quick view."""

import time

from collections import Counter

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdclamp import FlexColumn
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdprofile import _card
from pynicotine.gtkgui.sdprofile import _section
from pynicotine.gtkgui.sdprofile import chips
from pynicotine.gtkgui.sdprofile import numbers_grid
from pynicotine.gtkgui.sdprofile import rule_row
from pynicotine.gtkgui.sdprofile import section_header
from pynicotine.gtkgui.sdprofile import sections_grid
from pynicotine.gtkgui.sdprofile import long_text
from pynicotine.gtkgui.sdprofile import get_own_top_artists
from pynicotine.gtkgui.sdprofile import group_repeated
from pynicotine.gtkgui.sdprofile import history_grid
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdtastes import guess_library_artists
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.gtkgui.widgets.theme import remove_css_class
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
    """A folder they recommend, from its name as their profile says it ("Album" or "Artist - CD1")."""

    wanted = title.strip().lower()

    for folder_path in folders:
        parts = [part for part in folder_path.split("\\") if part]

        if not parts:
            continue

        names = {parts[-1].lower()}

        if len(parts) >= 2:
            names.add(f"{parts[-2]} - {parts[-1]}".lower())

        if wanted in names:
            return folder_path

    return None


def _skeleton_value(width=56):
    """A short grey bar that pulses where a number will go, as the rows of the lists."""

    bar = Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.END, accessible_role=Gtk.AccessibleRole.PRESENTATION)
    bar.set_size_request(width, -1)
    add_css_class(bar, "sd-skeleton-bar")
    return bar


def _dash_box(icon_name, title, controls=()):
    """A box with its 48 px header, the same as the boxes of your own profile."""

    from pynicotine.gtkgui.sdprofile import OwnProfileView  # pylint: disable=import-outside-toplevel
    return OwnProfileView._dash_box(None, icon_name, title, controls)  # pylint: disable=protected-access


def _split_number(text):
    """Splits "18.240 files" into ("18.240", "files"): the number big, the rest beside it in grey."""

    number, _separator, rest = text.partition(" ")
    rest = rest.lstrip("· ")
    return (number, rest) if number[:1].isdigit() else (text, "")


def _value_tile(title, value, detail=""):
    """A tile with a figure that isn't a button: its title, and the number with what it counts beside it."""

    tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
    add_css_class(tile, "sd-dash-tile-static")
    # The title goes on two lines when the tile is narrow (four tiles in the card beside a chat, on a 1366×768 screen),
    # instead of being cut; word by word, never in the middle of one
    title_label = new_label(title, css_classes=("sd-t2",), wrap=True)
    title_label.set_wrap_mode(Pango.WrapMode.WORD)
    # The figures of a row stay on one line when only some titles take two
    title_label.set_vexpand(True)
    title_label.set_yalign(0)
    tile.append(title_label)

    if not isinstance(value, str):
        value.set_halign(Gtk.Align.START)
        tile.append(value)
        return tile

    baseline = getattr(Gtk.Align, "BASELINE_FILL", Gtk.Align.BASELINE)
    value_row = Gtk.Box(spacing=8)
    value_label = new_label(value, css_classes=("sd-profile-tile-value",), ellipsize=False)
    value_label.set_valign(baseline)
    value_row.append(value_label)

    if detail:
        detail_label = new_label(detail, css_classes=("sd-body", "sd-t2"))
        detail_label.set_valign(baseline)
        value_row.append(detail_label)

    tile.append(value_row)
    return tile


class PersonProfileView:

    CONTENT_WIDTH = 1000  # as your own profile
    ANSWER_TIMEOUT = 20  # seconds without their profile before we say they didn't answer

    def __init__(self, users_view):

        self.users_view = users_view
        self.username = None
        self.user_info = {}  # username: (num_upload_slots, num_queued_uploads, slot_available)
        self.interests = {}  # username: their "I like" list on Soulseek, in their order
        self._asked_at = {}  # username: when we asked for their profile
        self._asked_offline = set()  # asked while they were offline, to ask again when they connect
        self._answer_timer = None

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=12, margin_end=12,
                              margin_bottom=12, hexpand=True, vexpand=True)
        add_css_class(self.widget, "sd-own-profile")

        # Back and "Social › name", lined up with the page below
        toolbar = Gtk.Box(spacing=8, margin_top=8)
        add_css_class(toolbar, "sd-own-profile-bar")
        back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", tooltip_text=_("Back to Social"),
                                 valign=Gtk.Align.CENTER)
        add_css_class(back_button, "sd-back-arrow")  # the arrow narrows while pressed
        add_css_class(back_button, "flat")
        add_css_class(back_button, "sd-icon-button")
        back_button.connect("clicked", self.on_back)
        toolbar.append(back_button)

        crumb = Gtk.Button(label=_("Social"), valign=Gtk.Align.CENTER)
        add_css_class(crumb, "flat")
        add_css_class(crumb, "sd-person-crumb")
        crumb.connect("clicked", self.on_back)
        toolbar.append(crumb)
        separator = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(separator, "sd-crumb-sep")
        toolbar.append(separator)
        self.title_label = new_label(css_classes=("sd-person-title",))
        toolbar.append(self.title_label)
        # Inside Social it has a list on its left, so it stays next to it (sdclamp's rule for pages with a sidebar, as
        # Settings and Help), not centred
        self.sd_toolbar = Clamp(toolbar, self.CONTENT_WIDTH, start=True)
        self.widget.append(self.sd_toolbar)

        self.page_box = Gtk.Box(spacing=12, hexpand=True, vexpand=True)
        self.sd_page_scroll = Gtk.ScrolledWindow(child=Clamp(self.page_box, self.CONTENT_WIDTH, start=True),
                                                 hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        self.widget.append(self.sd_page_scroll)
        # In a narrow window (Snap at half a screen, 175 % on a small screen) their card goes on top of the boxes
        # instead of beside them, as the two columns of your Statistics; beside them it would need about 1000 effective
        # px with Social's list, wider than the screen
        self.sd_stacked = False
        from pynicotine.gtkgui.sdlayout import wrap_when_squeezed  # pylint: disable=import-outside-toplevel
        wrap_when_squeezed(self.page_box, self._on_page_squeezed)

    # Beside a chat the folders go under the profile, in the same card: the profile takes the height it needs (a long
    # text scrolls past BESIDE_MAX_HEIGHT) and the folders the rest
    BESIDE_MAX_HEIGHT = 560

    def _set_beside_layout(self, is_beside):

        # No "Social › name" row: the title bar's back button goes back, the name is on the card and Social's list shows
        # the page is open; the boxes start at the height of the list on their left
        self.sd_toolbar.set_visible(False)
        self.widget.set_vexpand(not is_beside)
        self.widget.set_margin_bottom(0 if is_beside else 12)
        self.page_box.set_vexpand(not is_beside)
        scroll = self.sd_page_scroll
        scroll.set_vexpand(not is_beside)
        scroll.set_propagate_natural_height(is_beside)
        scroll.set_max_content_height(self.BESIDE_MAX_HEIGHT if is_beside else -1)

    def _on_page_squeezed(self, is_squeezed):

        if getattr(self, "sd_borrowed_by", None) is not None:
            return  # beside a chat it's already one column

        self.sd_stacked = is_squeezed
        self.page_box.set_orientation(Gtk.Orientation.VERTICAL if is_squeezed else Gtk.Orientation.HORIZONTAL)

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

    def refresh(self):

        username = self.username

        if not username:
            return

        root = self.widget.get_root()
        focus = root.get_focus() if root is not None else None

        if isinstance(focus, Gtk.Text) and focus.is_ancestor(self.page_box):
            # Typing the note: a new status or their numbers wait, or what you wrote would be lost
            return

        if (username in self._asked_offline and username not in self.users_view.descriptions
                and core.users.login_status != UserStatus.OFFLINE and not self._is_known_offline(username)):
            # They've just connected: ask again for what didn't come while they were offline
            self.show(username)
            return

        clear_box(self.page_box)
        self.title_label.set_label(username)
        database = get_database()
        person = database.get_person(username) if database is not None else None

        description = self.users_view.descriptions.get(username)

        from pynicotine.sdprofiletext import split_profile_text  # pylint: disable=import-outside-toplevel
        description, blocks = split_profile_text(description or "")
        city = (blocks.get("city") or [""])[0]

        is_beside = getattr(self, "sd_borrowed_by", None) is not None
        self._set_beside_layout(is_beside)

        if is_beside:
            # Beside a chat, the profile of the chat's card, 16 px from its top
            self.page_box.set_orientation(Gtk.Orientation.VERTICAL)
            self.page_box.set_margin_top(16)
            self.page_box.set_valign(Gtk.Align.START)
            self._build_beside(username, description, blocks, city, person, database)
            return

        self.page_box.set_orientation(Gtk.Orientation.VERTICAL if self.sd_stacked else Gtk.Orientation.HORIZONTAL)
        self.page_box.set_margin_top(0)
        # Both columns end at the foot of the page, as the list on the left of Social and every box beside it; a taller
        # column makes the page scroll
        self.page_box.set_valign(Gtk.Align.FILL)

        left = self._build_left(username, city)
        column = FixedColumn(left)
        column.set_valign(Gtk.Align.FILL)  # the card ends where the boxes on the right end
        self.page_box.append(column)
        folders = get_browsed_folders(username, self.users_view)

        # What they wrote goes in their card, under their picture, as in your own profile; the right column is what's
        # between you two. In the order of a profile sheet, the same as yours: what they say (no title), "More about me"
        # in two columns, their rules, albums and Wishes, and the numbers at the end
        left.append(self._build_about(username, description))

        if blocks.get("sections"):
            left.append(sections_grid(blocks["sections"]))

        if blocks.get("rules") or blocks.get("recommended") or blocks.get("wishes"):
            left.append(Gtk.Separator())

        if blocks.get("rules"):
            rules_section = _section()
            rules_section.append(section_header(_("Their rules")))

            for rule in blocks["rules"]:
                rules_section.append(rule_row(rule))  # a ✓ per rule, as in your profile

            left.append(rules_section)

        if blocks.get("recommended"):
            left.append(self._build_recommended(blocks["recommended"], folders))

        if blocks.get("wishes"):
            # What they're looking for: maybe you have it
            wishes_section = _section()
            wishes_section.append(section_header(_("They're looking for"), _("From their Wishes")))
            wishes_section.append(chips(blocks["wishes"]))
            left.append(wishes_section)

        left.append(Gtk.Separator())
        left.append(self._build_numbers(username))

        # The same boxes as the card beside a chat: "Between you two" with your stars and note at its foot, what you're
        # looking for, the artists they share most, and your relationship
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)
        between_box = self._build_beside_between(username, database)
        between_box.append(self._build_private_footer(username, person, database))
        right.append(between_box)

        wish_matches = self._build_wish_matches(folders, beside=True)

        if wish_matches is not None:
            right.append(wish_matches)

        right.append(self._build_beside_artists(username))
        relationship = self.users_view._build_relationship(username, database)  # pylint: disable=protected-access
        # When the card on the left is taller, only the last box grows (its rows stay at the top), as in your profile
        relationship.set_vexpand(True)
        right.append(relationship)
        # Measured for its width alone, or it goes off the edge beside Social's list at 1366 px
        self.page_box.append(FlexColumn(right))

    # Left: who they are #

    def _build_left(self, username, city=""):

        left = _card(spacing=12)
        left.set_size_request(320, -1)
        left.set_hexpand(False)
        left.set_valign(Gtk.Align.FILL)

        # Round, as everywhere; the editor's square frame gives the same circle
        from pynicotine.gtkgui.sdpicturedialog import PictureFrame  # pylint: disable=import-outside-toplevel
        frame = PictureFrame(self._build_picture(username, size=PictureFrame.SIZE))
        frame.set_halign(Gtk.Align.CENTER)  # as your own profile, centred over the name
        left.append(frame)

        uses_souldigger = core.souldigger is not None and core.souldigger.uses_souldigger(username)
        name_row = self._build_name_row(username)
        name_row.set_halign(Gtk.Align.CENTER)
        left.append(name_row)
        status_label = self._build_status_label(username, city)
        status_label.set_halign(Gtk.Align.CENTER)
        status_label.set_xalign(0.5)
        status_label.set_justify(Gtk.Justification.CENTER)
        left.append(status_label)

        if uses_souldigger:
            row = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
            add_css_class(row, "sd-t2")  # a fact, grey as the line above (as in your own profile)
            row.append(sdlayout.first_line_icon("sd-logo-symbolic"))
            row.append(new_label(_("Uses Digsikah"), css_classes=("sd-t2",), wrap=True))
            left.append(row)

        left.append(self._build_buttons(username))
        return left

    def _build_name_row(self, username):

        name_row = Gtk.Box(spacing=8)
        name_row.append(new_label(username, css_classes=("sd-user-card-name",)))
        uses_souldigger = core.souldigger is not None and core.souldigger.uses_souldigger(username)

        if uses_souldigger:
            mark = Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah"),
                             valign=Gtk.Align.CENTER)
            add_css_class(mark, "sd-users-mark")
            name_row.append(mark)

        status = self.users_view._get_status(username)  # pylint: disable=protected-access
        dot = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(dot, "sd-status-dot")
        add_css_class(dot, {UserStatus.ONLINE: "sd-status-online", UserStatus.AWAY: "sd-status-away"}.get(
            status, "sd-status-offline"))
        name_row.append(dot)

        # Banned, in red beside the name, so it shows at a glance in every head of a person
        from pynicotine.gtkgui.sdusers import banned_badge  # pylint: disable=import-outside-toplevel
        badge = banned_badge(username)

        if badge is not None:
            name_row.append(badge)

        return name_row

    def _get_status_line(self, username, city="", extra=None):
        """("Barcelona, Spain · Online now", its tooltip or None)."""

        users_view = self.users_view
        status = users_view._get_status(username)  # pylint: disable=protected-access

        # While you're not connected, "Reconnecting…" instead of a status nobody knows
        from pynicotine.gtkgui.sdstatus import describe_person_status  # pylint: disable=import-outside-toplevel
        status_text = describe_person_status(status, getattr(users_view, "window", None))

        if (status == UserStatus.OFFLINE and core.souldigger is not None
                and core.users.login_status != UserStatus.OFFLINE):
            # Only what this program saw, for the people you follow
            last_seen = core.souldigger.get_last_seen(username)

            if last_seen:
                from pynicotine.gtkgui.sdprofile import format_when  # pylint: disable=import-outside-toplevel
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

    def _build_status_label(self, username, city="", extra=None):

        status_text, tooltip = self._get_status_line(username, city, extra)
        status_label = new_label(status_text, css_classes=("sd-t2",), wrap=True)
        status_label.set_tooltip_text(tooltip)
        return status_label

    def _build_numbers(self, username):

        users_view = self.users_view
        num_files = users_view._get_num_files(username)  # pylint: disable=protected-access
        watched_user = core.users.watched.get(username)
        speed = watched_user.stats.upload_speed if watched_user is not None else 0
        info = self.user_info.get(username)
        # While their answer is on its way, a grey bar where each number goes (the Shimmer of the lists), not "—", which
        # says "nothing"; and the rows that come with the answer keep their place, so the buttons don't jump down when
        # it arrives
        waiting = self._is_waiting(username)
        known = self._server_numbers_known(username)
        # The folders too, which the server already sends with the files
        num_folders = watched_user.stats.num_folders if watched_user is not None else 0
        # "1,500 files", as the tile beside a chat, with "120 folders" under it
        shared_text = (ngettext("%(num)s file", "%(num)s files", num_files or 0) % {"num": humanize(num_files or 0)}
                       if num_files or known else None if waiting else "—")

        if num_files and num_folders:
            shared_text += "\n" + ngettext("%(num)s folder", "%(num)s folders", num_folders) % {
                "num": humanize(num_folders)}

        rows = [
            (_("They share"), shared_text),
            (_("Upload speed"), human_speed(speed) if speed else _("Not measured yet") if known
             else None if waiting else "—")
        ]

        if info is not None:
            num_slots, num_queued, slot_available = info
            rows.append((_("Upload slots"), (_("%s · one free now") if slot_available else _("%s · all busy"))
                         % humanize(num_slots)))
            rows.append((_("In Queue"), humanize(num_queued)))

        elif waiting:
            rows.append((_("Upload slots"), None))
            rows.append((_("In Queue"), None))

        # Two by two, at the end of the card; a grey bar while it arrives
        return numbers_grid([(title, _skeleton_value() if value is None else value) for title, value in rows])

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
        add_css_class(picture, "sd-profile-picture")
        return picture

    def _build_picture(self, username, size=96):

        picture = self._get_picture(username)

        if picture is not None:
            return picture

        # No picture: their initial, big, where the picture goes (the same place in every profile)
        from pynicotine.gtkgui.sdprofile import no_picture  # pylint: disable=import-outside-toplevel
        placeholder, _inner = no_picture(username, size=size)  # the circle of the picture, as your profile
        return placeholder

    def _build_buttons(self, username):
        """The main action, Message, and beside it Follow, the bell and ···, as the row beside a chat: every button as
        wide as what it says, centred under the name. No Folders button: the Profile | Folders selector on top already
        opens them."""

        users_view = self.users_view

        # One accent button per page
        message_button = Gtk.Button(
            child=users_view._icon_and_label("sd-chat-symbolic", _("Message")))  # pylint: disable=protected-access
        add_css_class(message_button, "suggested-action")
        message_button.connect("clicked", users_view.on_message, username)

        row = self._build_beside_buttons(username)
        row.set_halign(Gtk.Align.CENTER)
        row.set_margin_top(8)
        row.prepend(message_button)
        return row

    # Beside a chat #

    def _build_beside(self, username, description, blocks, city, person, database):
        """The profile in the card beside a private chat or in a room: what they wrote, their numbers, then what's yours
        (between you, your note) and what's theirs (what you're looking for, their albums), and the artists they share
        most at the end. What has nothing to say isn't there."""

        page = self.page_box
        page.set_spacing(12)
        pane = self.get_chat_pane()

        if getattr(pane, "sd_short", False):
            # In Discover, the head alone: who, in the header of the card, then their numbers and the artists they share
            # most (in colour the ones you have too, the reason they're there). The rest is in their whole profile,
            # behind the full-width button
            pane.head.show_person(
                username, status=self.users_view._get_status(username),  # pylint: disable=protected-access
                line=self._get_status_line(username, city), picture=self._get_picture(username),
                buttons=self._build_beside_buttons(username))

            for block in (self._build_beside_facts(username), self._build_artist_chips(username)):
                if block is not None:
                    page.append(block)

            return

        folders = get_browsed_folders(username, self.users_view)
        first_moment = getattr(pane, "first_moment", None) if pane is not None else None
        first_text = None

        if first_moment:
            from pynicotine.gtkgui.widgets.textview import ChatView  # pylint: disable=import-outside-toplevel
            first_text = _("First message: %s") % ChatView.sd_day_text(first_moment)

        if pane is not None:
            # Beside their conversation, who they are is in its header, and the buttons in the header of this card. In a
            # room, both are in the header of the card
            pane.chat_head.show_person(
                username, status=self.users_view._get_status(username),  # pylint: disable=protected-access
                line=self._get_status_line(username, city, first_text), picture=self._get_picture(username))
            pane.show_buttons(self._build_beside_buttons(username))

        # What they wrote and their rules, without a box, as in your own profile
        page.append(self._build_about(username, description))

        if blocks.get("sections"):
            page.append(sections_grid(blocks["sections"]))

        if blocks.get("rules"):
            rules_section = _section()
            rules_section.append(section_header(_("Their rules")))

            for rule in blocks["rules"]:
                rules_section.append(rule_row(rule))

            page.append(rules_section)

        # One card with the folders under the profile, so the profile is short: their numbers on one line, what's
        # between you two on another, your stars and note, and their artists as chips
        facts = self._build_beside_facts(username)

        if facts is not None:
            page.append(facts)

        page.append(self._build_beside_between_line(username, database))
        page.append(self._build_private_footer(username, person, database, quiet_line=True))

        if blocks.get("recommended"):
            page.append(self._build_recommended(blocks["recommended"], folders))

        wish_matches = self._build_wish_matches(folders, section=True)

        if wish_matches is not None:
            page.append(wish_matches)

        artists = self._build_artist_chips(username)

        if artists is not None:
            page.append(artists)

    def _build_private_footer(self, username, person, database, quiet_line=False):
        """Your stars and note at the foot of "Between you two" (it's your relationship), under a line: what they are
        and that only you see them, then the stars and a real field, not a box of their own. The same in the card
        beside a chat and on the whole page."""

        footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(footer, "sd-private-line" if quiet_line else "sd-private-footer")
        heading = Gtk.Box(spacing=8)
        # Beside a chat, as "Between you two" on the line above it
        heading.append(new_label(_("Your rating"), css_classes=(
            "sd-list-strong" if quiet_line else "sd-body-strong",)))
        heading.append(new_label(_("only you can see it"), css_classes=("sd-t2",)))
        footer.append(heading)
        line = Gtk.Box(spacing=8)
        self._build_only_for_you(username, person, database, card=line, quiet=True)
        footer.append(line)
        return footer

    def _build_beside_buttons(self, username):
        """Follow, the bell and ···. No "Message" beside a chat: you're already talking; in Discover it's the first
        one. No "Folders": their list is under the profile."""

        users_view = self.users_view
        icon_and_label = users_view._icon_and_label  # pylint: disable=protected-access
        row = Gtk.Box(spacing=8)
        pane = self.get_chat_pane()

        if getattr(pane, "sd_short", False):
            message_button = Gtk.Button(child=icon_and_label("sd-chat-symbolic", _("Message")))
            message_button.connect("clicked", lambda *_args: core.privatechat.show_user(username))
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
        # answer, not "—" (nothing came). The speed in words, small, as the server hasn't measured it
        not_measured = None

        if known and not speed:
            not_measured = new_label(_("Not measured yet"), css_classes=("sd-body", "sd-t2"))
            not_measured.set_tooltip_text(_("The server measures it when someone downloads from them."))

        tiles = [
            (_("They share"), value_or_wait(ngettext("%(num)s file", "%(num)s files", num_files or 0)
                                            % {"num": humanize(num_files or 0)} if num_files or known else None)),
            (_("Upload speed"), (not_measured, "") if not_measured is not None
             else value_or_wait(human_speed(speed) if speed else None))
        ]

        if info is not None:
            num_slots, num_queued, slot_available = info
            # "3 · one free now", with its dot
            number, _separator, rest = ((_("%s · one free now") if slot_available else _("%s · all busy"))
                                        % humanize(num_slots)).partition(" ")
            tiles.append((_("Upload slots"), (number, rest) if number[:1].isdigit() else (number + " " + rest, "")))
            tiles.append((_("In Queue"), (humanize(num_queued), "")))
        else:
            tiles.append((_("Upload slots"), value_or_wait(None)))
            tiles.append((_("In Queue"), value_or_wait(None)))

        return tiles

    def _build_beside_facts(self, username):
        """Their four numbers as text ("They share 18.240 files  Upload speed 4,9 MB/s…"): the title grey, the number
        white, what it counts beside it grey (the same figures as the tiles).

        In two columns of the same width, as the specifications in Windows' Settings › System › About. As one line
        that wraps, each line would break somewhere else."""

        line = Gtk.Grid(column_homogeneous=True, column_spacing=16, row_spacing=8)
        add_css_class(line, "sd-person-facts")
        is_offline = self._is_known_offline(username)
        index = 0

        for title, (value, detail) in self._beside_number_tiles(username):
            if is_offline and value == "—":
                # Offline, a number nobody sent isn't shown; four "—" in a sentence read as broken
                continue

            fact = Gtk.Box(spacing=4)
            fact.append(new_label(title, css_classes=("sd-t2",), ellipsize=False))

            if isinstance(value, str):
                fact.append(new_label(value, css_classes=("sd-person-fact-value",), ellipsize=False))
            else:
                value.set_valign(Gtk.Align.CENTER)
                remove_css_class(value, "sd-body")  # "Not measured yet": grey and 12, as the rest of the line
                fact.append(value)

            if detail:
                # Ellipsized, so a long translation is cut at the end instead of widening the column
                fact.append(new_label(detail, css_classes=("sd-t2",)))

            line.attach(fact, index % 2, index // 2, 1, 1)
            index += 1

        if line.get_first_child() is None:
            return None

        # The two columns don't widen the card (it would take width from the conversation beside it): in a narrow card
        # the second column is cut at the end, as the grey rows
        from pynicotine.gtkgui.sdlayout import shrinkable  # pylint: disable=import-outside-toplevel
        return shrinkable(line)

    def _build_beside_between_line(self, username, database):
        """One line: "Between you two: they downloaded 8 · 215 MB  you downloaded 1 · 143 MB  History ›"."""

        rows = database.get_transfers(username=username, limit=5000) if database is not None else []
        done_up = [row for row in rows if row["direction"] == "up" and row["result"] == "done"]
        done_down = [row for row in rows if row["direction"] == "down" and row["result"] == "done"]
        num_albums = len({row["virtual_path"].rpartition("\\")[0] for row in done_down if row["virtual_path"]})

        from pynicotine.gtkgui.sdlayout import shrinkable  # pylint: disable=import-outside-toplevel

        line = Gtk.Box(spacing=16, hexpand=True)
        line.append(new_label(_("Between you two"), css_classes=("sd-list-strong",), ellipsize=False))
        size_labels = []

        for title, number, size in ((_("They downloaded"), len(done_up), sum(row["size"] or 0 for row in done_up)),
                                    (_("You downloaded"), num_albums, sum(row["size"] or 0 for row in done_down))):
            fact = Gtk.Box(spacing=4)
            fact.append(new_label(title, css_classes=("sd-t2",), ellipsize=False))
            fact.append(new_label(humanize(number), css_classes=("sd-person-fact-value",), ellipsize=False))

            if size:
                size_labels.append(new_label(human_size(size), css_classes=("sd-t2",), ellipsize=False))
                fact.append(size_labels[-1])

            line.append(fact)

        # The line doesn't widen the card, which takes half of the width: without room for it all, the sizes go
        row = Gtk.Box(spacing=16)
        add_css_class(row, "sd-person-between-line")
        space = shrinkable(line)
        space.add_tick_callback(self._show_sizes_that_fit, line, size_labels, {"needed": 0})
        row.append(space)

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
            row.append(link)

        return row

    @staticmethod
    def _show_sizes_that_fit(space, _clock, line, size_labels, state):

        width = space.get_width()

        if not size_labels or width <= 0:
            return bool(size_labels)

        if size_labels[0].get_visible():
            state["needed"] = line.measure(Gtk.Orientation.HORIZONTAL, -1)[1]

        fits = width >= state["needed"]

        for label in size_labels:
            label.set_visible(fits)

        return True

    def _build_artist_chips(self, username):
        """The artists they share most as chips, without a box; nothing until something is known."""

        box = self._build_beside_artists(username)

        if not get_artist_counts(username, self.users_view) and not any(
                like.strip() for like in self.interests.get(username, [])):
            return None

        # The content of the box, without the box: its header goes, its chips stay
        content = box.get_last_child()
        box.remove(content)
        content.set_vexpand(False)
        remove_css_class(content, "sd-dash-content")
        add_css_class(content, "sd-person-chips")
        content.set_spacing(4)
        return content

    def _build_beside_between(self, username, database):
        """In a box: what each of you downloaded from the other, and the last files."""

        rows = database.get_transfers(username=username, limit=5000) if database is not None else []
        link = None

        if rows:
            link = Gtk.Button(valign=Gtk.Align.CENTER)
            content = Gtk.Box(spacing=4)
            content.append(Gtk.Label(label=_("History")))
            content.append(Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER))
            link.set_child(content)
            add_css_class(link, "flat")
            add_css_class(link, "sd-link")
            add_css_class(link, "sd-dash-link")
            link.connect("clicked", self.on_show_history, username, rows[0]["direction"])

        box, content = _dash_box("sd-fl-arrow-sort-symbolic", _("Between you two"), (link,) if link else ())
        done_up = [row for row in rows if row["direction"] == "up" and row["result"] == "done"]
        done_down = [row for row in rows if row["direction"] == "down" and row["result"] == "done"]
        num_albums = len({row["virtual_path"].rpartition("\\")[0] for row in done_down if row["virtual_path"]})

        figures = Gtk.Grid(column_homogeneous=True, column_spacing=12, vexpand=False)
        size_up = sum(row["size"] or 0 for row in done_up)
        size_down = sum(row["size"] or 0 for row in done_down)
        figures.attach(_value_tile(_("They downloaded"), humanize(len(done_up)),
                                   human_size(size_up) if done_up else ""), 0, 0, 1, 1)
        figures.attach(_value_tile(_("You downloaded"), humanize(num_albums),
                                   human_size(size_down) if done_down else ""), 1, 0, 1, 1)
        content.append(figures)

        if not rows:
            content.append(readable_text(new_label(
                _("You haven't exchanged any files yet."), css_classes=("sd-t2",), wrap=True)))
            return box

        recent, repeats = group_repeated(rows, 2)
        content.append(history_grid(recent, show_username=False, two_lines=True, repeats=repeats))
        return box

    def _build_beside_artists(self, username):
        """The artists they share most as chips; in colour the ones you have too."""

        box, content = _dash_box("sd-music-note-symbolic", _("Artists they share most"))
        counts = get_artist_counts(username, self.users_view)
        # Before you open their Folders, their "I like" list on Soulseek (in Digsikah it's filled with the artists they
        # share most); their folders, once open, say it better
        likes = [] if counts else [like for like in self.interests.get(username, []) if like.strip()][:12]

        if not counts and not likes:
            content.append(readable_text(new_label(
                _("Open their Folders to see the artists they share most and the ones you have in common."),
                css_classes=("sd-t2",), wrap=True)))
            return box

        from pynicotine.gtkgui.sddiscover import _create_wrap_box  # pylint: disable=import-outside-toplevel

        own_artists = {artist.lower() for artist, _count in get_own_top_artists(100000)}
        wrap = _create_wrap_box()
        wrap.set_size_request(-1, -1)
        has_common = False
        artists = [artist for artist, _count in counts.most_common(12)] if counts else likes

        for artist in artists:
            button = Gtk.Button(label=artist, tooltip_text=_("Search their folders for this artist"))
            add_css_class(button, "sd-chat-tag")

            if artist.lower() in own_artists:
                add_css_class(button, "sd-chat-tag-common")
                has_common = True

            button.connect("clicked", self.on_artist_clicked, artist)
            wrap.append(button)

        content.append(wrap)

        if likes:
            note = (_("From their interests on Soulseek. In color, the ones you have too.") if has_common
                    else _("From their interests on Soulseek."))
            content.append(readable_text(new_label(note, css_classes=("sd-t2",), wrap=True)))

        elif has_common:
            content.append(readable_text(new_label(
                _("In color, the ones you have too."), css_classes=("sd-t2",), wrap=True)))

        return box

    # Right #

    def _build_about(self, username, description):

        card = _section()

        if description:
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

    def _build_only_for_you(self, username, person, database, card=None, quiet=False):

        users_view = self.users_view
        card = card if card is not None else _card(_("Only for you"))

        # The same stars and note as the card in Users, saved by themselves
        stars_row = Gtk.Box(spacing=8)
        stars_box = Gtk.Box(spacing=2)
        add_css_class(stars_box, "sd-rating-stars")
        stars = (person["stars"] if person is not None else None) or 0
        star_buttons = []
        paint_stars = users_view._paint_stars  # pylint: disable=protected-access

        for number in range(1, 6):
            star = Gtk.Button(icon_name="sd-star-symbolic", tooltip_text=ngettext(
                "%(num)s star", "%(num)s stars", number) % {"num": number})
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
        stars_row.append(stars_box)

        if not quiet:
            stars_row.append(new_label(_("Your rating (private)"), css_classes=("sd-t2",)))

        card.append(stars_row)

        note_entry = Gtk.Entry(text=(person["private_note"] if person is not None else None) or "",
                               placeholder_text=_("Your note (private)"), sensitive=database is not None,
                               hexpand=False, width_chars=1 if quiet else -1,
                               max_width_chars=1 if quiet else -1)
        add_css_class(note_entry, "sd-note-entry")

        if quiet:
            # The field hugs its text, the placeholder or the note, 8 px each side (up to 320)
            def fit_note_width(*_args):
                text = note_entry.get_text() or note_entry.get_placeholder_text() or ""
                # Measured with the field's own text (12 px from the CSS, known once it's shown)
                text_widget = note_entry.get_first_child() or note_entry
                text_width, _height = text_widget.create_pango_layout(text).get_pixel_size()
                note_entry.set_size_request(min(text_width + 16 + 2, 320), -1)

            note_entry.connect("changed", fit_note_width)
            # Its 12 px are known only once its style is computed, a frame or two after it's shown
            frames = [0]

            def on_tick(*_args):
                fit_note_width()
                frames[0] += 1
                return frames[0] < 3

            note_entry.connect("map", lambda *_args: (frames.__setitem__(0, 0), note_entry.add_tick_callback(on_tick)))
            fit_note_width()

        note_entry.connect("activate", users_view.on_note_changed, username)
        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", lambda *_args: users_view.on_note_changed(note_entry, username))
        note_entry.add_controller(focus_controller)
        card.append(note_entry)

        return card

    def on_show_history(self, _button, username, direction):
        self.users_view.own_profile.show_person_history(username, direction)

    def _build_wish_matches(self, folders, beside=False, section=False):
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

        if section:
            box = card = _section()
            card.append(section_header(_("Things you're looking for")))
        elif beside:
            box, card = _dash_box("sd-sparkle-symbolic", _("Things you're looking for"))
        else:
            box = card = _card(_("Things you're looking for"))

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

        return box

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

    def on_back(self, *_args):
        self.users_view.hide_person_profile()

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
