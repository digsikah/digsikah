# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What's new after an update, like PowerToys: once, the first time Digsikah opens after an update, a short page with
what changed. It can be turned off (Settings › General › Updates) and opened again from Settings › About.

Each entry has a number. Digsikah remembers the last one you've seen; a new install has seen them all."""

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.theme import add_css_class


def get_news():
    """[(number, [(title, text)])], the newest first. Add a new number at the top for each version."""

    return [
        (9, [
            (_("The player, in a window"),
             _("Click the cover in the bar at the bottom to see it large, with what comes next, shuffle and an "
               "equalizer. The music goes on when you close it. Turn the player on in Settings › General.")),
            (_("Covers for the albums without one"),
             _("Open an album without a cover in “Your collection” and click “Search for the cover”. Digsikah asks you "
               "if it's the right one, and can put it inside the songs too: phones and cars show it.")),
            (_("Tags without junk"),
             _("Right-click your songs in Downloads or in Shared folders and choose “Clean the tags…” to remove ads, "
               "web addresses and who encoded them. You see what goes first, and you can put it back. To do it with "
               "everything you download, turn it on in Settings › Downloads.")),
        ]),
        # Replaces number 5 (Shared folders in one screen), which had the requests beside the folders
        (8, [
            (_("Shared folders: each folder with its cover"),
             _("The pane on the right is now about what you're looking at: its cover, what's inside and who can "
               "download it. Who asks you for access, who has it and your groups are in “With a lock”, over your "
               "folders, with a number when someone is waiting for your answer. The field at the top looks in "
               "everything you share, songs too.")),
            (_("Users: albums and folders in one place"),
             _("Whoever you open, also from a download, shows in Social › Users with the album you're getting first. "
               "Choose “Folders” over their albums to see everything they share, without going to another page.")),
        ]),
        (7, [
            (_("Discover, inside your music"),
             _("Open an album in “Your collection” and click its artist: you'll see all you have by them, and the "
               "albums you don't have. Click one to search for it. Discover is no longer a page of its own, and to "
               "find users with your tastes there's “Users like you”, in Social › Users.")),
        ]),
        (6, [
            (_("Social: Chat and Users"),
             _("Chat has your conversations and the rooms, and opens where you left it. Users has the ones you "
               "follow, with their new albums first.")),
            (_("New messages stay in sight"),
             _("The number on Social also counts messages from people you don't know, and is still there after you "
               "close Digsikah and open it again.")),
        ]),
        # Replaces number 2 (Users and Browse, together), whose sections are gone
        (3, [
            (_("Social: Users and Chat, together"),
             _("Your conversations, the rooms and the people you follow are now in one section, Social. Your "
               "profile, history and statistics open from your picture at the top right.")),
        ]),
        (1, [
            (_("Small player"),
             _("Listen to what you download without leaving Digsikah. Turn it on in Settings › General.")),
            (_("Sounds"),
             _("Choose discreet (your Windows sound), retro or none, in Settings › Notifications.")),
            (_("Drag and drop"),
             _("Drag a folder from File Explorer to Shared folders to share it, or search results to Transfers "
               "to download them.")),
            (_("Tidy names and covers"),
             _("Digsikah can give tidy names to what you download, from its tags, and add the cover of an album "
               "if it's missing. Both are off: see Settings › Downloads.")),
            (_("Lists of offline users"),
             _("A person's Folders show the last list you saw while they're offline, for 30 days.")),
            (_("Small details"),
             _("Copying says “Copied”, and a chat shows an arrow to go back to the newest messages, with “@” if "
               "someone mentions you."))
        ])
    ]


def get_latest_number():
    return get_news()[0][0]


def is_enabled():
    return bool(config.sections["souldigger"].get("whats_new_enabled", True))


def get_unseen():
    """The entries you haven't seen yet, or [] (also on a new install, which has seen them all)."""

    seen = config.sections["souldigger"].get("whats_new_seen", 0)
    is_new_install = not config.sections["server"]["login"]

    if is_new_install:
        mark_seen()
        return []

    return [items for number, items in get_news() if number > seen]


def mark_seen():
    config.sections["souldigger"]["whats_new_seen"] = get_latest_number()


def show_if_updated(application):
    """At startup: the page, if there's something new and it isn't turned off."""

    unseen = get_unseen()

    if not unseen or not is_enabled():
        mark_seen()
        return

    WhatsNewDialog(application, [item for items in unseen for item in items]).present()
    mark_seen()
    config.write_configuration()  # Seen even if Digsikah doesn't close normally


class WhatsNewDialog(Dialog):

    def __init__(self, application, items=None):

        if items is None:
            items = [item for _number, entry_items in get_news() for item in entry_items]

        # Windows 11 ContentDialog, like the other dialogs: title and text on the left, with room around them, and the
        # button in the band below, on the right
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        for title, text in items:
            item_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            title_label = Gtk.Label(label=title, xalign=0, wrap=True, max_width_chars=60)
            add_css_class(title_label, "sd-wizard-field-title")
            text_label = Gtk.Label(label=text, xalign=0, wrap=True)
            add_css_class(text_label, "dim-label")
            item_box.append(title_label)
            item_box.append(readable_text(text_label))
            box.append(item_box)

        # In the band below, so it stays in sight however long the list is
        self.show_check = Gtk.CheckButton(label=_("Show what's new after an update"), active=is_enabled(),
                                          valign=Gtk.Align.CENTER)
        self.show_check.connect("toggled", self.on_show_toggled)

        ok_button = Gtk.Button(label=_("Got it"))
        add_css_class(ok_button, "suggested-action")
        ok_button.connect("clicked", lambda *_args: self.close())

        content = sd_content_dialog_box(
            _("What's new in Digsikah"), box, (ok_button,), start_buttons=(self.show_check,), is_reading=True)
        content.sd_body_scrolled.set_max_content_height(480)

        super().__init__(
            application=application,
            content_box=content,
            default_button=ok_button,
            title=_("What's new in Digsikah"),
            width=548,
            resizable=False
        )
        sd_content_dialog_finish(self, is_reading=True)

    @staticmethod
    def on_show_toggled(check_button):
        config.sections["souldigger"]["whats_new_enabled"] = check_button.get_active()
