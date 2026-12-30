# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Settings, inside the main window.

Each section shows the basic options first and, at the bottom, a block of Advanced Options that doesn't fold away.
Every change applies at once, as in Windows 11: there's no Apply button."""

import os

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gtk

import pynicotine

from pynicotine import sdembed
from pynicotine import sdport
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdcolordialog import ColorDialog
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import is_collection_shown
from pynicotine.gtkgui.sdimportdialog import last_import_text
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdreorder import RowReorder
from pynicotine.gtkgui.widgets.sdslide import SlidingLine
from pynicotine.gtkgui.widgets.sdslide import widget_rect
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.dialogs import EntryDialog
from pynicotine.gtkgui.widgets.filechooser import FolderChooser
from pynicotine.gtkgui.widgets.columnview import reset_all_column_widths
from pynicotine.gtkgui.widgets import sdtheme
from pynicotine.gtkgui.widgets import sdkeyboard
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdlayout import EDGE
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.sdsettingskeywords import get_option_keywords
from pynicotine.gtkgui.widgets.sdclamp import PageColumn
from pynicotine.gtkgui.widgets.sdclamp import card_text
from pynicotine.gtkgui.widgets.sdclamp import card_width
from pynicotine.gtkgui.widgets.sdboard import ignore_wheel
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdfindpage import FindEntry
from pynicotine.gtkgui.widgets.sdfindpage import FindPage
from pynicotine.gtkgui.widgets.sdfindpage import connect_field
from pynicotine.gtkgui.widgets.sdfindpage import show_found
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdpagestack import PageStack
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.sdterritorypicker import TerritoryPicker
from pynicotine.gtkgui.widgets.sdterritorypicker import get_artist_regions
from pynicotine.gtkgui.widgets.sdtimepicker import TimePicker
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import as_number_field
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.i18n import get_system_language
from pynicotine.i18n import match_offered_language
from pynicotine.slskmessages import UserStatus
from pynicotine.sddates import as_line_start
from pynicotine.sddates import format_when
from pynicotine.utils import humanize
from pynicotine.utils import open_folder_path
from pynicotine import sdaudio
from pynicotine import sdautostart
from pynicotine import sdsounds
from pynicotine import sdwaveform
from pynicotine.sdlegal import get_copyright_lines
from pynicotine.sdlegal import get_source_url
from pynicotine.sdprivacy import DONATION_URL
from pynicotine.sdterritories import get_chosen
from pynicotine.utils import human_size_limit
from pynicotine.utils import human_speed_limit
from pynicotine.utils import open_uri

SOURCE_URL = "https://github.com/digsikah/digsikah"
NICOTINE_URL = "https://github.com/nicotine-plus/nicotine-plus"


def accent_labels():

    return {
        "windows": _("Same as Windows"),
        "turquesa": _("Turquoise"),
        "taronja_vinil": _("Vinyl orange"),
        "terracota": _("Terracotta"),
        "mostassa": _("Mustard"),
        "sorra": _("Sand"),
        "oliva": _("Olive"),
        "salvia": _("Sage"),
        "blau_acer": _("Steel blue"),
        "lavanda": _("Lavender"),
        "malva": _("Mauve"),
        "cirera": _("Cherry"),
        "pissarra": _("Slate")
    }


def ask_to_restart(application):
    """An option that only works after restarting asks for it, as Windows 11 does."""

    from pynicotine.gtkgui.widgets.dialogs import OptionDialog  # pylint: disable=import-outside-toplevel

    def on_response(_dialog, response_id, _data):

        if response_id == "restart":
            from pynicotine import sdrestart  # pylint: disable=import-outside-toplevel
            sdrestart.request()
            core.quit()

    OptionDialog(
        application=application,
        title=_("Restart Digsikah?"),
        message=_("Digsikah needs to restart to use the new language. Your downloads and uploads will continue "
                  "where they left off."),
        buttons=[("cancel", _("_Later")), ("restart", _("_Restart now"))],
        callback=on_response
    ).present()


# Windows 11 Settings, PowerToys and WinUI Gallery put a Fluent icon on every card (HeaderIcon); options that live
# inside another card don't have one. Every option has its own icon, and none repeats another option's or a sidebar
# section's (sd-fl-*: Fluent UI System Icons, MIT). test_settings_icons checks it
OPTION_ICONS = {
    'Start with Windows': "sd-windows-symbolic",
    'Start screen': "sd-panel-left-symbolic",
    'When you close the window, stay in the tray': "sd-caption-minimize-symbolic",
    'Open hidden in the tray': "sd-eye-off-symbolic",
    'Language': "sd-fl-local-language-symbolic",
    'Small player': "sd-fl-panel-bottom-symbolic",
    'Open songs with': "sd-fl-play-circle-symbolic",
    'Continue with the next song': "sd-fl-next-symbolic",
    'Between songs': "sd-fl-merge-symbolic",
    'Continue with similar music': "sd-fl-play-multiple-symbolic",
    'Waveform of the song': "sd-waveform-symbolic",
    'Remember what you listen to': "sd-fl-notepad-symbolic",
    "Clear what you've listened to": "sd-fl-document-dismiss-symbolic",
    'Check for new versions': "sd-retry-symbolic",
    "Show what's new after an update": "sd-fl-news-symbolic",
    "What's new": "sd-sparkle-symbolic",
    'Ask before quitting if someone is downloading from you': "sd-fl-door-arrow-right-symbolic",
    'Tell me about beta versions too': "sd-fl-beaker-symbolic",
    'Theme': "sd-theme-dark-symbolic",
    'Accent color': "sd-color-symbolic",
    'Font size': "sd-text-size-symbolic",
    'Mica background': "sd-fl-transparency-square-symbolic",
    'Animations': "sd-fl-slide-transition-symbolic",
    'Bounce at the end': "sd-fl-arrow-bounce-symbolic",
    'Tab order': "sd-drag-handle-symbolic",
    'Your collection tab': "sd-fl-music-note-2-symbolic",
    'Where artists are from': "sd-fl-location-symbolic",
    'Shared folders': "sd-fl-folder-multiple-symbolic",
    'Share documents too': "sd-fl-document-person-symbolic",
    'Minimum shared files to download': "sd-fl-document-multiple-symbolic",
    'Grace period to get started': "sd-fl-hourglass-half-symbolic",
    'Automatically accept people in your groups': "sd-fl-people-checkmark-symbolic",
    'Accept users who already downloaded a file from you': "sd-folder-arrow-up-symbolic",
    'Ignore repeated requests from the same user for 24 h': "sd-fl-gavel-symbolic",
    'Rescan shares every day': "sd-fl-folder-sync-symbolic",
    'Remember how I leave the folder tree': "sd-fl-text-bullet-list-tree-symbolic",
    'Slow down anyone who downloads a lot without sharing anything': "sd-fl-animal-turtle-symbolic",
    'How many files they can download first': "sd-fl-number-symbol-symbolic",
    'What happens then': "sd-fl-branch-symbolic",
    "Message for users below the minimum": "sd-fl-chat-warning-symbolic",
    'Message when someone tries to download a locked file': "sd-lock-symbolic",
    'Message when you give access': "sd-lock-open-symbolic",
    'Download folder': "sd-folder-symbolic",
    'Also share what you download': "sd-fl-share-symbolic",
    'Where single songs go': "sd-fl-document-arrow-right-symbolic",
    'Search field in the list': "sd-fl-search-square-symbolic",
    'One row for single songs': "sd-fl-group-list-symbolic",
    'Number on the Transfers tab': "sd-fl-badge-symbolic",
    'Folder for files being downloaded': "sd-fl-folder-arrow-right-symbolic",
    "Folder for files you're sent": "sd-fl-mail-inbox-arrow-down-symbolic",
    'People in your groups can send you folders': "sd-fl-person-arrow-left-symbolic",
    'Download limit': "sd-fl-top-speed-symbolic",
    'Ask before downloading a big folder': "sd-fl-resize-large-symbolic",
    'Tell me if a download waits too long in a queue': "sd-fl-timer-symbolic",
    'Skip junk files when you download a folder': "sd-fl-filter-dismiss-symbolic",
    'Clear finished ones automatically': "sd-fl-broom-symbolic",
    'Check the files when they finish': "sd-fl-document-checkmark-symbolic",
    'Clean the tags of what you download': "sd-fl-tag-symbolic",
    'Clean up the names of what you download': "sd-fl-rename-symbolic",
    'Name of the folder': "sd-fl-folder-list-symbolic",
    'Name of the file': "sd-fl-document-text-symbolic",
    'If it has no tags, clean up the original name': "sd-fl-tag-off-symbolic",
    'Look for missing album covers': "sd-fl-image-symbolic",
    'Add pictures to the artists of your collection': "sd-fl-library-symbolic",
    'Embed the cover in the songs': "sd-fl-image-multiple-symbolic",
    'Upload limit': "sd-fl-gauge-symbolic",
    'Your groups go first in the queue': "sd-fl-arrow-sort-symbolic",
    'How the queue is shared out': "sd-fl-text-number-list-ltr-symbolic",
    'On a schedule': "sd-fl-calendar-clock-symbolic",
    'In full screen': "sd-full-screen-symbolic",
    'Hours': "sd-fl-clock-symbolic",
    'Limit during those hours': "sd-fl-arrow-trending-down-symbolic",
    'On battery': "sd-battery-symbolic",
    'Limit in full screen': "sd-fl-desktop-arrow-down-symbolic",
    'Limit on battery': "sd-fl-plug-disconnected-symbolic",
    'Upload slots per user': "sd-fl-grid-symbolic",
    'Maximum in queue per user': "sd-fl-people-queue-symbolic",
    'Small files skip the queue': "sd-fl-fast-forward-symbolic",
    'Your groups have no queue limit': "sd-fl-people-team-symbolic",
    'Save the search history': "sd-history-symbolic",
    'Clear the search history': "sd-fl-history-dismiss-symbolic",
    'Start with “Only music” on': "sd-fl-sound-wave-circle-symbolic",
    'Put the same album together': "sd-fl-stack-symbolic",
    'Show country flags': "sd-fl-flag-symbolic",
    'Mark what you already have': "sd-fl-checkmark-circle-symbolic",
    'Quick filters': "sd-filter-symbolic",
    'Maximum results you send per search': "sd-fl-list-symbolic",
    'Set me as away automatically': "sd-fl-person-clock-symbolic",
    "Automatic reply when you're away": "sd-arrow-reply-symbolic",
    'Archive unanswered automatic messages': "sd-fl-chat-dismiss-symbolic",
    'Watched words': "sd-fl-highlight-symbolic",
    'Separate messages from strangers': "sd-fl-person-question-mark-symbolic",
    'Show who joins and leaves rooms': "sd-fl-door-symbolic",
    'Hide messages with filtered words': "sd-fl-text-strikethrough-symbolic",
    'Filtered words': "sd-fl-text-quote-symbolic",
    'Hide junk in rooms': "sd-fl-shield-dismiss-symbolic",
    'Send pasted text line by line': "sd-fl-clipboard-paste-symbolic",
    'Accept invitations to private rooms': "sd-fl-chat-add-symbolic",
    'Soulseek is not encrypted': "sd-fl-shield-question-symbolic",
    'About me, my rules and who sees them': "sd-fl-contact-card-symbolic",
    'Show my picture': "sd-fl-image-circle-symbolic",
    'Tell people when I start following them': "sd-person-check-symbolic",
    'Someone starts following you': "sd-person-add-symbolic",
    'Say that I use Digsikah when my profile is empty': "sd-fl-person-tag-symbolic",
    'Do not disturb': "sd-alert-off-symbolic",
    'Sounds': "sd-speaker-symbolic",
    'Flash the icon on the taskbar': "sd-fl-flash-symbolic",
    'Access requests': "sd-fl-lock-shield-symbolic",
    'Mentions in rooms': "sd-fl-mention-symbolic",
    'Someone downloads from you': "sd-fl-person-arrow-right-symbolic",
    'Wishes found': "sd-fl-star-emphasis-symbolic",
    'Private messages': "sd-fl-mail-symbolic",
    'Check for new albums from people you follow': "sd-folder-add-symbolic",
    'New music by your artists': "sd-music-note-symbolic",
    'Finished downloads': "sd-fl-album-symbolic",
    'New versions': "sd-fl-arrow-circle-up-symbolic",
    'Blocked leechers': "sd-fl-person-prohibited-symbolic",
    'Username': "sd-person-symbolic",
    'Password': "sd-key-symbolic",
    'Session': "sd-fl-sign-out-symbolic",
    'Can others connect to you?': "sd-fl-plug-connected-symbolic",
    'Open the port automatically (UPnP)': "sd-fl-router-symbolic",
    'Connect only through': "sd-fl-arrow-routing-symbolic",
    'Port': "sd-fl-serial-port-symbolic",
    'Last backup': "sd-fl-archive-symbolic",
    'Make a backup every week': "sd-fl-calendar-repeat-symbolic",
    'Backup folder': "sd-fl-folder-zip-symbolic",
    'How many backups are kept': "sd-fl-document-copy-symbolic",
    'Restore a backup': "sd-fl-arrow-undo-symbolic",
    'Save private chats': "sd-fl-chat-history-symbolic",
    'Save chat rooms': "sd-fl-people-chat-symbolic",
    'Save a transfer log': "sd-fl-book-clock-symbolic",
    'Logs folder': "sd-folder-open-symbolic",
    'Save an error log': "sd-fl-document-error-symbolic",
    'Import data from another program': "sd-fl-arrow-import-symbolic",
    'Delete my data': "sd-fl-delete-symbolic",
    'FLAC Detective': "sd-fl-puzzle-piece-symbolic",
    'Reset window and column sizes': "sd-fl-arrow-reset-symbolic",
    'Install an add-on from a file': "sd-attach-symbolic",
    'Linux and Mac': "sd-fl-desktop-symbolic",
    'Free software · GPL 3.0 or later': "sd-fl-certificate-symbolic",
    'Third-party licenses': "sd-document-symbolic",
    'Tell others which program I use': "sd-fl-megaphone-symbolic",
    'Source code': "sd-fl-code-symbolic",
    'Original project: Nicotine+': "sd-heart-symbolic",
    'Privilege days you have left': "sd-fl-calendar-star-symbolic",
    'Become privileged': "sd-fl-premium-symbolic",
    'Make a donation': "sd-fl-gift-symbolic",
    'Help and keyboard shortcuts': "sd-fl-book-question-mark-symbolic",
    "Something doesn't work?": "sd-fl-bug-symbolic"
}
# The same title in two sections
SECTION_OPTION_ICONS = {("general", "Digsikah"): "sd-fl-arrow-sync-circle-symbolic",
                        ("about", "Digsikah"): "sd-logo-symbolic"}


TYPING_DELAY = 600
# What signs in to Soulseek again waits until you have finished with it: leaving the field, Enter or this long
RECONNECT_DELAY = 3000


class Row:
    """One option: a title, a line that explains it, and its control."""

    def __init__(self, kind, title, subtitle="", section=None,  # pylint: disable=too-many-positional-arguments
                 key=None, options=None, minimum=0, maximum=0,
                 unit="", get=None, set=None,  # pylint: disable=redefined-builtin
                 apply=None, button=None, callback=None, sensitive=None, link=None, placeholder=None,
                 place=None, warning=None, off_on=None, line_title="", default=None, delay=TYPING_DELAY,
                 is_window=False):

        self.kind = kind
        self.title = title
        self.subtitle = subtitle
        self.section = section
        self.key = key
        self.options = options or []
        self.minimum = minimum
        self.maximum = maximum
        self.unit = unit
        self.getter = get
        self.setter = set
        self.apply = apply
        self.button = button
        self.callback = callback
        self.sensitive = sensitive
        self.link = link  # "page": goes to another place in Digsikah (›); "web": opens the browser (↗)
        self.is_window = is_window  # its button only opens a window, and nothing changes until you do something there
        # Only inside a card's ˅. "line": the control right after its title; "beside" and "below": in the same block as
        # the option before, with no line between them
        self.place = place
        self.line_title = line_title  # of a card with more than one control (place="line", then "beside")
        self.off_on = off_on  # what a switch saves in the config when it isn't False and True
        self.warning = warning  # takes the place of the subtitle while the switch is on, if it has something to say
        self.default = default  # a function, for what isn't in the default values of the config as it's shown here
        self.delay = delay  # how long a field you type in waits after the last key before it's saved
        self.timer_id = None  # what you typed and isn't saved yet
        self.placeholder = placeholder  # the grey hint of a field is an example, or nothing
        self.widget = None
        self.found_widget = None  # what lights up when you come from the search
        self.revealer = None  # shows its card only while the option above needs it
        self.parent_card = None  # the card of that option

    changed_callback = None

    @property
    def opens_from_search(self):
        """A result that is a page or a window opens it. The others (a setting, something that is done at once, the
        browser) take you to their card."""
        return self.link == "page" or self.is_window

    def get_value(self):

        if self.getter is not None:
            return self.getter()

        value = config.sections[self.section][self.key]
        return value == self.off_on[1] if self.off_on else value

    def set_value(self, value, call_later=None):
        """call_later(function): when to apply it, if not now."""

        if self.setter is not None:
            self.setter(value)
        else:
            config.sections[self.section][self.key] = self.off_on[bool(value)] if self.off_on else value

        config.write_configuration()

        if self.apply is not None:
            if call_later is not None:
                call_later(self.apply)
            else:
                self.apply()

        if Row.changed_callback is not None:
            Row.changed_callback()

    def change_value(self, value, call_later=None):
        """From its control. A control also moves when it's only catching up with a value that changed elsewhere, and
        then there's nothing to save or to apply (some options sign in to Soulseek again)."""

        if value != self.get_value():
            self.set_value(value, call_later)

    def get_default(self):

        if self.default is not None:
            return self.default()

        if self.section is None or self.key is None:
            return None

        default = config.defaults[self.section][self.key]
        return default == self.off_on[1] if self.off_on else default


def _call_when_closed(function):
    """After the list of a drop-down is gone. Changing the theme or the size of the text draws the whole program again,
    and until then the list would stay open, as if the click had done nothing."""

    def call():
        function()
        return GLib.SOURCE_REMOVE

    idle_add(call)


def group(title, sensitive=None):
    """sensitive: the whole group, with its title, only shows while the option at the top of the page needs it."""

    return Row("group", title, sensitive=sensitive)


ADVANCED = Row("advanced", "")


# Values that are more than one key #

def _get_schedule_warning():

    options = config.sections["souldigger"]

    if options["slowdown_schedule_from"] == options["slowdown_schedule_to"]:
        return _("The schedule is empty: the start and end are the same")

    return ""


def _get_censored_words():
    return ", ".join(config.sections["words"]["censored"])


def _set_censored_words(value):
    config.sections["words"]["censored"] = [word.strip() for word in value.split(",") if word.strip()]


def _get_watched_words():
    return ", ".join(config.sections["words"]["keywords"]) if config.sections["words"]["watch_keywords"] else ""


def _set_watched_words(value):
    """A message with one of these words is marked and notifies you, as when someone mentions you."""

    words = [word.strip() for word in value.split(",") if word.strip()]
    config.sections["words"]["keywords"] = words
    config.sections["words"]["watch_keywords"] = bool(words)


def _get_logs_folder():
    return os.path.dirname(config.sections["logging"]["privatelogsdir"].replace(
        "${NICOTINE_DATA_HOME}", config.data_folder_path))


def _get_default_kind(kind):

    if kind in {"pm", "done"}:
        # Nicotine+'s own options, on from the start
        return True

    from pynicotine.sdactivity import KIND_DEFAULTS  # pylint: disable=import-outside-toplevel
    return KIND_DEFAULTS[kind]


def _get_default_language():
    """The one of the first time: the language of Windows if it's offered."""
    return match_offered_language(get_system_language())


def _get_limit(direction):

    section = config.sections["transfers"]

    if section[f"use_{direction}_speed_limit"] == "unlimited":
        return 0

    return section[f"{direction}limit"]


def _set_limit(direction, value):

    section = config.sections["transfers"]
    section[f"use_{direction}_speed_limit"] = "unlimited" if value <= 0 else "primary"

    if value > 0:
        section[f"{direction}limit"] = value


def _apply_limits():
    core.downloads.update_transfer_limits()
    core.uploads.update_transfer_limits()


def _get_theme():

    if config.sections["ui"]["dark_mode"]:
        return "dark"

    return config.sections["ui"].get("sd_theme") or "system"


def _set_theme(value):
    config.sections["ui"]["sd_theme"] = value
    config.sections["ui"]["dark_mode"] = (value == "dark")


def _apply_theme():

    from pynicotine.gtkgui.widgets.theme import set_dark_mode
    set_dark_mode(config.sections["ui"]["dark_mode"])


def _is_mica_supported():
    from pynicotine import sdexperimental  # pylint: disable=import-outside-toplevel
    return sdexperimental.is_mica_supported()


def _apply_mica():
    from pynicotine.gtkgui.widgets import sdmica  # pylint: disable=import-outside-toplevel
    sdmica.refresh()


def _apply_animations():
    from pynicotine.gtkgui.widgets import sdaccess  # pylint: disable=import-outside-toplevel
    sdaccess.refresh()


def _apply_css():

    from pynicotine.gtkgui.widgets.theme import update_souldigger_css
    update_souldigger_css()


def _get_version():

    # Only Digsikah's version; the Nicotine+ fork is mentioned in About
    return pynicotine.__version__


def _get_privilege_days():

    seconds = core.users.privileges_left

    if seconds is None:
        return _("We'll know when you connect")

    return humanize(seconds // 86400)


def _get_port():
    return config.sections["server"]["portrange"][0]


def _set_port(value):
    config.sections["server"]["portrange"] = (value, value)


def _reconnect():

    if core.users.login_status != UserStatus.OFFLINE:
        core.reconnect()


def _apply_upnp():

    if core.portmapper is None:
        return

    if config.sections["server"]["upnp"]:
        core.portmapper.add_port_mapping()
    else:
        core.portmapper.remove_port_mapping()


def _can_groups_send():

    section = config.sections["transfers"]

    # Only the people in your groups (2 and 3, Nicotine+'s buddies options, mean this too). Following someone doesn't
    # allow it, and "everyone" (1) is always refused, so they aren't offered
    return bool(section["remotedownloads"]) and section["uploadallowed"] in {2, 3}


def _set_groups_can_send(is_allowed):

    section = config.sections["transfers"]
    section["remotedownloads"] = is_allowed
    section["uploadallowed"] = 3


def _get_notification_kind(kind):

    if kind == "pm":
        return config.sections["notifications"]["notification_popup_private_message"]

    if kind == "done":
        return config.sections["notifications"]["notification_popup_folder"]

    from pynicotine.sdactivity import is_kind_enabled
    return is_kind_enabled(kind)


def _set_notification_kind(kind, value):

    notifications = config.sections["notifications"]

    # The pop-ups that Nicotine+ already did keep their own option
    if kind == "pm":
        notifications["notification_popup_private_message"] = value
        notifications["notification_popup_private_mention"] = value

    elif kind == "room" and value:
        # Nicotine+'s old option has to let it through too
        notifications["notification_popup_chatroom_mention"] = True

    elif kind == "upload" and value:
        # Nicotine+'s old option has to let it through too
        notifications["notification_popup_queued_upload"] = True

    elif kind == "done":
        # A song downloaded on its own too; otherwise it kept notifying with the switch off
        notifications["notification_popup_folder"] = value
        notifications["notification_popup_file"] = value

    kinds = dict(notifications.get("sd_kinds") or {})
    kinds[kind] = value
    notifications["sd_kinds"] = kinds


class OrderList(Gtk.ListBox):
    """The names of the tabs, that change places when you drag them."""

    __gtype_name__ = "DigsikahOrderList"

    def __init__(self, on_move):
        super().__init__(selection_mode=Gtk.SelectionMode.NONE, halign=Gtk.Align.START)
        self.reorder = RowReorder(self, on_move)

    def do_snapshot(self, snapshot):
        if not self.reorder.paint(snapshot):
            Gtk.ListBox.do_snapshot(self, snapshot)


class SouldiggerSettings:
    """Settings inside the main window, not a separate dialog."""

    LONG_TEXT_KEYS = {"leecher_message", "autoreply", "lock_message", "unlock_message"}
    RESTORABLE_TEXT_KEYS = {"leecher_message", "lock_message", "unlock_message"}

    CONTENT_WIDTH = 1000  # of the cards, as in Windows 11 Settings; centred

    def __init__(self, application):

        self.application = application
        self._option_icons = None
        self._section_icons = None
        self.sections = self._get_sections()
        self.sd_wrap_rows = []
        self.section_boxes = {}
        self.sidebar_rows = {}
        self.all_rows = []
        Row.changed_callback = self.update_sensitivity
        self.advanced_link_updaters = []

        from pynicotine.events import events
        events.connect("souldigger-addon-changed", self.update_addons)
        events.connect("check-port-status", self.on_check_port_status)
        events.connect("souldigger-new-version", self.on_updates_checked)
        events.connect("quit", self._save_typed_before_quit)
        self.is_checking_updates = False

        container = Gtk.Box()
        add_css_class(container, "sd-settings")
        container.connect("unmap", lambda *_args: self._save_typed())

        # Sidebar: search field and the sections, 20 px from the window edge as the cards of every section. No
        # divider: the menu and the page are kept apart by space, as in Windows 11 Settings and PowerToys
        sidebar = Gtk.Box(css_classes=["sd-settings-nav"], orientation=Gtk.Orientation.VERTICAL, spacing=8,
                          width_request=240, margin_start=EDGE, margin_end=EDGE, margin_top=GAP, margin_bottom=GAP)
        self.search_entry = Gtk.SearchEntry(placeholder_text=_("Search settings"))

        # The text of the field starts where the names of the sections do (the CSS margin of the magnifier isn't applied
        # to a search entry, so it's done here)
        magnifier = self.search_entry.get_first_child()

        if magnifier is not None:
            magnifier.set_margin_end(10)

        self.search_entry.connect("search-changed", self.on_search_changed)
        sidebar.append(self.search_entry)

        self.sidebar = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        add_css_class(self.sidebar, "sd-settings-sidebar")
        self.sidebar.connect("row-selected", self.on_section_selected)
        self.sidebar.connect("row-activated", lambda _list_box, list_row: self.sidebar_line.knock(list_row))

        # Small screens (1280×720, or 1366×768 at 125 %): the sections scroll instead of making the window taller
        # than the screen; with room, the list is as tall as it needs, also in the narrow-window flyout. The pill of the
        # chosen section slides to the new one, as in WinUI's NavigationView
        self.sidebar_line = SlidingLine(self.sidebar, self._get_sidebar_pill_rect, vertical=True)
        self.pill_row = None
        sidebar.append(Gtk.ScrolledWindow(child=self.sidebar_line.widget, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          vexpand=True, propagate_natural_height=True))
        container.append(sidebar)

        # Only the section on screen sets how narrow the window can be, not the widest of all
        self.stack = PageStack(hexpand=True, vexpand=True, hhomogeneous=False)
        container.append(self.stack)

        for section_id, title, icon_name, rows in self.sections:
            label_box = Gtk.Box(spacing=12, margin_start=12)  # the row is 36 px (CSS)
            label_box.append(Gtk.Image(icon_name=icon_name))
            label_box.append(Gtk.Label(label=title, xalign=0))

            # The chosen row is marked with a rounded 3×16 px pill, as in WinUI's NavigationView
            row_overlay = Gtk.Overlay(child=label_box)
            pill = Gtk.Box(css_classes=["sd-pill"], halign=Gtk.Align.START, valign=Gtk.Align.CENTER, can_target=False)
            row_overlay.add_overlay(pill)
            list_row = Gtk.ListBoxRow(child=row_overlay)
            list_row.sd_pill = pill
            list_row.section_id = section_id
            self.sidebar.append(list_row)
            self.sidebar_rows[section_id] = list_row

            page = self._create_page(section_id, title, rows)
            self.stack.add_named(page, section_id)

        # Results of the search: every option that matches, from all sections
        self.find_page = FindPage(
            self.CONTENT_WIDTH, lambda query: _("Results for “%s”") % query,
            lambda count: ngettext("%s setting", "%s settings", count) % humanize(count),
            lambda query: (_("No option matches “%s”") % query, _("Try another word or a shorter one.")))
        self.found_query = None  # What you had typed when you opened a result: back returns to the results
        self.found_section_id = None  # its page doesn't go to the top: show_found() takes it to the option
        self.stack.add_named(self.find_page.widget, "search-results")
        connect_field(self.search_entry, self.find_page)

        # Esc goes back to where you were, as the back button in the title bar. In a narrow window the sections go
        # behind a menu button over the page
        from pynicotine.gtkgui.sdnavmenu import NavMenu  # pylint: disable=import-outside-toplevel
        self.nav_menu = NavMenu(container, sidebar, self.sidebar)
        self.widget = self.nav_menu.widget
        Accelerator("Escape", container, self.on_escape)

        self.sidebar.select_row(self.sidebar_rows["general"])

        sdlayout.wrap_when_squeezed(self.stack, self._on_squeezed)

    WRAP_CONTROL_WIDTH = 160

    def _on_squeezed(self, is_compact):
        """When the window is made as narrow as Settings allows, a row whose control is wide (a choice, a field)
        puts it under its title and description, as a Windows 11 SettingsCard does in a narrow window, so
        Settings fits in half a screen. Switches stay on the right."""

        for box, control in self.sd_wrap_rows:
            is_wide = control.measure(Gtk.Orientation.HORIZONTAL, -1)[0] > self.WRAP_CONTROL_WIDTH * get_ui_scale()
            wrap = is_compact and is_wide
            box.set_orientation(Gtk.Orientation.VERTICAL if wrap else Gtk.Orientation.HORIZONTAL)
            box.set_spacing(8 if wrap else 24)
            control.set_halign(Gtk.Align.START if wrap else Gtk.Align.FILL)

    # Sections #

    def _get_sections(self):  # pylint: disable=too-many-locals

        from pynicotine.i18n import OFFERED_LANGUAGES

        # Only complete languages: with just one, the section isn't shown
        languages = list(OFFERED_LANGUAGES)
        accents = accent_labels()
        accent_options = [(accent_id, accents.get(accent_id, accent_id))
                          for accent_id in (sdtheme.WINDOWS_ACCENT, *sdtheme.ACCENTS)]
        speeds = [(0, _("No limit"))] + [
            (value, human_speed_limit(value)) for value in (50, 100, 250, 500, 1000, 2000, 5000)]
        slow_speeds = [(value, human_speed_limit(value)) for value in (10, 20, 50, 100, 250, 500)]

        start_pages = [("last", _("The one I left open"))] + [
            group_data[:2] for group_data in self.application.window.sd_chrome.get_ordered_groups(with_hidden=True)]

        self.clear_plays_row = Row(
            "button", _("Clear what you've listened to"),
            _("“Listened to”, in “Your collection”, starts again from zero"), button=_("Delete"),
            callback=self.on_clear_plays)

        general = [
            group(_("Start and window")),
            *([Row("switch", _("Start with Windows"),
                   _("When you turn on the computer, it opens on its own and starts sharing"),
                   get=sdautostart.is_enabled, set=self._set_autostart)] if sdautostart.is_available() else []),
            Row("choice", _("Start screen"), _("What you see when you open Digsikah"), "souldigger",
                "start_page", options=start_pages),
            Row("switch", _("When you close the window, stay in the tray"),
                _("Keeps sharing and downloading with the window closed"), "ui", "trayicon",
                apply=self._apply_tray),
            Row("switch", _("Ask before quitting if someone is downloading from you"),
                _("When you quit from the tray or, if it doesn't stay there, when you close the window"), "ui",
                "exitdialog"),
            Row("switch", _("Open hidden in the tray"),
                _("Connects and shares without opening the window. If you open it yourself, it shows as usual"),
                "ui", "startup_hidden"),
            *([group(_("Language")),
               Row("choice", _("Language"), _("Digsikah restarts to apply it"), "ui", "language",
                   options=languages, apply=lambda: ask_to_restart(self.application),
                   default=_get_default_language)] if len(languages) > 1 else []),
            # Everything about updates in one place, as PowerToys › General
            group(_("Updates")),
            Row("button", _("Digsikah"), _get_version(), button=_("Check now"), callback=self.on_check_updates),
            Row("switch", _("Check for new versions"),
                _("Once a day, on GitHub. It only lets you know: nothing is installed unless you say "
                  "so"), "souldigger", "check_updates"),
            Row("switch", _("Show what's new after an update"),
                _("Once, the first time Digsikah opens after an update"), "souldigger", "whats_new_enabled"),
            Row("button", _("What's new"), _("What changed in the latest versions"), button=_("Show"),
                callback=self.on_whats_new, is_window=True),
            # New features to try, turned off, before they're part of Digsikah (in General, as in PowerToys)
            *self._get_experimental_rows(),
            ADVANCED,
            Row("switch", _("Tell me about beta versions too"),
                _("Test versions, before anyone else. They may have bugs. They're never installed on their "
                  "own"), "souldigger", "beta_updates")
        ]

        def _player_on():
            return config.sections["souldigger"]["player_enabled"]

        # What is chosen while a song plays (volume, shuffle, equalizer, sleep timer) stays in the player
        player = [
            group(_("Open and listen")),
            Row("switch", _("Small player"),
                _("A bar at the bottom to listen to what you already have. Its cover opens it in a window"),
                "souldigger", "player_enabled", apply=self._apply_player),
            # What "Open file" does with a song in Downloads, Uploads and Shared folders
            Row("choice", _("Open songs with"),
                _("When you open one of your songs. The first time, we ask you"), "souldigger", "player_open",
                options=[("ask", _("Ask me")), ("player", _("Small player")), ("system", _("Windows program"))],
                sensitive=_player_on),
            group(_("From one song to the next"), sensitive=_player_on),
            Row("switch", _("Continue with the next song"),
                _("When one ends, the small player goes on with the folder"),
                "souldigger", "player_end", off_on=("stop", "next"), sensitive=_player_on),
            *([Row("choice", _("Between songs"),
                   _("In an album, a list or a folder, when it goes on to the next one by itself"),
                   "souldigger", "player_transition",
                   options=[("pause", _("A short pause")), ("seamless", _("No gaps")), ("fade", _("Crossfade"))],
                   apply=self._apply_transition, sensitive=_player_on)] if sdaudio.has_equalizer() else []),
            Row("switch", _("Continue with similar music"),
                _("When an album or a list ends, songs of yours of the same genre follow"),
                "souldigger", "player_similar", apply=self._apply_similar, sensitive=_player_on),
            *([group(_("Player window"), sensitive=_player_on),
               Row("switch", _("Waveform of the song"),
                   _("The bar in the player's window shows how loud each part of the song is"),
                   "souldigger", "player_waveform", apply=self._apply_waveform, sensitive=_player_on)]
              if sdwaveform.is_available() else []),
            # With the player off, what it wrote down can still be deleted
            group(_("What you listen to")),
            Row("switch", _("Remember what you listen to"), _("Only on this computer: nobody else sees it"),
                "souldigger", "save_plays", sensitive=_player_on),
            self.clear_plays_row
        ]

        self.order_row = order_row = Row("order", _("Tab order"), "", "souldigger", "tab_order")

        appearance = [
            Row("choice", _("Theme"), _("Light, dark or the same as Windows"), get=_get_theme, set=_set_theme,
                apply=self._apply_theme_and_button, default=lambda: config.defaults["ui"]["sd_theme"],
                options=[("light", _("Light")), ("dark", _("Dark")), ("system", _("System"))]),
            Row("choice", _("Accent color"),
                _("We make it lighter or darker so text is always readable"), "ui", "sd_accent", options=accent_options,
                apply=_apply_css),
            Row("choice", _("Font size"), _("Makes all the text in the program bigger or smaller"), "ui",
                "sd_font_size", options=[("petita", _("Small")), ("normal", _("Normal")), ("gran", _("Large"))],
                apply=_apply_css),
            # Only where Windows can paint it (Windows 11 22H2 or later)
            *([Row("switch", _("Mica background"),
                   _("The window takes a faint tint from your desktop wallpaper"),
                   "ui", "sd_mica", apply=_apply_mica)]
              if _is_mica_supported() else []),
            Row("switch", _("Animations"),
                _("Turn them off if your computer is slow. If they're off in Windows, they stay off"),
                "ui", "sd_animations", apply=_apply_animations),
            Row("switch", _("Bounce at the end"),
                _("Pages and lists give way a little when you keep scrolling and there's nothing more"),
                "ui", "sd_overscroll", sensitive=lambda: config.sections["ui"]["sd_animations"]),
            # Its line says the order there is now; the list to change it is under the ˅
            order_row,
            Row("switch", _("Your collection tab"),
                _("If you hide it, you can still open it from your profile"), "souldigger", "collection_tab",
                apply=self._update_collection_tab),
            Row("territories", _("Where artists are from"),
                _("The regions you choose are shown instead of the state. Without any, it's the state"),
                "souldigger", "artist_territories"),
            # It's about how the tabs look, not about downloads
            Row("switch", _("Number on the Transfers tab"),
                _("How many files are downloading right now"), "souldigger", "transfers_tab_count",
                apply=self._update_counts),
        ]

        shares = [
            group(_("What you share")),
            Row("button", _("Shared folders"),
                _("Choose which folders you share and put locks on them"), button=_("Go there"),
                callback=self.on_show_my_shares, link="page"),
            # Some users browse everyone's shares looking for personal documents
            Row("switch", _("Share documents too"),
                _("PDF, Word, Excel… like album booklets. Make sure none of them are personal"),
                "souldigger", "share_documents", apply=lambda *_args: core.shares.rescan_shares()),
            group(_("Rules")),
            Row("choice", _("Minimum shared files to download"),
                _("Those who share fewer can't download from you. Same for you after the grace period. 0: none"),
                "souldigger", "min_shared_files", options=[(value, str(value)) for value in (0, 5, 10, 20, 50, 100)]),
            Row("choice", _("Grace period to get started"),
                _("The first few days, you can download even if you share less. It only affects "
                  "you"), "souldigger", "own_minimum_grace_days",
                options=[(0, _("None"))] + [(value, _("%s days") % value) for value in (7, 14, 30, 60)]),
            group(_("Access requests")),
            # The rules are settings, so they live here; Shared folders › Requests links here
            Row("switch", _("Automatically accept people in your groups"),
                _("They can download what's open to their group. Following someone doesn't give them "
                  "access"), "souldigger", "requests_accept_groups"),
            Row("switch", _("Accept users who already downloaded a file from you"),
                _("Useful for trusted users who aren't in any group yet"), "souldigger",
                "requests_accept_downloaded"),
            Row("switch", _("Ignore repeated requests from the same user for 24 h"),
                _("If someone asks for the same thing more than once a day, you only see the first request"),
                "souldigger", "requests_ignore_repeats"),
            ADVANCED,
            Row("switch", _("Rescan shares every day"),
                _("It runs at midnight. While the program is open, changes already show up right "
                  "away"), "transfers", "rescan_shares_daily",
                apply=core.shares.start_rescan_daily_timer),
            Row("switch", _("Remember how I leave the folder tree"),
                _("In the Shared folders section. Otherwise, it always opens collapsed"),
                "souldigger", "myshares_tree", off_on=("folded", "remember")),
            group(_("People who don't share")),
            Row("switch", _("Slow down anyone who downloads a lot without sharing anything"),
                _("It only affects users who share no files. It's separate from the minimum"),
                "souldigger", "heavy_downloaders"),
            # One sentence per row, not split between the title and the line under it
            Row("choice", _("How many files they can download first"),
                _("What someone who shares nothing can download from you before the rule applies"),
                "souldigger", "heavy_downloaders_files",
                options=[(value, ngettext("%s file", "%s files", value) % humanize(value))
                         for value in (20, 50, 100, 200, 500)],
                sensitive=lambda: config.sections["souldigger"]["heavy_downloaders"]),
            Row("choice", _("What happens then"), "", "souldigger", "heavy_downloaders_action",
                options=[("slow", _("Slow them down")), ("deny", _("Don't let them download"))],
                sensitive=lambda: config.sections["souldigger"]["heavy_downloaders"]),
            Row("text", _("Message for users below the minimum"),
                # xgettext:no-python-format
                _("In English, so everyone can understand it. It's sent only once. %files% is the minimum"),
                "souldigger",
                "leecher_message"),
            group(_("Automatic lock messages")),
            Row("text", _("Message when someone tries to download a locked file"),
                _("In English, so everyone can understand it. Once a day per user at most"), "souldigger",
                "lock_message"),
            Row("text", _("Message when you give access"),
                # xgettext:no-python-format
                _("In English, so everyone can understand it. %item% is what you unlocked"), "souldigger",
                "unlock_message"),
        ]

        from pynicotine.gtkgui.widgets.sdtimeline import ScheduleTimeline  # pylint: disable=import-outside-toplevel
        self.schedule_timeline = ScheduleTimeline(
            lambda: (config.sections["souldigger"]["slowdown_schedule_from"],
                     config.sections["souldigger"]["slowdown_schedule_to"]))

        def _renaming():
            return config.sections["souldigger"]["rename_enabled"]

        downloads = [
            group(_("Where and how")),
            Row("folder", _("Download folder"), "", "transfers", "downloaddir", set=core.shares.set_download_folder,
                apply=core.shares.rescan_shares),
            # As in SoulseekQt, a song downloaded on its own goes in a folder named as the one it comes from
            Row("choice", _("Where single songs go"),
                _("The ones you download one by one. Whole folders are always saved with their own name"),
                "transfers", "sd_download_layout",
                options=[("origin", _("In their original folder")),
                         ("flat", _("In the download folder")),
                         ("user", _("In a folder per user"))]),
            Row("switch", _("Also share what you download"),
                _("Others can download it from you too. That way music spreads and the network works "
                  "better"), "transfers",
                "sd_share_downloads", set=core.shares.set_share_downloads, apply=core.shares.rescan_shares),
            # The "clear finished" everyone uses in SoulseekQt
            Row("switch", _("Clear finished ones automatically"),
                _("They disappear from the list when they finish. The files stay on your disk"), "transfers",
                "autoclear_downloads"),
            ADVANCED,
            # The search field of the list is off by default
            group(_("Download list")),
            Row("switch", _("Search field in the list"),
                _("To find a download quickly when you have a lot of them. Ctrl+F takes you to it"), "souldigger",
                "transfers_search_field", apply=self._update_transfers_search),
            # Off by default, as in Soulseek and Nicotine+
            Row("switch", _("One row for single songs"),
                _("If only one song of a folder is in the list, the folder isn't shown above it. Also in "
                  "Uploads"), "souldigger",
                "transfers_single_file_row", apply=self._update_transfers_single_row),
            group(_("Folders")),
            # Empty means ".incomplete" inside the download folder; the row shows the real folder
            Row("folder", _("Folder for files being downloaded"),
                _("When they finish, they're moved to the download folder automatically"), "transfers",
                "incompletedir", get=lambda: core.downloads.get_incomplete_download_folder()),
            Row("folder", _("Folder for files you're sent"),
                _("When someone sends you files or folders directly, they're saved here"), "transfers", "uploaddir"),
            group(_("While you download")),
            Row("choice", _("Download limit"),
                _("To keep part of your connection free. Without a limit, downloads go as fast as they can"),
                get=lambda: _get_limit("download"), set=lambda value: _set_limit("download", value),
                apply=_apply_limits, options=speeds, default=lambda: 0),
            Row("choice", _("Ask before downloading a big folder"),
                _("If it has more files than this, it asks you before starting and tells you its size"),
                "transfers", "sd_large_folder_files",
                options=[(0, _("Never"))] + [
                    (value, _("%s files") % humanize(value)) for value in (200, 500, 1000, 2000)]),
            Row("choice", _("Tell me if a download waits too long in a queue"),
                _("It offers to look for it from another user. It never changes it on its own"),
                "transfers", "sd_stuck_queue_hours",
                options=[(0, _("Never"))] + [(value, _("After %s h") % value) for value in (1, 3, 6, 12, 24)]),
            Row("switch", _("Skip junk files when you download a folder"),
                _("Hidden Windows or macOS files, not covers. Programs and shortcuts are always skipped"),
                "transfers", "enablefilters",
                apply=core.downloads.update_download_filters),
            group(_("When a download finishes")),
            Row("switch", _("Check the files when they finish"),
                # The FLAC part needs the add-on (Tools › Add-ons); cut files are checked without it
                _("Tells you if a file is cut short or can't be opened. It never deletes anything on its "
                  "own"), "transfers",
                "sd_check_files"),
            # Also gives the names cleaner tags to start from
            *((Row("switch", _("Clean the tags of what you download"),
                   _("Removes ads, web addresses and who encoded it. The sound doesn't change"),
                   "souldigger", "tags_clean"),) if sdembed.is_available() else ()),
            # Names from the tags. The text of each card is an example of its format
            Row("switch", _("Clean up the names of what you download"),
                _("Tidy names from the tags, without the junk others add. When it's off, the originals are "
                  "kept"), "souldigger", "rename_enabled"),
            Row("name_format", _("Name of the folder"), "", "souldigger", "rename_folder_pattern",
                sensitive=_renaming),
            Row("name_format", _("Name of the file"), "", "souldigger", "rename_file_pattern", sensitive=_renaming),
            Row("switch", _("If it has no tags, clean up the original name"),
                _("Removes [FLAC], [320], (www…), usernames, underscores and extra spaces"),
                "souldigger", "rename_clean_untagged", sensitive=_renaming),
            # Asks MusicBrainz, so it's off until you turn it on
            Row("switch", _("Look for missing album covers"),
                _("On MusicBrainz, by artist and album. Saved in the folder of the album"),
                "souldigger", "covers_enabled"),
            Row("switch", _("Add pictures to the artists of your collection"),
                _("And covers to the albums you don't have. Sends their name and a few titles to MusicBrainz"),
                "souldigger", "artist_pictures", apply=self._apply_artist_pictures)
        ]

        if sdembed.is_available():
            # Sends nothing, but changes your files
            downloads.append(
                Row("switch", _("Embed the cover in the songs"),
                    _("Phones and cars show it. Only in songs without one, and the sound doesn't change"),
                    "souldigger", "covers_embed"))

        uploads = [
            # A page whose later cards have a group title starts with one too
            group(_("Speed and order")),
            Row("choice", _("Upload limit"),
                _("The maximum for all uploads together. For certain times only, see “Throttle uploads” "
                  "below"), get=lambda: _get_limit("upload"),
                set=lambda value: _set_limit("upload", value), apply=_apply_limits, options=speeds,
                default=lambda: 0),
            Row("switch", _("Your groups go first in the queue"),
                _("Privileged users (those who donated to Soulseek) always go before everyone"),
                "souldigger", "queue_order", off_on=("privileged", "levels")),
            ADVANCED,
            Row("choice", _("How the queue is shared out"),
                _("Round robin: one file per user each time, so whoever asks for 300 doesn't make everyone "
                  "wait"), "transfers", "fifoqueue",
                options=[(False, _("Round robin")), (True, _("First come, first served"))]),
            group(_("Throttle Uploads")),
            Row("switch", _("On a schedule"),
                _("Every day, during these hours, uploads slow down to the limit you "
                  "choose"), "souldigger", "slowdown_schedule", warning=_get_schedule_warning),
            Row("time", _("From"), "", "souldigger", "slowdown_schedule_from", place="line", line_title=_("Hours"),
                sensitive=lambda: config.sections["souldigger"]["slowdown_schedule"]),
            Row("time", _("to"), "", "souldigger", "slowdown_schedule_to", place="beside",
                sensitive=lambda: config.sections["souldigger"]["slowdown_schedule"]),
            # The hours of the schedule on a bar of the whole day
            Row("custom", "", callback=lambda: self.schedule_timeline.widget, place="below",
                sensitive=lambda: config.sections["souldigger"]["slowdown_schedule"]),
            Row("choice", _("Limit during those hours"), "",
                "souldigger", "slowdown_schedule_speed",
                options=slow_speeds, sensitive=lambda: config.sections["souldigger"]["slowdown_schedule"]),
            Row("switch", _("In full screen"),
                _("While you play or watch a video in full screen. Afterwards, they go back to normal speed"),
                "souldigger", "slowdown_fullscreen"),
            Row("choice", _("Limit in full screen"), "",
                "souldigger", "slowdown_fullscreen_speed",
                options=slow_speeds, sensitive=lambda: config.sections["souldigger"]["slowdown_fullscreen"]),
            Row("switch", _("On battery"),
                _("While your laptop isn't plugged in. When you plug it in, they go back to normal speed"),
                "souldigger", "slowdown_battery"),
            Row("choice", _("Limit on battery"), "",
                "souldigger", "slowdown_battery_speed",
                options=slow_speeds, sensitive=lambda: config.sections["souldigger"]["slowdown_battery"]),
            group(_("Slots and queue")),
            Row("choice", _("Upload slots per user"), _("How many files the same person can download at once"),
                "souldigger", "upload_slots_per_user", options=[(value, str(value)) for value in (1, 2, 3, 4, 5)]),
            Row("choice", _("Maximum in queue per user"),
                _("How much space one user's waiting files can take up, all added together"), "transfers",
                "queuelimit", options=[
                    # The value you have, even if it isn't one of ours, with its unit
                    (value, human_size_limit(value))
                    for value in sorted({256, 512, 1024, 2048, 5120, config.sections["transfers"]["queuelimit"]})]),
            Row("switch", _("Small files skip the queue"),
                _("Those under 100 kB (covers, .cue, .log) don't queue"), "souldigger", "small_files_now"),
            Row("switch", _("Your groups have no queue limit"),
                _("People in your groups can queue as much as they want, without the maximum per user"),
                "souldigger", "groups_no_limits")
        ]

        self.clear_history_row = Row(
            "button", _("Clear the search history"), _("The searches that show up under the search field"),
            button=_("Delete"), callback=self.on_clear_history)
        self.quick_filters_row = Row(
            "button", _("Quick filters"),
            _("The ones you saved show up under the search bar. To remove one, right-click "
              "it"), button=_("Delete all"),
            callback=self.on_clear_quick_filters)

        search = [
            group(_("Search history")),
            Row("switch", _("Save the search history"),
                _("They show up under the search field when you click it, and while you type"),
                "searches", "enable_history",
                apply=self.on_populate_search_history),
            self.clear_history_row,
            group(_("Results")),
            # The results' chip starts as this says
            Row("switch", _("Start with “Only music” on"),
                _("Hides what isn't audio, like pictures and videos. A click on the chip shows it "
                  "again"), "searches", "sd_music_only"),
            Row("switch", _("Mark what you already have"),
                _("Puts “you have it” on what you have, and “better quality” if the other user's copy is "
                  "better"), "searches", "sd_mark_owned"),
            Row("switch", _("Put the same album together"),
                _("The same album from several users shows up in one row. It downloads the best "
                  "copy"), "searches", "sd_group_same_album",
                apply=self.on_regroup_searches),
            Row("switch", _("Show country flags"),
                _("Before each user's name. With a VPN, it may not be their real country"),
                "searches", "sd_show_flags",
                apply=self.on_show_search_flags),
            self.quick_filters_row,
            ADVANCED,
            Row("choice", _("Maximum results you send per search"),
                _("How many of your files someone can see, at most, when they search for something you have"),
                "searches", "maxresults",
                options=[(value, str(value)) for value in (100, 300, 500, 1000)])
        ]

        chat = [
            group(_("Away")),
            Row("choice", _("Set me as away automatically"),
                _("If you don't use the computer for this long, or as soon as you lock it"), "server", "autoaway",
                options=[(0, _("Never"))] + [(value, _("After %s min") % value) for value in (5, 10, 15, 30, 60)]),
            Row("text", _("Automatic reply when you're away"), _("Empty: no reply"), "server", "autoreply",
                placeholder=_("I'm not around right now, I'll answer you later")),
            group(_("Messages and rooms")),
            # Mentions with @ always; these words too
            Row("text", _("Watched words"),
                _("Separated by commas. Messages with one of them stand out and notify you, as with "
                  "@"), get=_get_watched_words, set=_set_watched_words,
                placeholder="Stereolab, Broadcast"),
            Row("choice", _("Archive unanswered automatic messages"),
                _("Conversations with only your automatic message. They come back if the person writes to "
                  "you"), "souldigger",
                "chat_auto_archive_days",
                options=[(0, _("Never"))] + [(value, _("After %s days") % value) for value in (7, 30, 90)]),
            Row("choice", _("Show who joins and leaves rooms"),
                _("The list on the right always says who's in the room"), "souldigger", "room_joins",
                options=[("followed", _("Only people I follow")), ("all", _("Everyone")), ("none", _("Nobody"))]),
            ADVANCED,
            Row("switch", _("Hide messages with filtered words"),
                _("They're only hidden on your screen; nobody else knows"), "words", "censorwords"),
            Row("text", _("Filtered words"), _("Separated by commas"), get=_get_censored_words,
                set=_set_censored_words, sensitive=lambda: config.sections["words"]["censorwords"]),
            # What Nicotine+'s Spamfilter and Multi Paste plugins did
            Row("switch", _("Hide junk in rooms"),
                _("ASCII art and endless walls of text. Only on your screen"), "souldigger",
                "room_spam_filter"),
            Row("switch", _("Send pasted text line by line"),
                _("A text with several lines goes out as separate messages: up to 4 in a room and 8 in "
                  "private"), "souldigger", "split_lines")
        ]

        privacy = [
            group(_("What Digsikah sends")),
            Row("button", _("Soulseek is not encrypted"),
                _("Others can see your IP address and what you share. We collect nothing about you"),
                button=_("Read it"), callback=self.on_privacy_help, link="page"),
            # Who can reach you and what others see, together, as in Windows › Privacy
            group(_("Who can contact you")),
            Row("switch", _("Separate messages from strangers"),
                _("From people you don't follow or have in a group: they wait in “Message requests”, "
                  "silently"), "souldigger", "separate_strangers"),
            group(_("What others see")),
            # What others read about you, and who sees your rules and sections, is edited there
            Row("button", _("About me, my rules and who sees them"),
                _("In your profile, where you also see your statistics"),
                callback=self.on_show_my_profile, link="page"),
            Row("switch", _("Show my picture"), _("Soulseek shows it to everyone, in any program"), "userinfo",
                "picture_visible"),
            Row("switch", _("Tell people when I start following them"),
                _("Only if they use Digsikah too. When you follow someone, you can choose that they don't know"),
                "souldigger", "follow_notices"),
            Row("switch", _("Say that I use Digsikah when my profile is empty"),
                _("Others read “I use Digsikah, a client for the Soulseek network.”"),
                "souldigger", "profile_default_line"),
            # Nicotine+ answers the CTCP "VERSION" question, with no way to turn it off
            Row("switch", _("Tell others which program I use"),
                _("When someone asks, they get “Digsikah” and its version"), "ctcp", "enable"),
            ADVANCED,
            Row("switch", _("People in your groups can send you folders"),
                _("Even if you didn't ask for them. Nobody else can, nor can people you've banned"),
                get=_can_groups_send, set=_set_groups_can_send),
            Row("switch", _("Accept invitations to private rooms"), "", "server", "private_chatrooms",
                apply=lambda: self.application.room_list.toggle_room_invitations(
                    config.sections["server"]["private_chatrooms"]))
        ]

        notifications = [
            group(_("In general")),
            Row("switch", _("Do not disturb"),
                _("Nothing pops up until you turn it off. Messages wait in Social, and the rest in the bell"),
                "notifications", "sd_dnd", apply=self._update_bell),
            # Windows' own sound, our retro ones, or none
            Row("choice", _("Sounds"), _("For notifications and messages"), get=sdsounds.get_pack,
                set=sdsounds.set_pack, apply=sdsounds.play_sample, default=lambda: sdsounds.DISCREET,
                options=[(sdsounds.DISCREET, _("Discreet (Windows 11)")), (sdsounds.RETRO, _("Retro (2000s)")),
                         (sdsounds.NONE, _("None"))]),
            Row("choice", _("Flash the icon on the taskbar"),
                _("“Everything” adds people you follow and watched words: in a busy room, it flashes very often"),
                "souldigger", "taskbar_flash",
                options=[("mentions", _("Private messages and mentions")),
                         ("private", _("Only private messages")), ("never", _("Never")),
                         ("all", _("Everything"))]),
            group(_("Tell me when…")),
            Row("note", _("Downloads, requests, wishes, new music, followers and errors also go to the bell, for "
                          "30 days. Downloads of locked files only show up there.")),
        ]

        for kind, title, subtitle, is_advanced in (
            ("request", _("Access requests"),
             # also when someone opens something you asked for
             _("When someone asks you for access to locked files, or unlocks something you asked for"), False),
            ("wish", _("Wishes found"), _("When something from your wishlist shows up"), False),
            ("music", _("New music by your artists"),
             _("From those whose bell you turned on, in “Your collection”"), False),
            ("pm", _("Private messages"), _("When someone writes to you"), False),
            ("follow", _("Someone starts following you"),
             _("Only if they use Digsikah and want you to know"), False),
            ("room", _("Mentions in rooms"),
             _("When someone writes your name in a room, also in a muted one"), False),
            ("upload", _("Someone downloads from you"),
             _("When someone starts downloading your files. You can always see it in Uploads"), False),
            ("done", _("Finished downloads"), _("When an album or the songs you picked have arrived"), True),
            ("version", _("New versions"),
             _("When there's a new version of Digsikah. It never installs on its own"), True),
            ("leech", _("Blocked leechers"),
             _("When Digsikah blocks someone who shares less than the minimum you chose"), True)
        ):
            if is_advanced and ADVANCED not in notifications:
                # What it finds shows up in Social, but the setting is about searching
                notifications.append(Row(
                    "switch", _("Check for new albums from people you follow"),
                    _("Once a day, we check the lists of those who are online. What's new is in Social › "
                      "Users"), "souldigger", "follow_news"))
                notifications.append(ADVANCED)

            notifications.append(Row(
                "switch", title, subtitle,
                get=lambda kind=kind: _get_notification_kind(kind),
                set=lambda value, kind=kind: _set_notification_kind(kind, value),
                default=lambda kind=kind: _get_default_kind(kind)))

        self.port_row = Row(
            "button", _("Can others connect to you?"), _("We check that your port is open"),
            button=_("Check the connection"), callback=self.on_check_port)

        self.username_row = Row(
            "label", _("Username"), _("Your name on Soulseek. It can't be changed"),
            get=lambda: "—" if config.need_config() else config.sections["server"]["login"])
        self.session_row = Row(
            "button", _("Session"), _("To leave this account or sign in with another one"),
            button=_("Sign in") if config.need_config() else _("Sign out"), callback=self.on_log_out)

        connection = [
            group(_("Your account")),
            self.username_row,
            Row("button", _("Password"), "", button=_("Change…"), callback=self.on_change_password),
            self.session_row,
            group(_("Network")),
            self.port_row,
            Row("switch", _("Open the port automatically (UPnP)"),
                _("Digsikah asks the router to open the port. It works in most homes"), "server", "upnp",
                apply=_apply_upnp),
            ADVANCED,
            Row("text", _("Connect only through"),
                _("A network or VPN, by name. If it goes down, Digsikah disconnects. Empty: "
                  "any"), "server", "interface", apply=_reconnect, delay=RECONNECT_DELAY),
            Row("number", _("Port"), _("Change it only if your router or your provider blocks it"),
                get=_get_port, set=_set_port, minimum=1024, maximum=65535, apply=_reconnect,
                default=lambda: config.defaults["server"]["portrange"][0], delay=RECONNECT_DELAY)
        ]

        # When the last one was made, as Windows Backup does
        self.backup_row = Row("button", _("Last backup"), self._get_last_backup_text(), button=_("Make a backup now"),
                              callback=self.on_backup_now)
        self.reset_sizes_row = Row(
            "button", _("Reset window and column sizes"),
            _("If a column is too narrow or the window doesn't fit, everything goes back to its first "
              "size"), button=_("Reset"), callback=self.on_reset_sizes)
        tools = [
            group(_("Backup")),
            Row("switch", _("Make a backup every week"),
                _("Groups, locks, wishes, history and settings. Neither your music nor your password"),
                "souldigger", "backup_weekly"),
            Row("folder", _("Backup folder"),
                _("Tip: if you choose your Google Drive, OneDrive or Dropbox folder, it goes to the cloud "
                  "too"), get=core.souldigger.get_backup_folder, section="souldigger",
                key="backup_folder"),
            Row("choice", _("How many backups are kept"), _("When there are more, the oldest one is deleted"),
                "souldigger", "backup_keep", options=[(value, str(value)) for value in (2, 4, 8, 12)]),
            self.backup_row,
            Row("button", _("Restore a backup"), _("On this computer or on a new one. Digsikah restarts with it"),
                button=_("Choose file…"), callback=self.on_restore_backup),
            group(_("Logs")),
            Row("switch", _("Save private chats"), _("So you can read them again"), "logging", "privatechat"),
            Row("switch", _("Save chat rooms"), "", "logging", "chatrooms"),
            Row("switch", _("Save a transfer log"), _("All downloads and uploads in text files, with date and user"),
                "logging", "transfers"),
            Row("button", _("Logs folder"), _get_logs_folder(), button=_("Open"), callback=self.on_open_logs,
                link="web"),
            Row("switch", _("Save an error log"),
                _("Only what the program does, never chats. It's kept 7 days, and only on this "
                  "computer"), "logging", "sd_error_log"),
            group(_("Your data")),
            Row("button", _("Import data from another program"),
                " · ".join(text for text in (
                    _("From Nicotine+ or SoulseekQt: users, bans, folders and wishes. Only what's missing is "
                      "added"), last_import_text()) if text),
                button=_("Import…"), callback=self.on_import, is_window=True),
            Row("button", _("Delete my data"),
                _("Settings, data, backups and logs on this computer. Your music is never touched"),
                button=_("Delete…"), callback=self.on_delete_data),
            # Only our own add-ons, checked and translated; none of Nicotine+'s plugins
            group(_("Add-ons")),
            Row("addon", "FLAC Detective", key="flac_detective", get=lambda: None),
            ADVANCED,
            # A rescue for a column made too narrow or a window lost off screen (as in SoulseekQt's options)
            self.reset_sizes_row,
            Row("button", _("Install an add-on from a file"),
                _("To try it before it's published: the .zip, also as GitHub Actions gives it to you"),
                button=_("Choose file…"), callback=self.on_install_addon_file)
        ]

        about = [
            group(_("Version")),
            Row("label", _("Digsikah"), _("A client for the Soulseek network, to discover music"),
                get=_get_version),
            # Linux and Mac, some day, and help is welcome
            Row("button", _("Linux and Mac"),
                _("For now, Digsikah is only for Windows. We'd like to make it for Linux and Mac too, but we don't "
                  "know when yet. If you want to help, with code, testing or ideas, you're very welcome"),
                button=_("Help on GitHub"), callback=lambda *_args: open_uri(SOURCE_URL), link="web"),
            group(_("Credits")),
            Row("note", _("Digsikah wouldn't exist without the work of the people who made Nicotine+, and "
                          "before it Nicotine and PySoulSeek, since 2002. The network was created by Nir Arbel in "
                          "2001. Digsikah is an independent fork of Nicotine+, not related to the Nicotine+ "
                          "team or to Soulseek, and neither of them endorses it.")),
            Row("note", "\n".join(get_copyright_lines())),
            group(_("License and source code")),
            # The GPL's "Appropriate Legal Notices" (sections 0 and 5d): copyright, no warranty, that it can be shared,
            # and the license itself, readable without Internet
            Row("button", _("Free software · GPL 3.0 or later"),
                _("Digsikah is a modified version of Nicotine+. You can use it, study it, change it and share it "
                  "under this license. It comes as is, without any warranty"), button=_("Read the license"),
                callback=self.on_read_license, is_window=True),
            Row("button", _("Third-party licenses"),
                _("Icons, flags, country data and libraries in Digsikah, each with its license"),
                button=_("Show"), callback=self.on_third_party, is_window=True),
            # GPL section 6: the source code of this very version (its commit), when the build knows it
            Row("button", _("Source code"), SOURCE_URL.replace("https://", ""), button=_("Open on GitHub"),
                callback=lambda *_args: open_uri(get_source_url(SOURCE_URL)), link="web"),
            Row("button", _("Original project: Nicotine+"), NICOTINE_URL.replace("https://", ""),
                button=_("Open"), callback=lambda *_args: open_uri(NICOTINE_URL), link="web"),
            group(_("Support Soulseek")),
            Row("label", _("Privilege days you have left"),
                _("You can gift some to someone from their menu: Gift Privilege Days"), get=_get_privilege_days),
            Row("button", _("Become privileged"),
                _("The Soulseek network runs on donations. If you donate, you get “privileges” for a while: you go "
                  "first in everyone's queues. It's done on the official Soulseek website, and Digsikah gets "
                  "nothing from it"), button=_("Open slsknet.org"),
                callback=lambda *_args: core.users.request_check_privileges(should_open_url=True), link="web"),
            # Only when there's a donation link
            *([group(_("Support Digsikah")),
               Row("button", _("Make a donation"),
                   _("Digsikah is free and open source. A donation doesn't put you ahead in any queue: it's just "
                     "a way of saying thank you"), button=_("Open GitHub Sponsors"),
                   callback=lambda *_args: open_uri(DONATION_URL), link="web")] if DONATION_URL else []),
            group(_("Help and suggestions")),
            Row("button", _("Help and keyboard shortcuts"), _("A short guide to Soulseek and all the shortcuts (F1)"),
                button=_("Open the Help"), callback=self.on_help, link="page"),
            Row("button", _("Something doesn't work?"),
                _("We prepare a report you can read before sending it. Nothing is sent automatically"),
                button=_("Report an error…"), callback=self.on_report_error, is_window=True)
        ]

        return [
            ("general", _("General"), "sd-config-general-symbolic", general),
            ("appearance", _("Appearance"), "sd-config-appearance-symbolic", appearance),
            # It concerns the whole program, as in Windows (System › Notifications)
            ("notifications", _("Notifications"), "sd-config-notifications-symbolic", notifications),
            ("shares", _("Shared Folders"), "sd-shared-folder-symbolic", shares),
            ("downloads", _("Downloads"), "sd-config-downloads-symbolic", downloads),
            ("uploads", _("Uploads"), "sd-config-uploads-symbolic", uploads),
            ("search", _("Search"), "sd-config-search-symbolic", search),
            # Social, with the same name and icon as its tab
            ("chat", _("Social"), "sd-users-symbolic", chat),
            # Only where it can play (Windows)
            *([
                ("player", _("Player"), "sd-config-player-symbolic", player),
            ] if sdaudio.is_available() else []),
            ("privacy", _("Privacy"), "sd-config-privacy-symbolic", privacy),
            ("connection", _("Connection"), "sd-config-connection-symbolic", connection),
            ("tools", _("Tools"), "sd-config-tools-symbolic", tools),
            ("about", _("About"), "sd-config-about-symbolic", about)
        ]

    # Building #

    def _create_page(self, section_id, title, rows):

        # 4 px between cards, as in Windows 11 Settings. The same space as the sidebar and every section: EDGE at the
        # right, GAP above and below, and GAP under the title
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=24, margin_end=EDGE,
                      margin_top=GAP, margin_bottom=GAP)

        # The sentence under the title goes close to it and further from the cards: it explains the title
        has_intro = section_id in self._get_page_intros()
        header = Gtk.Box(spacing=12, margin_bottom=0 if has_intro else 8)
        title_label = Gtk.Label(label=title, xalign=0, hexpand=True)
        add_css_class(title_label, "sd-settings-title")
        header.append(title_label)

        advanced_rows = rows[rows.index(ADVANCED) + 1:] if ADVANCED in rows else []
        num_advanced = self._count_cards(advanced_rows)

        if num_advanced:
            link = Gtk.Button(valign=Gtk.Align.CENTER)

            def update_link():
                # A card that comes and goes with the option above counts while you see it
                count = self._count_cards(advanced_rows)
                link.set_label(ngettext("%s advanced option below ↓", "%s advanced options below ↓", count) % count)

            update_link()
            self.advanced_link_updaters.append(update_link)
            add_css_class(link, "sd-link")
            add_css_class(link, "flat")
            header.append(link)

        box.append(header)
        self._append_page_intro(box, section_id)
        card = None
        last_card = None
        main_card = None  # the last one that doesn't depend on another: what brings the groups that come and go
        group_revealer = None
        first_cards = None
        advanced_box = None

        for row in rows:
            if row is ADVANCED:
                advanced_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=24)
                separator = Gtk.Separator(margin_bottom=12)
                advanced_box.append(separator)
                # Between the title of the page (28) and those of the groups (14), as it has groups of its own
                advanced_title = Gtk.Label(label=_("Advanced options"), xalign=0)
                add_css_class(advanced_title, "sd-subtitle")
                advanced_box.append(advanced_title)
                advanced_note = Gtk.Label(
                    label=_("For those who want to control everything. If you don't touch anything, it already "
                            "works well."), xalign=0, wrap=True, margin_bottom=12)
                add_css_class(advanced_note, "sd-t2")
                advanced_box.append(card_text(advanced_note))
                box.append(advanced_box)
                card = last_card = group_revealer = None

                if num_advanced:
                    link.connect("clicked", self.on_scroll_to, advanced_box)
                continue

            parent = advanced_box if advanced_box is not None else box

            if row.kind == "group":
                group_revealer = first_cards = None

                if row.sensitive is not None:
                    group_revealer = self._append_dependent_group(main_card, row)
                    parent = group_revealer.get_child()

                label = Gtk.Label(label=row.title, xalign=0, margin_top=20, margin_bottom=4)
                add_css_class(label, "sd-group-title")
                parent.append(label)
                row.found_widget = label
                card = last_card = None
                continue

            if group_revealer is not None:
                parent = group_revealer.get_child()

            row.page_icon = None

            if row.kind == "note":
                # A card is something you can use or a value: a text alone goes under the title of its group, without
                # a box, as the sentence of "Advanced options"
                note = self._create_row(row)
                parent.append(note)
                row.found_widget = note
                self.all_rows.append((section_id, row))
                card = last_card = None
                continue

            if row.sensitive is not None and last_card is not None and group_revealer is None:
                self._append_dependent_row(parent, last_card, row, section_id)
                self.all_rows.append((section_id, row))
                continue

            if card is None:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                add_css_class(card, "sd-card")
                add_css_class(card, "sd-settings-card")

                if group_revealer is not None:
                    parent.append(card)
                    row.revealer = group_revealer
                    row.parent_card = main_card

                elif row.sensitive is not None and main_card is not None:
                    # The first of its group: the space under it goes with it, so what follows is always as far from
                    # the title
                    card.set_margin_bottom(4)
                    first_cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                    first_cards.append(self._create_dependent_revealer(card, row))
                    parent.append(first_cards)
                    row.revealer = card.get_parent()
                    row.parent_card = main_card

                elif first_cards is not None:
                    first_cards.append(card)
                    first_cards = None
                    main_card = card

                else:
                    parent.append(card)
                    main_card = card

            row.page_icon = self._get_option_icon(row, section_id)
            row_widget = self._create_row(row)

            if card.get_first_child() is not None:
                card.append(Gtk.Separator())

            card.append(row_widget)
            row.found_widget = card
            self.all_rows.append((section_id, row))
            last_card = card

            if row.kind == "order":
                self._add_expander(card)
                child_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                add_css_class(child_box, "sd-settings-child")
                child_box.append(Gtk.Separator())
                child_box.append(self._create_order(row))
                card.sd_expander_children.append(child_box)

            # Each option in its own card, the advanced ones too, as in Windows 11 Settings
            card = None

        if section_id not in {"about", "privacy"}:
            restore = Gtk.Button(label=_("Restore this section"), halign=Gtk.Align.START, margin_top=24)
            with_icon(restore, "sd-fl-arrow-reset-symbolic")
            add_css_class(restore, "sd-settings-control")
            restore.connect("clicked", self.on_restore_section, rows, title)
            box.append(restore)

        scrolled = Gtk.ScrolledWindow(child=PageColumn(box, self.CONTENT_WIDTH),  # centred, as Help
                                      hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.section_boxes[section_id] = scrolled
        return scrolled

    @staticmethod
    def _create_dependent_revealer(child, row):
        """333 ms to open and 167 ms to close, as the content of WinUI's Expander."""

        return Gtk.Revealer(child=child, transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                            transition_duration=333, reveal_child=bool(row.sensitive()))

    def _append_dependent_group(self, main_card, row):
        """A group that comes and goes with the option of main_card, in the same box as the other cards that do."""

        revealer = self._create_dependent_revealer(
            Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=4), row)
        main_card.get_parent().append(revealer)
        row.revealer = revealer
        row.parent_card = main_card
        return revealer

    def _append_dependent_row(self, parent, card_above, row, section_id):
        """An option that depends on the one above: a card like the others that slides out while it applies. A ˅ would
        move the switch out of line with the others."""

        if row.place in {"beside", "below"}:
            # In the card of the previous one: the end of a schedule, its bar of the day, the preview of a name
            card = parent.get_last_child().get_last_child().get_child()
            row_widget = self._create_row(row)

            if row.place == "beside":
                card.sd_line.append(row_widget)
            else:
                card.sd_body.append(row_widget)
        else:
            if card_above.get_parent() is parent:
                # Both in a box without spacing: the 4 px between them come and go with the second card
                cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                parent.remove(card_above)
                cards.append(card_above)
                parent.append(cards)

            if row.place != "line":
                row.page_icon = self._get_option_icon(row, section_id)

            row_widget = self._create_row(row)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=4)
            add_css_class(card, "sd-card")
            add_css_class(card, "sd-settings-card")
            card.sd_body = card

            if row.place == "line":
                card.sd_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
                card.append(card.sd_body)

                for set_margin in (card.sd_body.set_margin_start, card.sd_body.set_margin_end,
                                   card.sd_body.set_margin_top, card.sd_body.set_margin_bottom):
                    set_margin(16)

                card.sd_line = Gtk.Box(spacing=12)
                icon = Gtk.Image(icon_name=self._get_icon(row.line_title, section_id), margin_end=4)
                add_css_class(icon, "sd-settings-row-icon")
                title = Gtk.Label(label=row.line_title, xalign=0, hexpand=True)
                add_css_class(title, "sd-settings-row-title")
                card.sd_line.append(icon)
                card.sd_line.append(title)
                card.sd_line.append(row_widget)
                card.sd_body.append(card.sd_line)
            else:
                card.sd_body.append(row_widget)

            card_above.get_parent().append(self._create_dependent_revealer(card, row))

        row.revealer = card.get_parent()
        row.found_widget = card
        row.parent_card = card_above

    @staticmethod
    def _count_cards(rows):
        """The link counts the options you see, one per card."""

        count = 0
        after_card = False

        for row in rows:
            if row.kind == "group":
                after_card = False
                continue

            if row.sensitive is not None and after_card and (row.place in {"beside", "below"} or not row.sensitive()):
                continue

            if row.kind != "note":
                count += 1

            after_card = True

        return count

    @staticmethod
    def _add_expander(card):
        """The ˅ at the end of a card without a switch that shows what it holds (SettingsExpander)."""

        button = Gtk.ToggleButton(icon_name="sd-chevron-down-symbolic", valign=Gtk.Align.CENTER,
                                  tooltip_text=_("More options"))
        add_css_class(button, "flat")
        add_css_class(button, "sd-icon-button")
        add_css_class(button, "sd-settings-expander")
        button.update_property([Gtk.AccessibleProperty.LABEL], [_("More options")])

        # The options slide down from under the card's line, as the content of WinUI's Expander (333 ms to open, 167 ms
        # to close), and the ˅ turns over (the CSS turns it while the button is pressed)
        children = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(children, "sd-settings-children")
        revealer = Gtk.Revealer(child=children, transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                transition_duration=333, reveal_child=False)
        card.append(revealer)
        card.sd_expander_children = children

        def on_toggled(button):
            revealer.set_transition_duration(333 if button.get_active() else 167)
            revealer.set_reveal_child(button.get_active())

        button.connect("toggled", on_toggled)
        row_box = card.get_first_child()
        # The button has 8 px around its drawing: with half the margin, the ˅ is as far from the edge as a › or a switch
        row_box.set_margin_end(8)

        row_box.append(button)

    def _get_option_icon(self, row, section_id):

        return None if row.kind in {"custom", "note"} else self._get_icon(row.title, section_id)

    def _get_icon(self, title, section_id):

        if self._option_icons is None:
            self._option_icons = {_(option): icon for option, icon in OPTION_ICONS.items()}
            self._section_icons = {sid: icon for sid, _title, icon, _rows in self.sections}

        for (option_section_id, option_title), icon in SECTION_OPTION_ICONS.items():
            if option_section_id == section_id and _(option_title) == title:
                return icon

        return self._option_icons.get(title) or self._section_icons.get(section_id)

    @staticmethod
    def _get_page_intros():
        """What each section is for and the Help page that explains it, as at the top of every page of
        PowerToys' settings (SettingsPageControl: a sentence and "Learn more" links)."""

        return {
            "general": (_("How Digsikah starts and closes, its language and updates"), None),
            "appearance": (_("Theme, accent color, text size and the tabs"), None),
            "shares": (_("What you share, who can download it, locks and people who don't share"), "locks"),
            "downloads": (_("Where your downloads go, what happens while they download and when they finish"),
                          "formats"),
            "uploads": (_("Your upload limit, who goes first in the queue and when to throttle uploads"), "manners"),
            "search": (_("Your search history and how results are shown"), "search"),
            "chat": (_("Away status, messages and rooms"), "manners"),
            "player": (_("Where your music plays, what comes next and what's written down"), None),
            "privacy": (_("What Digsikah sends, who can contact you and what others see"), None),
            "notifications": (_("What Digsikah tells you about, and how"), None),
            "connection": (_("Your Soulseek account and how others connect to you"), "ports"),
            "tools": (_("Backups, logs, your data and add-ons"), None),
            "about": (_("The version, the licenses and how to support Soulseek"), None)
        }

    def _append_page_intro(self, box, section_id):

        description, topic_id = self._get_page_intros().get(section_id, (None, None))

        if not description:
            return

        intro = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_bottom=12)
        label = Gtk.Label(label=description, xalign=0, wrap=True)
        add_css_class(label, "sd-t2")
        intro.append(card_text(label))

        if topic_id is not None:
            from pynicotine.gtkgui.sdhelp import get_topics  # pylint: disable=import-outside-toplevel
            topic_title = next((title for tid, title, *_rest in get_topics() if tid == topic_id), None)

            if topic_title:
                link = Gtk.Button(label=_("Learn more: %s") % topic_title, halign=Gtk.Align.START)
                add_css_class(link, "sd-link")
                add_css_class(link, "flat")
                add_css_class(link, "sd-intro-link")
                link.connect("clicked", lambda *_args: self.application.show_help(topic_id))
                intro.append(link)

        box.append(intro)

    def _create_row(self, row):

        if row.kind == "custom":
            # A block of its own under an option, e.g. the name patterns
            row.widget = row.callback()
            return row.widget

        if row.kind == "note":
            label = Gtk.Label(label=row.title, xalign=0, wrap=True)
            add_css_class(label, "sd-t2")
            note = card_text(label)
            note.set_margin_bottom(12)
            return note

        # 24 px between the texts and the control, as a Windows 11 SettingsCard. 12 above and below, about what a title
        # and one line leave in a card of 68, so a longer text has the same air
        box = Gtk.Box(spacing=24, margin_start=16, margin_end=16, margin_top=12, margin_bottom=12)
        # 4 px more than in a SettingsCard: at 0 the description looked glued to the title. The same as in the results
        # of the search (widgets/sdfindpage.py)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        title = Gtk.Label(label=row.title, xalign=0, wrap=True)
        add_css_class(title, "sd-settings-row-title")
        texts.append(card_text(title))

        if row.kind == "folder":
            # As in Windows 11 › Settings › Storage, the path on the line under the title, cut in the
            # middle if it doesn't fit, and the whole path in the tooltip. The button stays on the right
            row.widget = sdlayout.full_text_when_cut(
                Gtk.Label(xalign=0, ellipsize=2, max_width_chars=70))  # Pango.EllipsizeMode.MIDDLE
            add_css_class(row.widget, "sd-t2")
            add_css_class(row.widget, "sd-small")
            self._set_folder_label(row)
            texts.append(card_width(row.widget))

        if row.subtitle or row.kind in {"addon", "order", "button", "name_format"}:
            text = self._get_subtitle(row)
            subtitle = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=70)
            add_css_class(subtitle, "sd-t2")
            add_css_class(subtitle, "sd-small")

            if row.callback == self.on_open_logs:  # pylint: disable=comparison-with-callable
                # A path: one line, cut in the middle, whole in the tooltip
                subtitle.set_wrap(False)
                subtitle.set_ellipsize(2)  # Pango.EllipsizeMode.MIDDLE
                sdlayout.full_text_when_cut(subtitle)

            texts.append(card_text(subtitle) if subtitle.get_wrap() else card_width(subtitle))
            row.subtitle_label = subtitle
            # A button without a text under its title has one once you click it, to say that it's done
            subtitle.set_visible(bool(text) or row.kind != "button")

        page_icon = getattr(row, "page_icon", None)

        if page_icon:
            # The card's icon on the left, 16 px, as Windows 11 Settings' HeaderIcon
            head = Gtk.Box(spacing=16, hexpand=True)
            icon = Gtk.Image(icon_name=page_icon, valign=Gtk.Align.CENTER)
            add_css_class(icon, "sd-settings-row-icon")
            head.append(icon)
            head.append(texts)
            box.append(head)
        else:
            box.append(texts)

        if row.kind == "order":
            return box  # its list goes under the ˅ (_create_page)

        if row.link is not None:
            # The whole card takes you there, with › (or ↗ for the web), as in Windows 11 Settings
            icon = Gtk.Image(icon_name="sd-chevron-right-symbolic" if row.link == "page" else "external-link-symbolic",
                             valign=Gtk.Align.CENTER)
            add_css_class(icon, "sd-t2")
            box.append(icon)
            link_button = Gtk.Button(child=box, tooltip_text=row.button if row.link == "web" else None)
            add_css_class(link_button, "sd-settings-link")
            link_button.connect("clicked", lambda *_args: row.callback())
            return link_button

        control = self._create_control(row)

        if row.place in {"line", "beside"}:
            box.set_spacing(12)
            add_css_class(title, "sd-lead-in")

            for set_margin in (box.set_margin_start, box.set_margin_end, box.set_margin_top, box.set_margin_bottom):
                set_margin(0)

            texts.set_hexpand(False)

        if control is not None:
            control.set_valign(Gtk.Align.CENTER)
            add_css_class(control, "sd-settings-control")
            box.append(control)
            # Narrator reads "Start with Windows, toggle switch, on", not a bare "toggle switch"
            sdkeyboard.label_control(control, title, getattr(row, "subtitle_label", None))

            if row.kind != "switch" and row.place is None:
                # Wide controls go under the title in a narrow window, as a SettingsCard
                self.sd_wrap_rows.append((box, control))

        if row.sensitive is not None:
            # Rows that depend on a switch above are greyed out while it's off
            row.row_box = box
            box.set_sensitive(bool(row.sensitive()))

        return box

    @staticmethod
    def _get_subtitle(row):
        return (row.warning() if row.warning is not None and row.get_value() else "") or row.subtitle

    def update_sensitivity(self):

        self.schedule_timeline.refresh()

        for _section_id, row in self.all_rows:
            if row.warning is not None:
                row.subtitle_label.set_label(self._get_subtitle(row))

            if row.revealer is not None:
                is_needed = bool(row.sensitive())
                row.revealer.set_transition_duration(333 if is_needed else 167)
                row.revealer.set_reveal_child(is_needed)

            box = getattr(row, "row_box", None)

            if box is not None:
                box.set_sensitive(bool(row.sensitive()))

        for update_link in self.advanced_link_updaters:
            update_link()

    def _create_control(self, row):  # pylint: disable=too-many-return-statements

        if row.kind == "switch":
            # "On" / "Off" next to the switch, as in Windows 11 Settings
            box = Gtk.Box(spacing=12)
            state_label = Gtk.Label(xalign=1)
            add_css_class(state_label, "sd-switch-state")
            row.widget = Gtk.Switch(active=bool(row.get_value()), valign=Gtk.Align.CENTER)
            row.widget.connect("notify::active", lambda switch, _param: row.change_value(switch.get_active()))
            row.widget.connect("notify::active", self._on_switch_state, state_label)
            self._on_switch_state(row.widget, None, state_label)
            box.append(state_label)
            box.append(row.widget)
            return box

        if row.kind == "choice":
            values = [value for value, _label in row.options]
            current = row.get_value()

            if current not in values:
                # A value set by hand in the config file: keep it on the list
                row.options += [(current, str(current))]
                values.append(current)

            if row.key == "sd_accent":
                return self._create_swatches(row, values, current)

            row.widget = create_dropdown([label for _value, label in row.options])
            row.widget.set_selected(values.index(current))
            row.values = values
            row.widget.connect("notify::selected",
                               lambda dropdown, _param: row.change_value(values[dropdown.get_selected()],
                                                                         call_later=_call_when_closed))
            return row.widget

        if row.kind == "name_format":
            from pynicotine.gtkgui.sdrenameview import NameFormat  # pylint: disable=import-outside-toplevel
            row.name_format = NameFormat(self.application, row.key, row.title, row.subtitle_label, row.change_value)
            row.widget = row.name_format.dropdown
            return row.name_format.widget

        if row.kind == "number":
            row.widget = as_number_field(Gtk.SpinButton.new_with_range(row.minimum, row.maximum, 1))
            row.widget.set_value(row.get_value())
            row.widget.connect("value-changed", lambda *_args: self._save_later(row))
            self._save_when_left(row)
            ignore_wheel(row.widget)
            return row.widget

        if row.kind == "text":
            row.widget = Gtk.Entry(text=str(row.get_value() or ""), width_chars=28,
                                   placeholder_text=row.placeholder or "")
            row.widget.connect("changed", lambda *_args: self._save_later(row))
            row.widget.connect("activate", lambda *_args: self._save_typed(row))
            self._save_when_left(row)

            if row.key not in self.LONG_TEXT_KEYS:
                return row.widget

            long_text = self._create_long_text(row)

            if row.key not in self.RESTORABLE_TEXT_KEYS:
                return long_text

            # "Restore Text": back to the text that comes with the program
            box = Gtk.Box(spacing=8)
            box.append(long_text)
            restore = Gtk.Button(icon_name="sd-fl-arrow-reset-symbolic", tooltip_text=_("Restore text"),
                                 valign=Gtk.Align.CENTER)
            add_css_class(restore, "flat")
            restore.connect("clicked", lambda *_args: row.widget.set_text(row.get_default()))
            box.append(restore)
            return box

        if row.kind == "territories":
            picker = TerritoryPicker(row.change_value, get_artist_regions)
            picker.set_codes(get_chosen())
            row.widget = picker.widget
            row.picker = picker
            return row.widget

        if row.kind == "time":
            row.widget = TimePicker(row.title, row.get_value(), row.change_value)
            return row.widget

        if row.kind == "folder":
            # The path is under the title
            button = Gtk.Button(label=_("Change…"))
            button.connect("clicked", self.on_change_folder, row)
            return button

        if row.kind == "addon":
            box = Gtk.Box(spacing=12)
            row.spinner = Spinner(visible=False)
            row.widget = Gtk.Button()
            add_css_class(row.widget, "sd-settings-control")
            row.widget.connect("clicked", self.on_addon_button, row)
            box.append(row.spinner)
            box.append(row.widget)
            self._update_addon_row(row)
            return box

        if row.kind == "button":
            row.widget = Gtk.Button(label=row.button)
            row.widget.connect("clicked", lambda *_args: row.callback())
            return row.widget

        if row.kind == "label":
            # Not selectable: it came up highlighted when opening the section
            row.widget = Gtk.Label(label=str(row.get_value()))
            add_css_class(row.widget, "sd-t2")
            return row.widget

        return None

    @staticmethod
    def _on_switch_state(switch, _param, label):
        label.set_label(_("On") if switch.get_active() else _("Off"))

    def _create_order(self, row):
        """The list with the order of the tabs at the top, under the ˅ of its card. It can be dragged by its handle, or
        moved with Alt+Up/Down, as in Windows 11 lists."""

        # Under the texts of the card, not under its icon
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=48, margin_end=16,
                       margin_top=12, margin_bottom=12)
        add_css_class(card, "sd-order")

        row.widget = OrderList(lambda index, target: self._move_order_item(row, index, target))
        add_css_class(row.widget, "sd-order-list")
        row.widget.update_property([Gtk.AccessibleProperty.LABEL], [row.title])
        card.append(row.widget)

        restore = Gtk.Button(label=_("Restore classic order"), halign=Gtk.Align.START)
        with_icon(restore, "sd-fl-arrow-reset-symbolic")
        add_css_class(restore, "flat")
        add_css_class(restore, "sd-link-button")
        restore.connect("clicked", self.on_order_restore, row)
        card.append(restore)
        row.order_restore = restore

        self._fill_order(row)
        return card

    def _get_order(self, row):

        chrome = getattr(self.application.window, "sd_chrome", None)
        groups = {group[0]: group for group in chrome.GROUPS
                  if group[0] != "collection" or is_collection_shown()} if chrome is not None else {}
        order = [group_id for group_id in row.get_value() if group_id in groups]
        order += [group_id for group_id in groups if group_id not in order]
        return order, groups

    def _fill_order(self, row, focus_index=None):

        order, groups = self._get_order(row)

        row.subtitle_label.set_label(" · ".join(groups[group_id][1] for group_id in order))

        row.widget.remove_all()

        for index, group_id in enumerate(order):
            _group_id, label, icon_name, *_rest = groups[group_id]

            line = Gtk.Box(spacing=12)
            add_css_class(line, "sd-order-line")

            handle = Gtk.Image(icon_name="sd-drag-handle-symbolic",
                               tooltip_text=_("Drag to move, or press Alt+↑ or Alt+↓"))
            add_css_class(handle, "sd-order-handle")
            line.append(handle)

            position = Gtk.Label(label=str(index + 1), width_chars=2, xalign=1)
            add_css_class(position, "sd-t2")
            line.append(position)
            line.append(Gtk.Image(icon_name=icon_name))
            line.append(Gtk.Label(label=label, xalign=0, hexpand=True))

            list_row = Gtk.ListBoxRow(child=line, activatable=False)
            row.widget.append(list_row)

            # Alt+↑ / Alt+↓, as in Windows lists that can be put in order
            key_controller = Gtk.EventControllerKey()
            key_controller.connect("key-pressed", self._on_order_key_pressed, row, index)
            list_row.add_controller(key_controller)
            list_row.set_focusable(True)
            list_row.update_property([Gtk.AccessibleProperty.KEY_SHORTCUTS], ["Alt+ArrowUp Alt+ArrowDown"])

        is_classic = order == [group_id for group_id in row.get_default() or order if group_id in groups]
        row.order_restore.set_visible(not is_classic)

        if focus_index is not None:
            focus_row = row.widget.get_row_at_index(focus_index)

            if focus_row is not None:
                focus_row.grab_focus()

    def _move_order_item(self, row, index, target):

        order, _groups = self._get_order(row)

        if index == target or not 0 <= target < len(order):
            return False

        order.insert(target, order.pop(index))
        row.set_value(order)
        self._fill_order(row, focus_index=target)

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.update_tab_order()

        return False

    def on_order_restore(self, _button, row):

        row.set_value(list(row.get_default()))
        self._fill_order(row)

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.update_tab_order()

    def _on_order_key_pressed(self, _controller, keyval, _keycode, state, row, index):

        if not state & Gdk.ModifierType.ALT_MASK:
            return False

        if keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up):
            self._move_order_item(row, index, index - 1)
            return True

        if keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            self._move_order_item(row, index, index + 1)
            return True

        return False

    @staticmethod
    def _create_long_text(row):
        """A long message: the field shows it cut with "…", and you edit it in place
        when you click it. Enter, Esc or clicking elsewhere shows it whole again."""

        stack = Gtk.Stack(hhomogeneous=True, vhomogeneous=True)
        # An empty text looks empty, with a grey hint, not "—"
        # Empty, it shows the field's example in grey, or nothing (no "Click to type")
        preview_label = Gtk.Label(label=row.widget.get_text() or row.placeholder or "", ellipsize=3, xalign=0,
                                  max_width_chars=28, width_chars=28)

        if not row.widget.get_text():
            add_css_class(preview_label, "sd-t2")
        sdlayout.full_text_when_cut(preview_label)
        preview_button = Gtk.Button(child=preview_label)
        add_css_class(preview_button, "sd-text-preview")
        stack.add_child(preview_button)
        stack.add_child(row.widget)

        def show_preview(*_args):
            text = row.widget.get_text()
            preview_label.set_label(text or row.placeholder or "")

            if text:
                preview_label.remove_css_class("sd-t2")
            else:
                add_css_class(preview_label, "sd-t2")
            stack.set_visible_child(preview_button)

        def edit(*_args):
            stack.set_visible_child(row.widget)
            row.widget.grab_focus()

        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", show_preview)
        row.widget.add_controller(focus_controller)
        row.widget.connect("activate", show_preview)
        row.widget.connect("notify::text", lambda *_args: (
            None if stack.get_visible_child() is row.widget else show_preview()))
        preview_button.connect("clicked", edit)
        Accelerator("Escape", row.widget, lambda *_args: (show_preview(), True)[1])
        return stack

    def _create_swatches(self, row, values, current):
        """The accent colours as circles, and Windows' own at the end."""

        box = sdkeyboard.ChoiceBox(spacing=8)
        add_css_class(box, "sd-swatches")
        group_button = None
        labels = accent_labels()
        css = []
        swatches = {}
        # A colour of one's own (#rrggbb) goes on the palette button at the end, not as one more circle
        ordered = [value for value in values
                   if value != sdtheme.WINDOWS_ACCENT and not str(value).startswith("#")]

        if sdtheme.WINDOWS_ACCENT in values:
            ordered.append(sdtheme.WINDOWS_ACCENT)

        for value in ordered:
            button = Gtk.ToggleButton(active=(value == current), group=group_button, valign=Gtk.Align.CENTER,
                                      tooltip_text=labels.get(value, str(value)))
            add_css_class(button, "sd-swatch")

            if value == sdtheme.WINDOWS_ACCENT:
                button.set_child(Gtk.Image(icon_name="sd-windows-symbolic"))
                add_css_class(button, "sd-swatch-windows")
            else:
                css_name = "sd-swatch-" + "".join(char for char in str(value) if char.isalnum())
                add_css_class(button, css_name)
                css.append(f"button.{css_name} {{ background-color: {sdtheme.resolve_accent(value)}; }}")

            button.connect("toggled", self.on_swatch_toggled, row, value)
            box.append(button)
            swatches[value] = button
            group_button = group_button or button

        provider = Gtk.CssProvider()
        provider.load_from_string("\n".join(css))
        Gtk.StyleContext.add_provider_for_display(  # pylint: disable=no-member
            box.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)

        row.swatches = swatches
        # Any color, with the picker, after a line
        separator = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        add_css_class(separator, "sd-bar-sep")
        box.append(separator)
        custom_button = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text=_("Custom color…"),
                                   child=Gtk.Image(icon_name="sd-palette-symbolic"))
        add_css_class(custom_button, "sd-swatch")
        add_css_class(custom_button, "sd-swatch-custom")
        custom_button.connect("clicked", self.on_custom_accent_clicked, row)
        box.append(custom_button)

        row.custom_button = custom_button
        row.custom_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(  # pylint: disable=no-member
            box.get_display(), row.custom_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2)
        row.widget = box
        row.values = values
        self._update_custom_swatch(row)
        self._update_accent_subtitle(row)
        return box

    @staticmethod
    def _update_custom_swatch(row):
        """The palette button takes the colour of one's own, with the ring, when it's the one in use."""

        value = str(row.get_value())
        is_custom = value.startswith("#")
        css = f"button.sd-swatch-custom.sd-swatch-on {{ background-color: {value}; }}" if is_custom else ""
        row.custom_provider.load_from_string(css)

        if is_custom:
            add_css_class(row.custom_button, "sd-swatch-on")
            row.custom_button.get_child().set_visible(False)
        else:
            remove_css_class(row.custom_button, "sd-swatch-on")
            row.custom_button.get_child().set_visible(True)

    def on_custom_accent_clicked(self, _button, row):

        ColorDialog(
            self.application, _("Custom color"), sdtheme.resolve_accent(row.get_value()),
            lambda color_hex: self._set_custom_accent(row, color_hex)
        ).present()

    def _set_custom_accent(self, row, value):

        row.change_value(value)
        self._update_swatches(row)

    def _update_swatches(self, row):
        """The ring goes to the colour in use: one of the circles, or the palette button and none of them."""

        value = row.get_value()

        for swatch_value, button in row.swatches.items():
            button.set_active(swatch_value == value)

        self._update_custom_swatch(row)
        self._update_accent_subtitle(row)

    def on_swatch_toggled(self, button, row, value):

        if not button.get_active():
            return

        row.change_value(value)
        self._update_custom_swatch(row)
        self._update_accent_subtitle(row)

    @staticmethod
    def _update_accent_subtitle(row):
        """Describes the chosen accent colour and where it's used."""

        subtitle_label = getattr(row, "subtitle_label", None)

        if subtitle_label is None:
            return

        value = str(row.get_value())
        name = (_("Custom (%s)") % value.upper()) if value.startswith("#") else accent_labels().get(value, value)
        subtitle_label.set_label(_("Now: %(name)s. %(text)s") % {"name": name, "text": row.subtitle})

    @staticmethod
    def _get_addon_texts(addon_id):
        """What the add-on does, its state, and the label of its button (None: no button)."""

        from pynicotine import sdaddons

        descriptions = {
            "flac_detective": _("Checks whether your FLACs come from an MP3. Downloads 50 MB and takes up 160 MB")
        }
        description = descriptions.get(addon_id, "")
        state = core.addons.get_state(addon_id) if core.addons is not None else sdaddons.STATE_NOT_INSTALLED

        if state == sdaddons.STATE_WORKING:
            return None, _("Downloading and installing…"), None  # alone, to stay on one line

        if state == sdaddons.STATE_SYSTEM:
            return description, _("Already installed in Python on this computer"), None

        if state == sdaddons.STATE_INSTALLED:
            return description, _("Installed"), _("Uninstall")

        if state == sdaddons.STATE_OUTDATED:
            return description, _("Made for another version of Digsikah"), _("Update")

        return description, None, _("Install")

    def _update_addon_row(self, row):

        from pynicotine import sdaddons

        description, state_text, button_label = self._get_addon_texts(row.key)
        is_working = core.addons is not None and core.addons.get_state(row.key) == sdaddons.STATE_WORKING
        error = core.addons.get_last_error(row.key) if core.addons is not None and not is_working else None

        # Why it couldn't be installed takes the place of the description, in red: at the end of it nobody saw it
        row.subtitle_label.set_label(error or " · ".join(text for text in (description, state_text) if text))

        if error:
            row.subtitle_label.remove_css_class("sd-t2")
            add_css_class(row.subtitle_label, "sd-red")
        else:
            row.subtitle_label.remove_css_class("sd-red")
            add_css_class(row.subtitle_label, "sd-t2")

        row.spinner.set_visible(is_working)
        row.spinner.set_spinning(is_working)
        row.widget.set_visible(button_label is not None)
        row.widget.set_label(button_label or "")

    def update_addons(self, *_args):

        for _section_id, row in self.all_rows:
            if row.kind == "addon" and row.widget is not None:
                self._update_addon_row(row)

    @staticmethod
    def _get_folder_text(row):

        value = row.get_value()
        return os.path.normpath(os.path.expandvars(value)) if value else "—"

    def _set_folder_label(self, row):

        text = self._get_folder_text(row)
        row.widget.set_label(text)

    def _update_bell(self):
        """The bell is crossed out with Do not disturb, and its switch shows the same."""

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.bell.update()

    def update_values(self):
        """What changed elsewhere (the theme button, the share downloads switch…)."""

        for _section_id, row in self.all_rows:
            if row.timer_id is None:  # what you're typing isn't lost
                self._update_control(row)

    def update_account(self):
        """You signed in or out, maybe from here."""

        for row in (self.username_row, self.session_row):
            self._update_control(row)

    def _update_control(self, row):
        """The control of an option shows its value."""

        if row.widget is None or row.kind == "custom":
            return

        if row.kind == "button":
            if row is self.session_row:
                row.widget.set_label(_("Sign in") if config.need_config() else _("Sign out"))

            return

        value = row.get_value()

        if row.kind == "switch":
            row.widget.set_active(bool(value))

        elif row.kind == "name_format":
            row.name_format.update()

        elif row.kind == "label":
            row.widget.set_label(str(value))

        elif row.kind == "choice" and row.key == "sd_accent":
            self._update_swatches(row)

        elif row.kind == "choice" and value in row.values:
            # The theme, when it changed with the button of the top bar
            row.widget.set_selected(row.values.index(value))

        elif row.kind == "number":
            row.widget.set_value(value)

        elif row.kind == "text" and row.widget.get_text() != str(value or ""):
            row.widget.set_text(str(value or ""))

        elif row.kind == "folder":
            self._set_folder_label(row)

        elif row.kind == "time":
            row.widget.set_time(value)

        elif row.kind == "territories":
            # Also from the page of an artist
            row.picker.set_codes(get_chosen())

    # Events #

    def present(self):

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            # Back from your profile, Help… comes to the same section of Settings
            chrome.register_overlay_place("settings", _("Settings"), self._get_place_state, self._show_place_state)
            self.found_query = None
            chrome.settings_back_handlers["settings"] = self.go_back_to_results
            chrome.settings_escape_handlers["settings"] = self.on_escape
            chrome.settings_search_handlers["settings"] = self.focus_search
            chrome.settings_back_texts["settings"] = lambda: _("Back") if self.found_query else None
            chrome.show_settings(self.widget)

        self.on_show()

    def _get_place_state(self):
        """The section, how far down it was and, when you were looking at the results of a search, what you typed."""

        if self.pill_row is None:
            return None

        section_id = self.pill_row.section_id
        scrolled = self.section_boxes.get(section_id)
        position = scrolled.get_vadjustment().get_value() if scrolled is not None else 0
        has_results = self.stack.get_visible_child_name() == "search-results"
        return section_id, position, self.search_entry.get_text() if has_results else ""

    def _show_place_state(self, state):

        self.present()

        if state is None:
            return

        section_id, position, query = state
        self.show_section(section_id)

        if query:
            self._show_results(query)
            return

        if section_id in self.section_boxes:
            # After opening it, which goes to the top
            idle_add(self._scroll_section, section_id, position)

    def _scroll_section(self, section_id, position):
        self.section_boxes[section_id].get_vadjustment().set_value(position)
        return False

    def close(self):

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.hide_settings()

    def destroy(self):
        """Nothing to do: the main window takes it away."""

    def focus_search(self):
        """Ctrl+F. In a narrow window the field is in a menu."""
        return self.search_entry.get_mapped() and self.search_entry.grab_focus()

    def on_escape(self, *_args):

        if sdkeyboard.clear_text(self.search_entry):
            # First the search, then the page
            return True

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            # Esc is back, to where you were before Settings
            chrome.go_back()
        else:
            self.close()

        return True

    def on_show(self, *_args):
        self.update_values()
        idle_add(self._scroll_sections_to_top)

    def _scroll_sections_to_top(self):
        """Back to the top: the first control that takes the focus scrolls the section to the middle."""

        for section_id, scrolled in self.section_boxes.items():
            if section_id != self.found_section_id:
                scrolled.get_vadjustment().set_value(0)

        return False

    def show_section(self, section_id):

        list_row = self.sidebar_rows.get(section_id)

        if list_row is not None:
            self.sidebar.select_row(list_row)
            sdkeyboard.follow_selection(self.sidebar)

    def _get_sidebar_pill_rect(self, list_row):
        """Where the pill of a chosen section is (.sd-pill: 3×16 px at the left, in the middle of the row)."""

        rect = widget_rect(list_row.sd_pill, self.sidebar)

        if rect is None:
            return None

        x, y, width, height = rect
        pill_width, pill_height = max(width, round(3 * get_ui_scale())), round(16 * get_ui_scale())
        return x, y + (height - pill_height) / 2, pill_width, pill_height

    def on_section_selected(self, _list_box, list_row):

        if list_row is None:
            return

        if list_row is not self.pill_row:
            self.application.window.sd_chrome.turn_part(
                self.stack, self.pill_row is None or list_row.get_index() > self.pill_row.get_index(),
                is_vertical=True)
            self.sidebar_line.slide(self.pill_row, list_row)
            self.pill_row = list_row

        self.found_query = self.found_section_id = None
        self.search_entry.set_text("")
        self.stack.set_visible_child_name(list_row.section_id)
        idle_add(self._scroll_sections_to_top)

    def on_scroll_to(self, _button, widget):

        scrolled = widget.get_ancestor(Gtk.ScrolledWindow)
        result = widget.compute_point(scrolled.get_child(), Graphene.Point())

        if result[0]:
            scrolled.get_vadjustment().set_value(result[1].y)

    def _get_find_entries(self):
        """Every section, every group of options and every option."""

        keywords = get_option_keywords()
        intros = self._get_page_intros()
        entries = []

        for section_id, section_title, section_icon, rows in self.sections:
            entries.append(FindEntry(section_title, section_title, intros.get(section_id, ("", None))[0],
                                     icon_name=section_icon,
                                     callback=lambda section_id=section_id: self.on_open_found(section_id)))
            group_entry = None
            group_titles = []

            for row in rows:
                if row.kind in {"note", "custom"} or row is ADVANCED:
                    continue

                entry = FindEntry(section_title, row.title, row.subtitle, keywords.get(row.title, ""),
                                  self._get_option_icon(row, section_id),
                                  lambda section_id=section_id, row=row: self.on_open_found(section_id, row))
                entries.append(entry)

                if row.kind == "group":
                    if group_entry is not None:
                        group_entry.text = ", ".join(group_titles)

                    group_entry, group_titles = entry, []
                    continue

                group_titles.append(row.title)

            if group_entry is not None:
                group_entry.text = ", ".join(group_titles)

        return entries

    def on_search_changed(self, entry):

        query = entry.get_text().strip()

        if not query:
            if self.sidebar.get_selected_row() is None:
                self.sidebar.select_row(self.pill_row)
            return

        if self.find_page.index is None:
            self.find_page.set_entries(self._get_find_entries())

        self.found_query = None
        self.find_page.find(query)
        # The results are of every section: none is the chosen one
        self.sidebar.unselect_all()
        self.stack.set_visible_child_name("search-results")

    def on_open_found(self, section_id, row=None):

        if row is not None and row.opens_from_search:
            # Over the results, which are still there when you close it or go back
            row.callback()
            return

        query = self.search_entry.get_text()
        self.sidebar.select_row(self.sidebar_rows[section_id])
        self.found_query = query

        if row is None:
            return

        self.found_section_id = section_id
        expander = getattr(row, "expander", None)

        if expander is not None:
            # An option inside a folded card: it opens, so you see what you looked for
            expander.set_active(True)

        if row.revealer is not None and not row.sensitive():
            # Its card isn't there now, but the option that brings it is
            show_found(self.section_boxes[section_id], row.parent_card)

        elif row.found_widget is not None:
            show_found(self.section_boxes[section_id], row.found_widget)

    def go_back_to_results(self):
        """Back from an option you opened from the results returns to them."""

        if not self.found_query:
            return False

        self._show_results(self.found_query)
        return True

    def _show_results(self, query):
        self.search_entry.set_text(query)
        self.on_search_changed(self.search_entry)

    # What you type is saved when you stop, not at each key #

    @staticmethod
    def _get_typed_value(row):
        return row.widget.get_value_as_int() if row.kind == "number" else row.widget.get_text()

    def _save_later(self, row):

        if row.timer_id is not None:
            GLib.source_remove(row.timer_id)

        row.timer_id = GLib.timeout_add(row.delay, self._save_typed, row)

    def _save_when_left(self, row):

        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", lambda *_args: self._save_typed(row))
        row.widget.add_controller(focus_controller)

    def _save_typed(self, only_row=None, call_later=None):
        """Now, without waiting: you left the field, or Settings."""

        rows = [only_row] if only_row is not None else [row for _section_id, row in self.all_rows]

        for row in rows:
            if row.timer_id is None:
                continue

            GLib.source_remove(row.timer_id)
            row.timer_id = None
            row.change_value(self._get_typed_value(row), call_later)

        return GLib.SOURCE_REMOVE

    def _save_typed_before_quit(self):
        """Saved, but there's nothing to apply it to any more."""
        self._save_typed(call_later=lambda _function: None)

    def on_change_folder(self, _button, row):

        def on_selected(selected, _data):

            folder_path = next(iter(selected), None)

            if folder_path:
                row.set_value(folder_path)
                self._set_folder_label(row)

        FolderChooser(
            application=self.application,
            title=row.title,
            callback=on_selected,
            initial_folder=row.get_value()
        ).present()

    def on_restore_section(self, _button, rows, title):

        from pynicotine.gtkgui.widgets.dialogs import OptionDialog

        def on_response(_dialog, response_id, _data):

            if response_id != "ok":
                return

            for row in rows:
                self._restore_row(row)

        OptionDialog(
            application=self.application,
            title=_("Restore this section"),
            message=_("We'll restore the defaults in “%s”. Your data (groups, permissions, wishes and notes) won't "
                      "be touched.") % title,
            buttons=[("cancel", _("_Cancel")), ("ok", _("Restore"))],
            callback=on_response
        ).present()

    def _restore_row(self, row):

        default = row.get_default()

        if default is None or row.kind not in {
                "switch", "choice", "number", "text", "folder", "order", "time", "name_format"}:
            return

        if row.timer_id is not None:
            # What was being typed goes too
            GLib.source_remove(row.timer_id)
            row.timer_id = None

        if row.kind == "order":
            self.on_order_restore(None, row)
            return

        row.change_value(default)
        self._update_control(row)

    # Actions #

    def _apply_player(self):

        player = getattr(self.application.window, "sd_player", None)

        if player is not None:
            player.update_enabled()

    def _apply_transition(self):

        player = getattr(self.application.window, "sd_player", None)

        if player is not None:
            player.update_transition()

    def _apply_similar(self):

        player = getattr(self.application.window, "sd_player", None)

        if player is not None:
            player.update_similar()

    def _apply_waveform(self):

        player = getattr(self.application.window, "sd_player", None)

        if player is not None and player.window_view is not None:
            player.window_view.update_waveform()

    @staticmethod
    def _apply_artist_pictures():

        from pynicotine.gtkgui.sdartistauto import PictureFiller  # pylint: disable=import-outside-toplevel

        if PictureFiller.current is not None:
            PictureFiller.current.option_changed()

    def _apply_tray(self):

        if config.sections["ui"]["trayicon"]:
            self.application.tray_icon.load()
        else:
            self.application.tray_icon.unload(is_shutdown=False)

    def _update_transfers_search(self):

        downloads = getattr(self.application.window, "downloads", None)

        if downloads is not None and getattr(downloads, "sd_toolbar_actions", None) is not None:
            downloads.update_album_bar()

    def _update_transfers_single_row(self):

        for page_name in ("downloads", "uploads"):
            page = getattr(self.application.window, page_name, None)

            if page is not None and getattr(page, "sd_albums", False):
                page.tree_view.flatten_single_child_groups = config.sections["souldigger"]["transfers_single_file_row"]
                page.clear_model()
                page.update_model()

    def _update_counts(self):

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.update_counts()

    def _update_collection_tab(self):

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.update_tab_order()

        if self.order_row is not None and self.order_row.widget is not None:
            self._fill_order(self.order_row)

    def _apply_theme_and_button(self):

        _apply_theme()
        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.update_theme_button()

    def on_show_my_shares(self):
        self.close()
        self.application.window.change_main_page(self.application.window.myshares.page)

    def on_populate_search_history(self):
        self.application.window.search.populate_search_history()

    def on_clear_history(self):
        self.application.window.search.clear_search_history(on_undone=self._keep_row_text(self.clear_history_row))
        self._set_row_text(self.clear_history_row, _("Done: the search history is empty"))

    def on_clear_plays(self):

        database = get_database()
        rows = database.clear_plays() if database is not None else []
        put_back_text = self._keep_row_text(self.clear_plays_row)
        self._set_row_text(self.clear_plays_row, _("Done: there's nothing written down"))

        def undo():
            database.restore_plays(rows)
            put_back_text()

        if rows:
            show_note(_("What you've listened to, deleted"), undo=undo)

    def on_regroup_searches(self):

        for page in self.application.window.search.pages.values():
            page.clear_model()
            page.update_model()

    def on_show_search_flags(self):

        for page in self.application.window.search.pages.values():
            page.tree_view.update_cells()

    def on_clear_quick_filters(self):

        searches = self.application.window.search
        before = config.sections["searches"]["sd_quick_filters"][:]
        put_back_text = self._keep_row_text(self.quick_filters_row)
        searches.set_quick_filters([])
        self._set_row_text(self.quick_filters_row, _("Done: there are no saved filters left"))

        def undo():
            searches.set_quick_filters(before)
            put_back_text()

        if before:
            show_note(ngettext("%s filter removed", "%s filters removed", len(before)) % humanize(len(before)),
                      undo=undo)

    def on_show_my_profile(self):
        self.close()
        self.application.on_sd_my_profile()

    def on_privacy_help(self):
        self.application.show_help("privacy")

    def on_help(self):
        self.application.show_help()

    def on_import(self):
        self.application.show_import()

    def on_delete_data(self):
        self.application.show_delete_data()

    def on_report_error(self):
        self.application.show_report_error()

    def on_read_license(self):
        from pynicotine.gtkgui.sdlegaldialog import LicenseTextDialog  # pylint: disable=import-outside-toplevel
        LicenseTextDialog(self.application).present()

    def on_third_party(self):
        from pynicotine.gtkgui.sdlegaldialog import ThirdPartyDialog  # pylint: disable=import-outside-toplevel
        ThirdPartyDialog(self.application).present()

    @staticmethod
    def _get_experimental_rows():

        from pynicotine import sdexperimental  # pylint: disable=import-outside-toplevel
        features = sdexperimental.get_features()

        if not features:
            return []

        return [group(_("Experimental features"))] + [
            Row("switch", title, description,
                get=lambda feature_id=feature_id: sdexperimental.is_enabled(feature_id),
                set=lambda value, feature_id=feature_id: sdexperimental.set_enabled(feature_id, value))
            for feature_id, title, description in features
        ]

    def on_whats_new(self, *_args):
        from pynicotine.gtkgui.sdnews import WhatsNewDialog  # pylint: disable=import-outside-toplevel
        WhatsNewDialog(self.application).present()

    def _set_autostart(self, enabled):

        if not sdautostart.set_enabled(enabled):
            # The switch goes back to what Windows has
            idle_add(self._update_values_once)

    def _update_values_once(self):
        self.update_values()
        return False

    def _is_connected(self):
        """For what only the server can do. If you aren't connected, it says so."""

        if core.users.login_status != UserStatus.OFFLINE:
            return True

        from pynicotine.gtkgui.widgets.dialogs import MessageDialog  # pylint: disable=import-outside-toplevel

        MessageDialog(
            application=self.application, title=_("You're not connected"),
            message=_("Your password is kept by Soulseek, so you can only change it while you're connected. Connect "
                      "and try again.")
        ).present()
        return False

    def on_change_password(self):

        if not self._is_connected():
            return

        def on_response(dialog, _response_id, _data):

            password = dialog.get_entry_value()

            if password and self._is_connected():
                core.users.request_change_password(password)

        EntryDialog(
            application=self.application,
            title=_("Change Password"),
            message=_("Enter a new password for your Soulseek account:"),
            visibility=False,
            action_button_label=_("_Change"),
            callback=on_response
        ).present()

    def on_log_out(self):
        self.application.on_sign_out()

    def _keep_row_text(self, row):
        """What puts back the text it has now."""

        subtitle_label = getattr(row, "subtitle_label", None)
        text = subtitle_label.get_label() if subtitle_label is not None else ""
        return lambda: self._set_row_text(row, text)

    @staticmethod
    def _set_row_text(row, text):

        subtitle_label = getattr(row, "subtitle_label", None)

        if subtitle_label is not None:
            subtitle_label.set_label(text)
            subtitle_label.set_visible(bool(text) or row.kind != "button")

    def on_check_port(self):

        if core.port_checker is None:
            return

        if core.users.login_status == UserStatus.OFFLINE:
            # The port is only open while you're connected
            self._set_row_text(self.port_row, _("You're not connected. Connect and check it again"))
            return

        self._set_row_text(self.port_row, _("Checking…"))
        core.port_checker.check_status(sdport.get_port())  # the port it really listens on

    def on_check_port_status(self, port, is_successful):

        if is_successful is None:
            text = _("The website that checks it didn't answer. Try again in a while")
        elif is_successful:
            text = _("Yes: port %s is open") % port
        elif config.sections["server"]["upnp"]:
            # The option below is already on, and it wasn't enough
            text = _("Only some: port %s is closed. You need to open it by hand on your router") % port
        else:
            text = _("Only some: port %s is closed. Open it on your router, or try the option below") % port

        self._set_row_text(self.port_row, text)

    @staticmethod
    def _get_last_backup_text():

        from pynicotine.sddb import SouldiggerDatabase  # pylint: disable=import-outside-toplevel
        from pynicotine.sdbackup import get_backup_time  # pylint: disable=import-outside-toplevel

        if core.souldigger is None:
            return ""

        try:
            backups = SouldiggerDatabase.list_backups(core.souldigger.get_backup_folder())
            last_backup_time = get_backup_time(backups[-1]) if backups else None

        except (OSError, AttributeError):
            last_backup_time = None

        if not last_backup_time:
            return _("You haven't made one yet")

        return as_line_start(format_when(last_backup_time))

    def on_addon_button(self, _button, row):

        from pynicotine import sdaddons

        if core.addons is None:
            return

        if core.addons.get_state(row.key) != sdaddons.STATE_INSTALLED:
            core.addons.download(row.key)
            return

        from pynicotine.gtkgui.widgets.dialogs import OptionDialog

        def on_response(_dialog, response_id, _data):

            if response_id == "ok":
                core.addons.remove(row.key)

        OptionDialog(
            application=self.application,
            title=_("Uninstall %s") % row.title,
            message=_("The FLACs you download won't be checked any more. You can install it again whenever you "
                      "want."),
            buttons=[("cancel", _("_Cancel")), ("ok", _("Uninstall"))],
            callback=on_response
        ).present()

    def on_install_addon_file(self):

        from pynicotine import sdaddons
        from pynicotine.gtkgui.widgets.dialogs import MessageDialog
        from pynicotine.gtkgui.widgets.filechooser import FileChooser

        def on_selected(selected, _data):

            file_path = next(iter(selected), None)

            if not file_path or core.addons is None:
                return

            try:
                addon_id = core.addons.install_from_file(file_path)
                message = _("%s is installed.") % sdaddons.ADDONS[addon_id].name

            except sdaddons.AddonError as error:
                message = str(error)

            MessageDialog(application=self.application, title=_("Add-ons"), message=message).present()

        FileChooser(
            application=self.application,
            title=_("Install an add-on from a file"),
            callback=on_selected
        ).present()

    def on_reset_sizes(self):

        reset_all_column_widths()
        self.application.window.reset_window_size()
        self._set_row_text(
            self.reset_sizes_row, _("Done: the window and all columns are back to their original size"))

    def on_backup_now(self):

        if core.souldigger.backup_now() is None:
            text = _("It couldn't be made. Check that the folder's disk is connected and has space")
        else:
            text = self._get_last_backup_text()

        self._set_row_text(self.backup_row, text)

    def on_restore_backup(self):
        self.application.show_restore_backup()

    @staticmethod
    def on_open_logs():
        open_folder_path(_get_logs_folder())

    def on_check_updates(self):

        if core.privacy is None:
            return

        self.is_checking_updates = True
        core.privacy.updates.check(force=True)

    def on_updates_checked(self, new_version, error, _force):
        """Also the answer of the daily check, if you asked while it was on its way: a second one doesn't start."""

        if not self.is_checking_updates:
            return

        self.is_checking_updates = False

        from pynicotine.gtkgui.widgets.dialogs import MessageDialog

        if error:
            message = _("We couldn't ask GitHub. Check your connection and try again later.")
        elif new_version:
            message = _("Digsikah %s is out. It doesn't install on its own: you'll find the download page in "
                        "the bell.") % new_version[0]
        else:
            message = _("You have the latest version.")

        MessageDialog(application=self.application, title=_("Updates"), message=message).present()
