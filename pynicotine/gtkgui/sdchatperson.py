# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-397: in a private chat, the person's card on the right (who they are, what they share, what you have
downloaded from each other, Profile and Browse), and the conversation no wider than READING_WIDTH when
the card is hidden. Like the details pane next to a chat in Teams."""

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdprofile import _card
from pynicotine.gtkgui.sdprofile import _clear
from pynicotine.gtkgui.sdprofile import _get_database
from pynicotine.gtkgui.sdprofile import _label
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize

PANE_WIDTH = 280
READING_WIDTH = 800


class ChatPersonPane:

    def __init__(self, window, username):

        self.window = window
        self.username = username
        self.widget = _card(spacing=12)
        self.widget.set_size_request(PANE_WIDTH, -1)
        self.widget.set_hexpand(False)
        # The conversation's card already leaves GAP on its right; the same margins as that card below and at
        # the end, so both end on the lines of the section
        self.widget.set_margin_end(GAP)
        self.widget.set_margin_bottom(GAP)
        add_css_class(self.widget, "sd-chat-person")

    def refresh(self):

        username = self.username
        users_view = getattr(self.window, "sd_users", None)
        _clear(self.widget)

        status = core.users.statuses.get(username, UserStatus.OFFLINE)
        name_row = Gtk.Box(spacing=8)
        name_row.append(_label(username, css_classes=("sd-user-card-name",)))
        dot = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(dot, "sd-status-dot")
        add_css_class(dot, {UserStatus.ONLINE: "sd-status-online", UserStatus.AWAY: "sd-status-away"}.get(
            status, "sd-status-offline"))
        name_row.append(dot)
        self.widget.append(name_row)
        self.widget.append(_label({UserStatus.ONLINE: _("Online now"), UserStatus.AWAY: _("Away")}.get(
            status, _("Offline")), css_classes=("sd-t2",)))
        self.widget.append(Gtk.Separator())

        # pylint: disable-next=protected-access
        num_files = users_view._get_num_files(username) if users_view is not None else 0
        rows = [(_("They share"), humanize(num_files) if num_files else "—")]
        database = _get_database()

        if database is not None:
            num_up = database.count_finished_transfers(username, "up")
            num_albums = len({
                row["virtual_path"].rpartition("\\")[0]
                for row in database.get_transfers(direction="down", username=username, limit=5000)
                if row["result"] == "done" and row["virtual_path"]})
            rows.append((_("They downloaded"),
                         ngettext("%(num)s file", "%(num)s files", num_up) % {"num": humanize(num_up)}))
            rows.append((_("You downloaded"),
                         ngettext("%(num)s album", "%(num)s albums", num_albums) % {"num": humanize(num_albums)}))

        for title, value in rows:
            row = Gtk.Box(spacing=8)
            row.append(_label(title, css_classes=("sd-t2",), hexpand=True))
            row.append(_label(value, css_classes=("sd-profile-value",), ellipsize=False))
            self.widget.append(row)

        buttons = Gtk.Box(spacing=8, homogeneous=True)

        for label, callback in (
            (_("Profile"), lambda *_args: core.userinfo.show_user(username)),
            (_("Browse"), lambda *_args: core.userbrowse.browse_user(username))
        ):
            button = Gtk.Button(label=label)
            button.connect("clicked", callback)
            buttons.append(button)

        self.widget.append(buttons)


class ReadingWidth:
    """Keeps a text view and the row under it at most READING_WIDTH px wide, centred, while active."""

    def __init__(self, text_view, entry_row):

        self.text_view = text_view
        self.entry_row = entry_row
        self.active = False
        self._last_width = None
        self._base_margin = text_view.get_left_margin()
        self._row_margins = (entry_row.get_margin_start(), entry_row.get_margin_end())  # on screen
        text_view.add_tick_callback(self._on_tick)

    def set_active(self, active):

        self.active = active
        self._last_width = None

    def _on_tick(self, *_args):

        width = self.text_view.get_width()

        if width == self._last_width:
            return True

        self._last_width = width
        extra = max(0, (width - round(READING_WIDTH * get_ui_scale())) // 2) if self.active else 0
        self.text_view.set_left_margin(self._base_margin + extra)
        self.text_view.set_right_margin(self._base_margin + extra)

        # The text view's margins are on screen; the row's go through the px scaling, so undo it
        scale = get_ui_scale()
        self.entry_row.set_margin_start(round((self._row_margins[0] + extra) / scale))
        self.entry_row.set_margin_end(round((self._row_margins[1] + extra) / scale))
        return True


def is_pane_visible():
    return config.sections["ui"].get("sd_chat_details", True)
