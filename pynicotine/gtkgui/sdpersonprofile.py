# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Someone else's profile, the whole page wide, as W-Perfils (D-372).

The same layout as your own profile: on the left their picture, name, status and numbers with the
buttons; on the right «About Me», «Only for You» (your private rating and note, what you've downloaded
from each other), the artists they share most, their rules and your relationship. The card in Users stays
as the quick view."""

import time

from collections import Counter

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.sdprofile import _artist_and_album_from_path
from pynicotine.gtkgui.sdprofile import _bar
from pynicotine.gtkgui.sdprofile import _card
from pynicotine.gtkgui.sdprofile import _clear
from pynicotine.gtkgui.sdprofile import _get_database
from pynicotine.gtkgui.sdprofile import _label
from pynicotine.gtkgui.sdprofile import _section
from pynicotine.gtkgui.sdprofile import chips
from pynicotine.gtkgui.sdprofile import numbers_grid
from pynicotine.gtkgui.sdprofile import rule_row
from pynicotine.gtkgui.sdprofile import section_header
from pynicotine.gtkgui.sdprofile import sections_grid
from pynicotine.gtkgui.sdprofile import long_text
from pynicotine.gtkgui.sdprofile import get_own_top_artists
from pynicotine.gtkgui.sdprofile import history_grid
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.search import SearchMode
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size
from pynicotine.utils import human_speed
from pynicotine.utils import humanize


def get_browsed_folders(username, users_view=None):
    """{folder path: [file names]} of their list, if you've browsed it, or if Discover already asked for it
    to compare it with yours (PC test of 8b7d813); None if not."""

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


def get_artist_counts(username, users_view=None):
    """Files per artist in their list, if you've browsed it: the folder above each album."""

    folders = get_browsed_folders(username, users_view)

    if not folders:
        return None

    counts = Counter()

    for folder_path, files in folders.items():
        # The same rules as your own artists: «Artist - Album», or the folder above if it can be an artist (never
        # «[VA]», «OST», a genre such as «jazz»…)
        artist, _album = _artist_and_album_from_path(folder_path + "\\_")

        if artist and files:
            counts[artist] += len(files)

    return counts


def find_folder_by_title(folders, title):
    """A folder they recommend (D-490), from its name as their profile says it («Album» or «Artist - CD1»)."""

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
    """A short grey bar that pulses where a number will go (D-596), as the rows of the lists (D-458)."""

    bar = Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.END, accessible_role=Gtk.AccessibleRole.PRESENTATION)
    bar.set_size_request(width, -1)
    add_css_class(bar, "sd-skeleton-bar")
    return bar


def _dash_box(icon_name, title, controls=()):
    """D-728: a box with its 48 px header (D-625), the same as the boxes of your own profile (D-713)."""

    from pynicotine.gtkgui.sdprofile import OwnProfileView  # pylint: disable=import-outside-toplevel
    return OwnProfileView._dash_box(None, icon_name, title, controls)  # pylint: disable=protected-access


def _split_number(text):
    """«18.240 files» → («18.240», «files»): the number big, the rest beside it in grey (D-713)."""

    number, _separator, rest = text.partition(" ")
    rest = rest.lstrip("· ")
    return (number, rest) if number[:1].isdigit() else (text, "")


def _value_tile(title, value, detail=""):
    """A tile with a figure that isn't a button: its title, and the number with what it counts beside it."""

    tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
    add_css_class(tile, "sd-dash-tile-static")
    tile.append(_label(title, css_classes=("sd-t2",)))

    if not isinstance(value, str):
        value.set_halign(Gtk.Align.START)
        tile.append(value)
        return tile

    baseline = getattr(Gtk.Align, "BASELINE_FILL", Gtk.Align.BASELINE)
    value_row = Gtk.Box(spacing=8)
    value_label = _label(value, css_classes=("sd-profile-tile-value",), ellipsize=False)
    value_label.set_valign(baseline)
    value_row.append(value_label)

    if detail:
        detail_label = _label(detail, css_classes=("sd-body", "sd-t2"))
        detail_label.set_valign(baseline)
        value_row.append(detail_label)

    tile.append(value_row)
    return tile

class PersonProfileView:

    CONTENT_WIDTH = 1000  # as your own profile (D-345)
    BETWEEN_YOU_ROWS = 4  # D-510
    ANSWER_TIMEOUT = 20  # seconds without their profile before we say they didn't answer (D-423)

    def __init__(self, users_view):

        self.users_view = users_view
        self.username = None
        self.user_info = {}  # username: (num_upload_slots, num_queued_uploads, slot_available)
        self._asked_at = {}  # username: when we asked for their profile (D-423)
        self._answer_timer = None

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=12, margin_end=12,
                              margin_bottom=12, hexpand=True, vexpand=True)
        add_css_class(self.widget, "sd-own-profile")

        # ← and «Users › name», lined up with the page below, as in W-Perfils
        toolbar = Gtk.Box(spacing=8, margin_top=8)
        add_css_class(toolbar, "sd-own-profile-bar")
        back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", tooltip_text=_("Back to Social"),
                                 valign=Gtk.Align.CENTER)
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
        self.title_label = _label(css_classes=("sd-person-title",))
        toolbar.append(self.title_label)
        self.widget.append(Clamp(toolbar, self.CONTENT_WIDTH))

        self.page_box = Gtk.Box(spacing=12, hexpand=True, vexpand=True)
        self.widget.append(Gtk.ScrolledWindow(child=Clamp(self.page_box, self.CONTENT_WIDTH),
                                              hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))

    # Showing #

    def show(self, username):

        self.username = username

        if core.users.login_status != UserStatus.OFFLINE:
            # Their picture, text and upload slots
            core.userinfo.show_user(username, refresh=True, switch_page=False)

            if username not in core.users.countries:
                # D-507: the country comes from their address, as in the rooms
                core.users.request_ip_address(username)

            self._asked_at[username] = time.monotonic()

            # D-423: if no answer comes, say so instead of waiting for ever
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

        _clear(self.page_box)
        self.title_label.set_label(username)
        database = _get_database()
        person = database.get_person(username) if database is not None else None

        description = self.users_view.descriptions.get(username)

        from pynicotine.sdprofiletext import split_profile_text  # pylint: disable=import-outside-toplevel
        description, blocks = split_profile_text(description or "")
        city = (blocks.get("city") or [""])[0]

        if getattr(self, "sd_borrowed_by", None) is not None:
            # D-728: beside a chat, the profile of the chat's card, 16 px under the tabs as the folders
            self.page_box.set_orientation(Gtk.Orientation.VERTICAL)
            self.page_box.set_margin_top(16)
            self._build_beside(username, description, blocks, city, person, database)
            return

        self.page_box.set_orientation(Gtk.Orientation.HORIZONTAL)
        self.page_box.set_margin_top(0)

        left = self._build_left(username, city)
        self.page_box.append(FixedColumn(left))
        folders = get_browsed_folders(username, self.users_view)

        # D-529: what they wrote goes in their card, under their picture, as in your own profile; the right column
        # is what's between you two. D-602: in the order of a profile sheet, the same as yours: what they say
        # (no title), «More about me» in two columns, their rules, albums and Wishes, and the numbers at the end
        left.append(self._build_about(username, description))

        if blocks.get("sections"):
            left.append(sections_grid(blocks["sections"]))

        if blocks.get("rules") or blocks.get("recommended") or blocks.get("wishes"):
            left.append(Gtk.Separator())

        if blocks.get("rules"):
            rules_section = _section()
            rules_section.append(section_header(_("Their rules")))

            for rule in blocks["rules"]:
                rules_section.append(rule_row(rule))  # D-713: a ✓ per rule, as in your profile

            left.append(rules_section)

        if blocks.get("recommended"):
            left.append(self._build_recommended(blocks["recommended"], folders))

        if blocks.get("wishes"):
            # Their «Looking for» (W-Perfils): maybe you have it
            wishes_section = _section()
            wishes_section.append(section_header(_("They're looking for"), _("From their Wishes")))
            wishes_section.append(chips(blocks["wishes"]))
            left.append(wishes_section)

        left.append(Gtk.Separator())
        left.append(self._build_numbers(username))

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)
        right.append(self._build_only_for_you(username, person, database))
        right.append(self._build_between_you(username, database))

        wish_matches = self._build_wish_matches(folders)

        if wish_matches is not None:
            right.append(wish_matches)

        right.append(self._build_artists(username))
        right.append(self.users_view._build_relationship(username, database))  # pylint: disable=protected-access
        self.page_box.append(right)

    # Left: who they are #

    def _build_left(self, username, city=""):

        left = _card(spacing=12)
        left.set_size_request(320, -1)
        left.set_hexpand(False)
        left.set_valign(Gtk.Align.START)

        # D-729: round, as everywhere; the editor's square frame gives the same circle
        from pynicotine.gtkgui.sdpicturedialog import PictureFrame  # pylint: disable=import-outside-toplevel
        frame = PictureFrame(self._build_picture(username, size=PictureFrame.SIZE))
        frame.set_halign(Gtk.Align.CENTER)  # D-749: as your own profile (D-742), centred over the name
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
            add_css_class(row, "sd-t2")  # D-675: a fact, grey as the line above (as in your own profile)
            row.append(Gtk.Image(icon_name="sd-logo-symbolic", valign=Gtk.Align.START))
            row.append(_label(_("Uses Digsikah"), css_classes=("sd-t2",), wrap=True))
            left.append(row)

        left.append(self._build_buttons(username))
        return left

    def _build_name_row(self, username):

        name_row = Gtk.Box(spacing=8)
        name_row.append(_label(username, css_classes=("sd-user-card-name",)))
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
        return name_row

    def _build_status_label(self, username, city="", extra=None):

        users_view = self.users_view
        status = users_view._get_status(username)  # pylint: disable=protected-access

        # While you're not connected, «Reconnecting…» instead of a status nobody knows
        from pynicotine.gtkgui.sdstatus import describe_person_status  # pylint: disable=import-outside-toplevel
        status_text = describe_person_status(status, getattr(users_view, "window", None))

        if (status == UserStatus.OFFLINE and core.souldigger is not None
                and core.users.login_status != UserStatus.OFFLINE):
            # D-491: only what this program saw, for the people you follow
            last_seen = core.souldigger.get_last_seen(username)

            if last_seen:
                from pynicotine.gtkgui.sdprofile import format_when  # pylint: disable=import-outside-toplevel
                status_text = _("Last seen %s") % format_when(last_seen)

        # D-507: «Barcelona, Spain · Online now»; the country from their address, the city if they wrote it
        country_code = core.users.countries.get(username)
        country = core.network_filter.COUNTRIES.get(country_code) if country_code else None
        place = ", ".join(part for part in (city, country) if part)
        place = format_country(country_code, place) if country else place  # D-655: «🇪🇸 Barcelona, Spain»
        status_text = " · ".join(part for part in (place, status_text, extra) if part)
        status_label = _label(status_text, css_classes=("sd-t2",), wrap=True)

        if country_code:
            status_label.set_tooltip_text(_("The country comes from their address. With a VPN it may be another one."))

        return status_label

    def _build_numbers(self, username):

        users_view = self.users_view
        num_files = users_view._get_num_files(username)  # pylint: disable=protected-access
        watched_user = core.users.watched.get(username)
        speed = watched_user.stats.upload_speed if watched_user is not None else 0
        info = self.user_info.get(username)
        # D-596: while their answer is on its way, a grey bar where each number goes (the Shimmer of the lists),
        # not «—», which says «nothing»; and the rows that come with the answer keep their place, so the buttons
        # don't jump down when it arrives
        waiting = self._is_waiting(username)
        known = self._server_numbers_known(username)
        rows = [
            (_("They share"), humanize(num_files) if num_files else "0" if known else None if waiting else "—"),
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

        # D-602: two by two, at the end of the card; a grey bar while it arrives (D-596)
        return numbers_grid([(title, _skeleton_value() if value is None else value) for title, value in rows])

    def _build_picture(self, username, size=96):

        picture_bytes = self.users_view.pictures.get(username)

        if picture_bytes:
            try:
                texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(picture_bytes))
                picture = Gtk.Picture(paintable=texture, can_shrink=True, content_fit=Gtk.ContentFit.COVER)
                add_css_class(picture, "sd-profile-picture")
                return picture

            except GLib.Error:
                pass

        # No picture: their initial, big, where the picture goes (the same place in every profile)
        from pynicotine.gtkgui.sdprofile import no_picture  # pylint: disable=import-outside-toplevel
        placeholder, _inner = no_picture(username, size=size)  # D-729: the circle of the picture, as your profile
        return placeholder

    def _build_buttons(self, username):

        users_view = self.users_view
        grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True, margin_top=8)

        # Browse is the main action here (one accent button per page, D-360)
        browse = users_view._icon_and_label("sd-browse-symbolic", _("Folders"))  # pylint: disable=protected-access
        browse_button = Gtk.Button(child=browse)
        add_css_class(browse_button, "suggested-action")
        browse_button.connect("clicked", self.on_browse, username)
        grid.attach(browse_button, 0, 0, 1, 1)

        from pynicotine.gtkgui.sdusers import is_following  # pylint: disable=import-outside-toplevel

        icon_and_label = users_view._icon_and_label  # pylint: disable=protected-access

        if is_following(username):
            follow_button = Gtk.Button(child=icon_and_label("sd-person-symbolic", _("Following")),
                                       tooltip_text=_("Click to stop following them"))
            follow_button.connect("clicked", self.on_unfollow, username)
        else:
            follow_button = Gtk.Button(child=icon_and_label("sd-person-add-symbolic", _("Follow")))
            follow_button.connect("clicked", self.on_follow, username)

        # D-677: the bell beside «Following», to get an alert when they come online, go away or go offline
        from pynicotine.gtkgui.sdusers import is_alerting  # pylint: disable=import-outside-toplevel

        follow_button.set_hexpand(True)
        alerting = is_alerting(username)
        bell_button = Gtk.ToggleButton(icon_name="sd-activity-symbolic", active=alerting,
                                       tooltip_text=(_("Stop alerting me when they come online") if alerting
                                                     else _("Alert me when they come online")))
        bell_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Alert me when they come online")])
        bell_button.connect("toggled", self.on_bell_toggled, username)

        follow_box = Gtk.Box(spacing=8)
        follow_box.append(follow_button)
        follow_box.append(bell_button)
        grid.attach(follow_box, 1, 0, 1, 1)

        message_button = Gtk.Button(
            child=users_view._icon_and_label("sd-chat-symbolic", _("Message")))  # pylint: disable=protected-access
        message_button.connect("clicked", users_view.on_message, username)
        grid.attach(message_button, 0, 1, 1, 1)

        more_button = Gtk.MenuButton(
            child=users_view._icon_and_label("sd-more-symbolic", _("More")))  # pylint: disable=protected-access
        users_view.more_menu.set_menu_button(more_button)
        grid.attach(more_button, 1, 1, 1, 1)
        return grid

    # Beside a chat (D-728) #

    def _build_beside(self, username, description, blocks, city, person, database):
        """The profile in the card beside a private chat, as wide as their folders: who they are at the top,
        their numbers in four tiles, then what's yours (between you, your note) and what's theirs (what you're
        looking for, their albums, their new folders), and the artists they share most at the end. A box
        with nothing to say isn't there."""

        page = self.page_box
        page.set_spacing(12)
        pane = self.get_chat_pane()
        folders = get_browsed_folders(username, self.users_view)

        # Who: the square picture, and beside it the name, where and since when, and the buttons at its foot
        top = Gtk.Box(spacing=16, vexpand=False)  # the spacer in it fills only the photo's height
        picture = self._build_picture(username)
        frame = Gtk.Box(overflow=Gtk.Overflow.HIDDEN, valign=Gtk.Align.START, hexpand=False)
        frame.set_size_request(96, 96)
        add_css_class(frame, "sd-chat-profile-picture")
        picture.set_hexpand(False)
        picture.set_size_request(96, 96)
        frame.append(picture)
        top.append(frame)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        texts.append(self._build_name_row(username))
        first_moment = getattr(pane, "first_moment", None) if pane is not None else None
        first_text = None

        if first_moment:
            from pynicotine.gtkgui.widgets.textview import ChatView  # pylint: disable=import-outside-toplevel
            first_text = _("First message: %s") % ChatView.sd_day_text(first_moment)

        texts.append(self._build_status_label(username, city, first_text))
        texts.append(Gtk.Box(vexpand=True))
        texts.append(self._build_beside_buttons(username))
        top.append(texts)
        page.append(top)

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

        page.append(self._build_beside_numbers(username))

        # Two columns: on the left what's between you two, on the right what's theirs
        columns = Gtk.Grid(column_homogeneous=True, column_spacing=12)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.START)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.START)
        columns.attach(left, 0, 0, 1, 1)
        columns.attach(right, 1, 0, 1, 1)

        between_box = self._build_beside_between(username, database)
        left.append(between_box)

        # D-728 (Víctor): your stars and note, only for you, at the foot of «Between you two» (it's your relation),
        # under a line: the lock, the stars and a real field, small and grey, not a box of their own
        footer = Gtk.Box(spacing=8)
        add_css_class(footer, "sd-private-footer")
        footer.append(Gtk.Image(icon_name="sd-lock-symbolic", tooltip_text=_("Only for you"),
                                valign=Gtk.Align.CENTER))
        self._build_only_for_you(username, person, database, card=footer, quiet=True)
        between_box.append(footer)

        wish_matches = self._build_wish_matches(folders, beside=True)

        if wish_matches is not None:
            right.append(wish_matches)

        if blocks.get("recommended"):
            box, content = _dash_box("sd-fl-album-symbolic", _("Albums they recommend"))
            content.set_spacing(4)
            self._build_recommended(blocks["recommended"], folders, card=content)
            right.append(box)

        new_folders = pane._get_new_folders() if pane is not None and hasattr(pane, "_get_new_folders") else []

        if new_folders:  # pylint: disable=protected-access
            box, content = _dash_box("sd-folder-add-symbolic", _("Their new folders"))
            content.set_spacing(8)

            for line in new_folders:
                content.append(line)

            right.append(box)

        artists = self._build_beside_artists(username)
        columns.set_vexpand(False)  # the spare height stays at the end, not inside the boxes
        artists.set_vexpand(False)

        # D-731: the artists are theirs too: always at the end of the right column, so both columns start on the
        # same line and the box doesn't jump under the columns when they have new folders or recommended albums
        right.append(artists)
        page.append(columns)


    def _build_beside_buttons(self, username):
        """Folders (the main action), Follow, the bell and ···. No «Message»: you're already talking (D-728)."""

        users_view = self.users_view
        icon_and_label = users_view._icon_and_label  # pylint: disable=protected-access
        row = Gtk.Box(spacing=8)

        browse_button = Gtk.Button(child=icon_and_label("sd-browse-symbolic", _("Folders")))
        add_css_class(browse_button, "suggested-action")
        browse_button.connect("clicked", self.on_browse, username)
        row.append(browse_button)

        from pynicotine.gtkgui.sdusers import is_alerting  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import is_following  # pylint: disable=import-outside-toplevel

        if is_following(username):
            follow_button = Gtk.Button(child=icon_and_label("sd-person-symbolic", _("Following")),
                                       tooltip_text=_("Click to stop following them"))
            follow_button.connect("clicked", self.on_unfollow, username)
        else:
            follow_button = Gtk.Button(child=icon_and_label("sd-person-add-symbolic", _("Follow")))
            follow_button.connect("clicked", self.on_follow, username)

        row.append(follow_button)

        alerting = is_alerting(username)
        bell_button = Gtk.ToggleButton(icon_name="sd-activity-symbolic", active=alerting,
                                       tooltip_text=(_("Stop alerting me when they come online") if alerting
                                                     else _("Alert me when they come online")))
        bell_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Alert me when they come online")])
        bell_button.connect("toggled", self.on_bell_toggled, username)
        row.append(bell_button)

        more_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"))
        more_button.update_property([Gtk.AccessibleProperty.LABEL], [_("More")])
        users_view.more_menu.set_menu_button(more_button)
        row.append(more_button)
        return row

    def _build_beside_numbers(self, username):
        """Their four numbers in tiles, as the tiles of your own profile: the number big, what it counts beside."""

        users_view = self.users_view
        num_files = users_view._get_num_files(username)  # pylint: disable=protected-access
        watched_user = core.users.watched.get(username)
        speed = watched_user.stats.upload_speed if watched_user is not None else 0
        info = self.user_info.get(username)
        waiting = self._is_waiting(username)

        known = self._server_numbers_known(username)

        def value_or_wait(text):
            # D-596: a grey bar while their answer is on its way, «—» if it didn't come
            return _split_number(text) if text else ((_skeleton_value(), "") if waiting else ("—", ""))

        # D-730: the server sends 0 files and speed 0 when they share nothing or nobody has downloaded from them
        # yet: that's an answer, not «—» (nothing came). The speed in words, small, as the server hasn't measured it
        not_measured = None

        if known and not speed:
            not_measured = _label(_("Not measured yet"), css_classes=("sd-body", "sd-t2"))
            not_measured.set_tooltip_text(_("The server measures it when someone downloads from them."))

        tiles = [
            (_("They share"), value_or_wait(ngettext("%(num)s file", "%(num)s files", num_files or 0)
                                            % {"num": humanize(num_files or 0)} if num_files or known else None)),
            (_("Upload speed"), (not_measured, "") if not_measured is not None
             else value_or_wait(human_speed(speed) if speed else None))
        ]

        if info is not None:
            num_slots, num_queued, slot_available = info
            tiles.append((_("Upload slots"), _split_number(
                (_("%s · one free now") if slot_available else _("%s · all busy")) % humanize(num_slots))))
            tiles.append((_("In Queue"), (humanize(num_queued), "")))
        else:
            tiles.append((_("Upload slots"), value_or_wait(None)))
            tiles.append((_("In Queue"), value_or_wait(None)))

        grid = Gtk.Grid(column_homogeneous=True, column_spacing=12)

        for column, (title, (value, detail)) in enumerate(tiles):
            grid.attach(_value_tile(title, value, detail), column, 0, 1, 1)

        return grid

    def _build_beside_between(self, username, database):
        """D-510 in a box: what each of you downloaded from the other, and the last files."""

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

        figures = Gtk.Grid(column_homogeneous=True, column_spacing=12)
        size_up = sum(row["size"] or 0 for row in done_up)
        size_down = sum(row["size"] or 0 for row in done_down)
        figures.attach(_value_tile(_("They downloaded"), humanize(len(done_up)),
                                   human_size(size_up) if done_up else ""), 0, 0, 1, 1)
        figures.attach(_value_tile(_("You downloaded"), humanize(num_albums),
                                   human_size(size_down) if done_down else ""), 1, 0, 1, 1)
        content.append(figures)

        if not rows:
            content.append(_label(_("You haven't exchanged any files yet."), css_classes=("sd-t2",), wrap=True))
            return box

        content.append(history_grid(rows[:2], show_username=False, two_lines=True))
        return box

    def _build_beside_artists(self, username):
        """The artists they share most as chips; in colour the ones you have too."""

        box, content = _dash_box("sd-music-note-symbolic", _("Artists they share most"))
        counts = get_artist_counts(username, self.users_view)

        if not counts:
            content.append(_label(_("Open their Folders to see the artists they share most and the ones you have "
                                    "in common."), css_classes=("sd-t2",), wrap=True))
            return box

        from pynicotine.gtkgui.sddiscover import _create_wrap_box  # pylint: disable=import-outside-toplevel

        own_artists = {artist.lower() for artist, _count in get_own_top_artists(100000)}
        wrap = _create_wrap_box()
        wrap.set_size_request(-1, -1)
        has_common = False

        for artist, _count in counts.most_common(12):
            button = Gtk.Button(label=artist, tooltip_text=_("Search their folders for this artist"))
            add_css_class(button, "sd-chat-tag")

            if artist.lower() in own_artists:
                add_css_class(button, "sd-chat-tag-common")
                has_common = True

            button.connect("clicked", self.on_artist_clicked, artist)
            wrap.append(button)

        content.append(wrap)

        if has_common:
            content.append(_label(_("In color, the ones you have too."), css_classes=("sd-t2",), wrap=True))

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
            elif asked_at is not None and time.monotonic() - asked_at > self.ANSWER_TIMEOUT:
                # D-423: an error says what happened, the likely cause and what you can do
                text = _("They didn't answer. They may have just gone offline.")
                no_answer = True
            else:
                text = _("Asking for their profile…")
                waiting = True

            row = Gtk.Box(spacing=8)

            if waiting:
                # The progress ring of every wait (D-404), small, next to the text
                spinner = Gtk.Spinner(spinning=True, valign=Gtk.Align.CENTER)
                add_css_class(spinner, "sd-inline-spinner")
                row.append(spinner)

            row.append(_label(text, css_classes=("sd-t2",), wrap=True))

            if no_answer:
                retry = Gtk.Button(label=_("Try again"), valign=Gtk.Align.CENTER)
                with_icon(retry, "sd-retry-symbolic")  # D-521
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

        if quiet:
            stars_box.set_tooltip_text(_("Your rating (private)"))
        else:
            stars_row.append(_label(_("Your rating (private)"), css_classes=("sd-t2",)))

        card.append(stars_row)

        note_entry = Gtk.Entry(text=(person["private_note"] if person is not None else None) or "",
                               placeholder_text=_("Your note (private)"), sensitive=database is not None,
                               hexpand=False, width_chars=1 if quiet else -1,
                               max_width_chars=1 if quiet else -1)
        add_css_class(note_entry, "sd-note-entry")

        if quiet:
            # D-728 (Víctor): the field hugs its text, the placeholder or the note, 8 px each side (up to 320)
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

    def _build_between_you(self, username, database):
        """D-510: what you've exchanged, the last few files and «Show all in your history»."""

        card = _card(spacing=8)
        header = Gtk.Box(spacing=8)
        header.append(_label(_("Between you two"), css_classes=("sd-profile-card-title",), hexpand=True))
        card.append(header)

        rows = database.get_transfers(username=username, limit=5000) if database is not None else []
        done_up = [row for row in rows if row["direction"] == "up" and row["result"] == "done"]
        done_down = [row for row in rows if row["direction"] == "down" and row["result"] == "done"]
        num_albums = len({row["virtual_path"].rpartition("\\")[0] for row in done_down if row["virtual_path"]})

        figures = Gtk.FlowBox(homogeneous=True, min_children_per_line=1, max_children_per_line=2,
                              column_spacing=48, row_spacing=8, selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(figures, "sd-dashboard-halves")

        for title, value in (
            (_("They downloaded"),
             ngettext("%(num)s file", "%(num)s files", len(done_up)) % {"num": humanize(len(done_up))}
             + " · " + human_size(sum(row["size"] or 0 for row in done_up))),
            (_("You downloaded"),
             ngettext("%(num)s album", "%(num)s albums", num_albums) % {"num": humanize(num_albums)}
             + " · " + human_size(sum(row["size"] or 0 for row in done_down)))
        ):
            figure = Gtk.Box(spacing=8)
            figure.append(_label(title, css_classes=("sd-t2",), hexpand=True))
            figure.append(_label(value, css_classes=("sd-profile-value",), ellipsize=False))
            figures.append(figure)

        card.append(figures)

        if not rows:
            card.append(_label(_("You haven't exchanged any files yet."), css_classes=("sd-t2",)))
            return card

        show_all = Gtk.Button(label=_("Show all in your history"), valign=Gtk.Align.CENTER)
        add_css_class(show_all, "flat")
        add_css_class(show_all, "sd-link")
        show_all.connect("clicked", self.on_show_history, username, rows[0]["direction"])
        header.append(show_all)

        separator = Gtk.Separator(margin_top=4, margin_bottom=4)
        card.append(separator)

        card.append(history_grid(rows[:self.BETWEEN_YOU_ROWS], show_username=False, two_lines=True))

        return card

    def on_show_history(self, _button, username, direction):
        self.users_view.own_profile.show_person_history(username, direction)

    def _build_wish_matches(self, folders, beside=False):
        """D-487: «They have N things from your Wishes», once you've browsed their list. Nothing if not."""

        if not folders:
            return None

        from pynicotine.sdprofiletext import find_wish_matches  # pylint: disable=import-outside-toplevel

        database = _get_database()
        wishes = [row["query"] for row in database.get_wishes() if row["state"] in {"pending", "found"}] \
            if database is not None else list(core.search.wishlist)
        matches = find_wish_matches(wishes, folders)

        if not matches:
            return None

        if beside:
            box, card = _dash_box("sd-sparkle-symbolic", _("Things you're looking for"))
        else:
            box = card = _card(_("Things you're looking for"))

        card.append(_label(ngettext("They have %(num)s thing from your Wishes.",
                                    "They have %(num)s things from your Wishes.",
                                    len(matches)) % {"num": humanize(len(matches))},
                           css_classes=("sd-t2",), wrap=True))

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
            line.append(_label(ngettext("%(num)s folder", "%(num)s folders", len(folder_paths))
                               % {"num": humanize(len(folder_paths))}, css_classes=("sd-t2",), ellipsize=False))
            card.append(line)

        return box

    def _build_recommended(self, titles, folders, card=None):
        """D-490: the folders they recommend. With their list browsed, each one opens in Folders."""

        if card is None:
            card = _section()
            card.append(section_header(_("Albums they recommend")))

        for title in titles:
            line = Gtk.Box(spacing=8)
            icon = Gtk.Image(icon_name="sd-fl-album-symbolic", valign=Gtk.Align.CENTER)
            add_css_class(icon, "sd-accent")  # D-602: the same icon as in your own profile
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

    def _build_artists(self, username):

        card = _card(_("Artists they share most"))
        counts = get_artist_counts(username, self.users_view)

        if not counts:
            # Only from their list: we don't ask for it without you knowing. No «Browse» button: «Folders» is the
            # sub-tab right above (D-486)
            card.append(_label(_("Open their Folders to see the artists they share most and the ones you have "
                                 "in common."), css_classes=("sd-t2",), wrap=True, hexpand=True))
            return card

        top = counts.most_common(6)
        maximum = top[0][1]

        for index, (artist, count) in enumerate(top, start=1):
            line = Gtk.Box(spacing=12)
            position = _label(str(index), css_classes=("sd-t2",))
            position.set_width_chars(2)
            line.append(position)

            name_button = Gtk.Button(label=artist, tooltip_text=_("Search their folders for this artist"))
            add_css_class(name_button, "flat")
            add_css_class(name_button, "sd-profile-name-button")
            name_button.connect("clicked", self.on_artist_clicked, artist)
            name_button.set_size_request(160, -1)
            name_button.get_child().set_xalign(0)
            name_button.get_child().set_ellipsize(Pango.EllipsizeMode.END)
            line.append(name_button)
            line.append(_bar(count / maximum))
            value = _label(humanize(count), xalign=1, css_classes=("sd-t2",))
            value.set_width_chars(6)
            line.append(value)
            card.append(line)

        # «You have 23 artists in common: Stereolab, Broadcast…» (from your own shares)
        own_artists = {artist.lower() for artist, _count in get_own_top_artists(100000)}
        common = [artist for artist, _count in counts.most_common() if artist.lower() in own_artists]

        if common:
            card.append(Gtk.Separator())
            names = ", ".join(common[:4]) + ("…" if len(common) > 4 else "")
            card.append(_label(ngettext("You have %(num)s artist in common: %(names)s",
                                        "You have %(num)s artists in common: %(names)s",
                                        len(common)) % {"num": humanize(len(common)), "names": names},
                               css_classes=("sd-t2",), wrap=True))

        return card

    # Events #

    def _server_numbers_known(self, username):
        """The server has sent their files and speed (when you watch them, or from a room you're both in)."""

        if username in getattr(self.users_view, "stats_received", ()):
            return True

        return any(username in room.users for room in core.chatrooms.joined_rooms.values()) \
            if core.chatrooms is not None else False

    def _is_waiting(self, username):
        """Their profile was asked for and hasn't come yet, and it isn't late (D-423)."""

        if username in self.users_view.descriptions or core.users.login_status == UserStatus.OFFLINE:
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
        """D-530: the card beside a private chat this view is shown in, if it is."""

        pane = getattr(self, "sd_borrowed_by", None)
        return pane if pane is not None and self.widget.is_ancestor(pane.widget) else None

    def on_browse(self, button, username):

        pane = self.get_chat_pane()

        if pane is not None:
            # Beside the chat, their folders open in the same card
            pane.show_mode("folders")
            return

        self.users_view.on_browse(button, username)

    def on_folder_clicked(self, _button, folder_path):

        # The path ends with «\\»: Folders opens that folder with no file chosen
        path = (folder_path + "\\") if folder_path else None
        pane = self.get_chat_pane()

        if pane is not None:
            pane.show_mode("folders", path=path)
            return

        core.userbrowse.browse_user(self.username, path=path)

    def on_artist_clicked(self, _button, artist):

        core.search.do_search(artist, SearchMode.USER, users=[self.username])
