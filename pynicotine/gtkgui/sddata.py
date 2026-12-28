# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Delete My Data and Report an Error."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdclamp import form_field
from pynicotine.gtkgui.widgets.sdcopy import copy_with_button
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.sdkeyboard import label_control
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import human_size
from pynicotine.utils import open_uri


def _label(text, *css_classes, wrap=True, **kwargs):

    label = Gtk.Label(label=text, xalign=0, wrap=wrap, **kwargs)

    if wrap:
        label.set_max_width_chars(70)
        tie_label_words(label)

    for css_class in css_classes:
        add_css_class(label, css_class)

    return label


class DeleteDataDialog(Dialog):

    def __init__(self, application):

        from pynicotine.sdprivacy import get_data_items

        self.checks = {}
        self.items = {}
        titles = {
            "config": (_("Settings and database"),
                       _("Groups, permissions, requests, notes, bans, wishes, history and all the options")),
            "backups": (_("Backups"), ""),
            "logs": (_("Saved chats and logs"), ""),
            "incomplete": (_("Half-downloaded files"),
                           _("If you delete them, pending downloads will start from scratch"))
        }

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(_label(_("Choose what you want to remove from this computer. It can't be undone.")))

        for item_id, paths, size, checked in get_data_items():
            title, subtitle = titles[item_id]
            details = [subtitle] if subtitle else []
            details.append(human_size(size) if paths else _("Nothing here") + " · " + human_size(size))

            check = Gtk.CheckButton(active=checked and bool(paths), sensitive=bool(paths), valign=Gtk.Align.START)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
            text.append(_label(title))
            details_label = _label(" · ".join(details), "dim-label", "sd-small")
            details_label.set_margin_top(4)
            text.append(details_label)

            # Each folder on a line of its own, cut in the middle if it doesn't fit (the whole path in the tooltip):
            # a long path wrapped badly, with a line that ended in "C:"
            for path in paths:
                text.append(full_text_when_cut(_label(
                    path, "dim-label", "sd-small", wrap=False, ellipsize=Pango.EllipsizeMode.MIDDLE, width_chars=20,
                    max_width_chars=60)))
            row = Gtk.Box(spacing=8)
            row.append(check)
            row.append(text)
            box.append(row)

            self.checks[item_id] = check
            self.items[item_id] = paths

        note = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add_css_class(note, "sd-wizard-note")
        note.append(_label(_("Your music is never touched. Finished downloads and the folders you share stay "
                             "where they are.")))
        box.append(note)
        box.append(_label(_("Your Soulseek account isn't deleted: it belongs to the Soulseek server and Digsikah "
                            "can't remove it. Afterwards, Digsikah closes. If you open it again, it starts from "
                            "scratch, with the setup assistant."), "dim-label"))

        delete_button = Gtk.Button(label=_("Delete and close"))
        add_css_class(delete_button, "destructive-action")
        delete_button.connect("clicked", self.on_delete)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())

        # The main button first, Cancel on the right, in the band at the bottom
        super().__init__(
            application=application,
            content_box=sd_content_dialog_box(_("Delete my data"), box, (delete_button, cancel_button)),
            default_button=cancel_button,
            title=_("Delete my data"),
            width=400,
            resizable=False
        )
        sd_content_dialog_finish(self)

    def on_delete(self, *_args):

        from pynicotine.sdprivacy import delete_data

        paths = []

        for item_id, check in self.checks.items():
            if check.get_active():
                paths += self.items[item_id]

        if not paths:
            self.close()
            return

        delete_data(paths)

        # Don't save the settings again on the way out
        config.config_loaded = False
        self.close()
        core.quit()


class ReportErrorDialog(Dialog):

    def __init__(self, application, extra=None):

        self.extra = extra

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        question = _label(_("What happened?"), "sd-dialog-label")
        box.append(question)

        self.description_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False,
                                             top_margin=8, bottom_margin=8, left_margin=8, right_margin=8)
        add_css_class(self.description_view, "sd-report-text")
        description_scrolled = Gtk.ScrolledWindow(child=self.description_view, min_content_height=96,
                                                  hscrollbar_policy=Gtk.PolicyType.NEVER)
        add_css_class(description_scrolled, "sd-report-field")
        box.append(form_field(description_scrolled))
        self.description_view.update_property([Gtk.AccessibleProperty.LABEL], [question.get_label()])
        self.description_view.get_buffer().connect("changed", self.update_preview)

        log_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=4, margin_bottom=4)
        add_css_class(log_card, "sd-wizard-note")
        log_row = Gtk.Box(spacing=12)
        log_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        log_title = _label(_("Add the log"))
        log_explanation = _label(_("The last lines of what the program did. Never chats or messages."),
                                 "dim-label", "sd-small")
        log_text.append(log_title)
        log_text.append(log_explanation)
        self.log_switch = Gtk.Switch(active=True, valign=Gtk.Align.CENTER)
        self.log_switch.connect("notify::active", self.update_preview)
        label_control(self.log_switch, log_title, log_explanation)
        log_row.append(log_text)
        log_row.append(self.log_switch)
        log_card.append(log_row)

        self.preview_view = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                         top_margin=8, bottom_margin=8, left_margin=8, right_margin=8)
        preview_scrolled = Gtk.ScrolledWindow(child=self.preview_view, min_content_height=140,
                                              hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.preview_expander = Gtk.Expander(label=_("See what will be sent"), child=preview_scrolled)
        log_card.append(self.preview_expander)
        # Say what it does, not more. It only knows the names the program knows
        log_card.append(_label(_("We've replaced the usernames and rooms we know with [you], [user-1], [room-1]… "
                                 "and removed IP addresses, folder and file names, and your Windows username. Read it "
                                 "before sending: a name we don't know may remain, and you can still edit it on "
                                 "GitHub."), "dim-label", "sd-small"))
        box.append(log_card)

        box.append(_label(_("Nothing is sent automatically. We copy the report and open GitHub in your browser so "
                            "you can post it (you need a GitHub account). If you don't have one, copy it and send it "
                            "however you like."), "dim-label"))

        open_button = Gtk.Button(label=_("Copy and open GitHub"))
        add_css_class(open_button, "suggested-action")
        open_button.connect("clicked", self.on_copy_and_open)
        copy_button = Gtk.Button(label=_("Copy"))
        copy_button.connect("clicked", self.on_copy)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())

        super().__init__(
            application=application,
            content_box=sd_content_dialog_box(
                _("Report an error"), box, (open_button, copy_button, cancel_button), even_buttons=False),
            default_button=open_button,
            show_callback=self.on_show,
            title=_("Report an error"),
            width=448,
            resizable=False
        )
        sd_content_dialog_finish(self)

    def on_show(self, *_args):
        self.description_view.grab_focus()
        self.update_preview()

    def get_report(self):

        from pynicotine.sdprivacy import build_report
        from pynicotine.sdprivacy import get_known_rooms
        from pynicotine.sdprivacy import get_known_usernames

        text_buffer = self.description_view.get_buffer()
        description = text_buffer.get_text(text_buffer.get_start_iter(), text_buffer.get_end_iter(), True)
        log_lines = None

        if self.log_switch.get_active() and core.privacy is not None:
            log_lines = core.privacy.error_log.get_last_lines()

        return build_report(description, log_lines, own_username=config.sections["server"]["login"],
                            usernames=get_known_usernames(), extra=self.extra, rooms=get_known_rooms())

    def update_preview(self, *_args):
        self.preview_view.get_buffer().set_text(self.get_report())

    def on_copy(self, button, *_args):
        # ✓ Copied on the button for a moment
        copy_with_button(button, self.get_report())

    def on_copy_and_open(self, button, *_args):

        from pynicotine.sdprivacy import ISSUES_URL

        self.on_copy(button)
        open_uri(ISSUES_URL)
