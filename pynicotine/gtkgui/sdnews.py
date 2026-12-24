# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What's new after an update, like PowerToys: once, the first time Digsikah opens after an update, a short page with
what changed. It can be turned off (Settings › General › Updates) and opened again from Settings › About.

Each entry has a number. Digsikah remembers the last one you've seen; a new install has seen them all."""

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.theme import add_css_class


def get_news():
    """[(number, [(title, text)])], the newest first. Add a new number at the top for each version."""

    return [
        # Replaces number 4 (Requests, Users and Groups under the folders), which only test versions had
        (5, [
            (_("Shared folders: one screen"),
             _("Folders, Requests and Users are at the top, as Downloads and Uploads in Transfers. Your groups are in "
               "Users, under the people who have access. What you choose shows its details on the right.")),
            (_("Social: the same, at the top"),
             _("Users, Discover and Rooms are at the top too. Users has the ones you follow and your chats in one "
               "list: pick one to talk with them, with their profile and their new folders beside the chat. The "
               "search field is on top of the list it looks in, also in Shared folders.")),
        ]),
        # Replaces number 2 (Users and Browse, together), whose sections are gone
        (3, [
            (_("Social: Users and Chat, together"),
             _("Your conversations, the rooms and the people you follow are now in one section, Social. The "
               "people you open stay under “Opened”, with Profile and Folders. Your profile, history and "
               "statistics open from your picture at the top right.")),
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
        # button in the band below, on the right. 24 px from the top as a ContentDialog: 16 of the strip to move it and
        # 8 here
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_top=8, margin_bottom=24,
                      margin_start=24, margin_end=24)
        title_label = Gtk.Label(label=_("What's new in Digsikah"), xalign=0, wrap=True)
        add_css_class(title_label, "sd-dialog-title")
        box.append(title_label)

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

        scrolled = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                      max_content_height=520, vexpand=True)

        ok_button = Gtk.Button(label=_("Got it"))
        add_css_class(ok_button, "suggested-action")
        ok_button.connect("clicked", lambda *_args: self.close())

        footer = Gtk.Box()
        add_css_class(footer, "dialog-action-box")
        add_css_class(footer, "sd-dialog-footer")
        action_area = Gtk.Box(homogeneous=True, hexpand=True, halign=Gtk.Align.END)
        add_css_class(action_area, "dialog-action-area")
        action_area.append(ok_button)
        footer.append(self.show_check)
        footer.append(action_area)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(scrolled)
        content.append(footer)
        content.sd_body_scrolled = scrolled  # never taller than the window, on a short screen (Dialog._sd_fit_body)

        super().__init__(
            application=application,
            content_box=content,
            default_button=ok_button,
            title=_("What's new in Digsikah"),
            width=548,
            resizable=False
        )

        # No title bar, as a ContentDialog: only a strip to move it, like the confirmation dialogs
        self.widget.set_titlebar(Gtk.WindowHandle(child=Gtk.Box(height_request=16)))

        for css_class in ("dialog", "messagedialog", "sd-content-dialog"):
            add_css_class(self.widget, css_class)

    @staticmethod
    def on_show_toggled(check_button):
        config.sections["souldigger"]["whats_new_enabled"] = check_button.get_active()
