# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What's new after an update (D-448), as PowerToys: once, the first time Souldigger opens after an update, a
short page with what changed. It can be turned off (Settings › General › Updates) and opened again from
Settings › About.

Each entry has a number. Souldigger remembers the last one you've seen; a new install has seen them all."""

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.theme import add_css_class


def get_news():
    """[(number, [(title, text)])], the newest first. Add a new number at the top for each version."""

    return [
        (1, [
            (_("Small player"),
             _("Listen to what you download without leaving Souldigger. Turn it on in Settings › General.")),
            (_("Sounds"),
             _("Choose discreet (your Windows sound), retro or none, in Settings › Notifications.")),
            (_("Drag and drop"),
             _("Drag a folder from File Explorer to Shared folders to share it, or search results to Transfers "
               "to download them.")),
            (_("Tidy names and covers"),
             _("Souldigger can give tidy names to what you download, from its tags, and add the cover of an album "
               "if it's missing. Both are off: see Settings › Downloads.")),
            (_("Lists of offline users"),
             _("Browse shows the last list you saw of a user who's offline, for 30 days.")),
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
    config.write_configuration()  # Seen even if Souldigger doesn't close normally


class WhatsNewDialog(Dialog):

    def __init__(self, application, items=None):

        if items is None:
            items = [item for _number, entry_items in get_news() for item in entry_items]

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=8, margin_bottom=24,
                      margin_start=24, margin_end=24)

        for title, text in items:
            item_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title_label = Gtk.Label(label=title, xalign=0, wrap=True, max_width_chars=60)
            add_css_class(title_label, "sd-wizard-field-title")
            text_label = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=60)
            add_css_class(text_label, "dim-label")
            item_box.append(title_label)
            item_box.append(text_label)
            box.append(item_box)

        self.show_check = Gtk.CheckButton(label=_("Show what's new after an update"), active=is_enabled(),
                                          margin_top=8)
        self.show_check.connect("toggled", self.on_show_toggled)
        box.append(self.show_check)

        scrolled = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                      max_content_height=520)

        ok_button = Gtk.Button(label=_("Got it"))
        add_css_class(ok_button, "suggested-action")
        ok_button.connect("clicked", lambda *_args: self.close())

        super().__init__(
            application=application,
            content_box=scrolled,
            buttons_end=(ok_button,),
            default_button=ok_button,
            title=_("What's new in Souldigger"),
            width=560,
            resizable=False
        )

    @staticmethod
    def on_show_toggled(check_button):
        config.sections["souldigger"]["whats_new_enabled"] = check_button.get_active()
