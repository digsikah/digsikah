# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Bring Your Data from Nicotine+ or SoulseekQt.

Three steps: where from, what you bring, done. The other program is never touched. If you already have data, only
what's missing is added and options start unchecked."""

import time

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.filechooser import FileChooser
from pynicotine.gtkgui.widgets.filechooser import FolderChooser
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sddates import format_date
from pynicotine.sddates import format_date_ago
from pynicotine.utils import humanize


def _label(text, *css_classes, wrap=True, **kwargs):

    label = Gtk.Label(label=text, xalign=0, wrap=wrap, **kwargs)

    if wrap:
        label.set_max_width_chars(70)
        tie_label_words(label)

    for css_class in css_classes:
        add_css_class(label, css_class)

    return label


def _card(*children, css_class="sd-wizard-note"):

    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    add_css_class(card, css_class)

    for child in children:
        if not isinstance(child, Gtk.Label):
            child.set_margin_top(4)  # 8 between the text and the buttons

        card.append(child)

    return card


def last_import_text():
    """"Last time: 11/12/2026, from Nicotine+", or "" if never."""

    value = config.sections["souldigger"].get("last_import") or ""
    when, _separator, source_name = value.partition("|")

    if not when.isdigit():
        return ""

    return _("Last time: %(date)s, from %(program)s") % {
        "date": format_date(int(when)), "program": source_name}


class ImportDialog(Dialog):

    def __init__(self, application, done_callback=None):

        self.done_callback = done_callback
        self.source = None          # NicotineSource, or SoulseekQtData
        self.source_name = ""
        self.items = {}
        self.checks = {}
        self.has_data = False
        self.is_running = False
        self.running_card = None

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        # The steps: the one you are on in semibold and the main text colour, the others grey (it showed
        # "[Where from] › What you import › Done", with the brackets)
        self.steps_box = Gtk.Box(spacing=6)
        self.step_labels = []

        for index, name in enumerate((_("Where from"), _("What you import"), _("Done"))):
            if index:
                self.steps_box.append(_label("›", "dim-label", wrap=False))

            step_label = _label(name, wrap=False)
            self.step_labels.append(step_label)
            self.steps_box.append(step_label)

        content.append(self.steps_box)

        self.stack = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(self._create_source_page(), "source")
        self.items_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.stack.add_named(Gtk.ScrolledWindow(child=self.items_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                min_content_height=200), "items")
        self.done_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.stack.add_named(self.done_box, "done")
        content.append(self.stack)

        self.cancel_button = Gtk.Button(label=_("Cancel"))
        self.cancel_button.connect("clicked", lambda *_args: self.close())
        self.back_button = Gtk.Button(label=_("Back"))
        self.back_button.connect("clicked", self.on_back)
        self.bring_button = Gtk.Button(label=_("Import"))
        add_css_class(self.bring_button, "suggested-action")
        self.bring_button.connect("clicked", self.on_bring)
        self.continue_button = Gtk.Button(label=_("Continue"))
        add_css_class(self.continue_button, "suggested-action")
        self.continue_button.connect("clicked", lambda *_args: self.close())

        # The main button first and Cancel on the right, in the band at the bottom; Back apart, on the left of the band
        super().__init__(
            application=application,
            content_box=sd_content_dialog_box(
                _("Import your data"), content, (self.bring_button, self.continue_button, self.cancel_button),
                start_buttons=(self.back_button,)),
            title=_("Import your data"),
            # As tall as its text: with a height of its own, the last choice was cut with room left on the screen
            width=448
        )
        sd_content_dialog_finish(self)
        self.set_page("source")

    # Step 1: where from #

    def _create_source_page(self):

        from pynicotine.sdimport import find_nicotine

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.append(_label(_("We copy your data to Digsikah. The other program isn't touched: you can keep "
                             "using it.")))

        found = find_nicotine(config.defaults)
        nicotine_button = Gtk.Button(label=_("Next"), halign=Gtk.Align.START, sensitive=found is not None)
        nicotine_button.connect("clicked", self.on_nicotine_found, found)

        if found is not None:
            details = [_("Found on this computer"), _("user “%s”") % found.sections["server"]["login"]]

            if found.last_used:
                details.append(_("used %s") % format_date_ago(found.last_used))

            subtitle = " · ".join(details)
            add_css_class(nicotine_button, "suggested-action")
        else:
            subtitle = _("Not found on this computer. If you have it in another folder, choose it below")

        page.append(_card(_label("Nicotine+", "sd-wizard-field-title"), _label(subtitle, "dim-label", "sd-small"),
                          *([_label(found.label, "dim-label", "sd-small")] if found is not None else []),
                          nicotine_button))

        qt_button = Gtk.Button(label=_("Choose the file…"), halign=Gtk.Align.START)
        qt_button.connect("clicked", self.on_choose_soulseekqt)
        page.append(_card(
            _label("SoulseekQt", "sd-wizard-field-title"),
            _label(_("First export your data there: in SoulseekQt, Options › Extras › Export Client Configuration "
                     "Data. Then choose the file it saved here."), "dim-label", "sd-small"),
            qt_button))

        other_buttons = Gtk.Box(spacing=8)
        folder_button = Gtk.Button(label=_("Choose a folder…"))
        folder_button.connect("clicked", self.on_choose_folder)
        backup_button = Gtk.Button(label=_("Choose a backup…"))
        backup_button.connect("clicked", self.on_choose_backup)
        other_buttons.append(folder_button)
        other_buttons.append(backup_button)
        page.append(_card(
            _label(_("Another folder or a backup"), "sd-wizard-field-title"),
            _label(_("Nicotine+ portable, a folder from another computer or a backup of its settings "
                     "(.tar.bz2)"), "dim-label", "sd-small"),
            other_buttons))

        self.source_error_label = _label("", "error", visible=False)
        page.append(self.source_error_label)
        return page

    def show_source_error(self, text):
        self.source_error_label.set_label(text)
        self.source_error_label.set_visible(True)

    def on_nicotine_found(self, _button, source):
        self.load_nicotine(source)

    def on_choose_folder(self, *_args):
        FolderChooser(application=self.application, title=_("Nicotine+ folder"),
                      callback=self.on_folder_selected).present()

    def on_folder_selected(self, selected, _data):

        from pynicotine.sdimport import load_nicotine_folder

        source = load_nicotine_folder(selected[0], config.defaults)

        if source is None:
            self.show_source_error(_("There are no Nicotine+ settings in this folder. Choose the folder that has a "
                                     "“config” folder inside."))
            return

        self.load_nicotine(source)

    def on_choose_backup(self, *_args):
        FileChooser(application=self.application, title=_("Nicotine+ backup"),
                    callback=self.on_backup_selected).present()

    def on_backup_selected(self, selected, _data):

        from pynicotine.sdimport import load_nicotine_backup

        source = load_nicotine_backup(selected[0], config.defaults)

        if source is None:
            self.show_source_error(_("We couldn't read this backup. Choose a .tar.bz2 file made with Nicotine+ "
                                     "(File › Back Up Config)."))
            return

        self.load_nicotine(source)

    def on_choose_soulseekqt(self, *_args):
        FileChooser(application=self.application, title=_("SoulseekQt file"),
                    callback=self.on_soulseekqt_selected).present()

    def on_soulseekqt_selected(self, selected, _data):

        from pynicotine.sdimport import load_soulseekqt

        try:
            data = load_soulseekqt(selected[0])

        except (OSError, ValueError):
            self.show_source_error(_("This file isn't from SoulseekQt, or it's damaged. Nothing was imported. In "
                                     "SoulseekQt, go to Options › Extras › Export Client Configuration Data, save it "
                                     "again and choose the file you just saved."))
            return

        self.source = data
        self.source_name = "SoulseekQt"
        self.source_error_label.set_visible(False)
        self.show_items()

    def load_nicotine(self, source):
        self.source = source
        self.source_name = "Nicotine+"
        self.source_error_label.set_visible(False)
        self.show_items()

    # Step 2: what you bring #

    def _item_texts(self, key, item):  # pylint: disable=too-many-return-statements
        """(title, explanation, amount) of each row."""

        if key == "account":
            return (_("Your account"), _("Username and password. You won't need to type them again"), item.detail)

        if key == "following":
            return (_("People you follow"), _("They go to Social › Users, with your private notes and alerts for when "
                                              "they come online"), str(item.total))

        if key == "groups":
            return (_("Special lists"), _("“Trusted” and “Prioritized” become groups with the same name"),
                    humanize(item.total))

        if key == "bans":
            return (_("Banned and ignored"), _("Banned forever. Banned = “They can't download anything from me”; "
                                               "ignored = “I don't want to see their messages”"), str(item.total))

        if key == "ignored":
            return (_("Ignored"), _("Banned forever with “I don't want to see their messages”"), str(item.total))

        if key == "unshared":
            return (_("People you don't share with"), _("Banned forever with “They can't download anything from me”"),
                    str(item.total))

        if key == "shares":
            text = _("Folders that were only for your buddies stay hidden, with access for the “Friends” group, as "
                     "before")

            if item.missing:
                text += "\n" + _("%s doesn't exist on this computer, so it stays out. When you find it, share "
                                 "it in My Shares") % ", ".join(item.missing)

            return (_("Folders you share"), text, str(item.total))

        if key == "download_folders":
            return (_("Where you download"), _("Downloads, half-finished downloads and received files: %s")
                    % item.detail, str(item.total))

        if key == "downloads":
            return (_("Pending downloads"), _("They go back to the queue. If you also import “Where you download”, "
                                              "unfinished ones continue where they left off"),
                    str(item.total))

        if key == "wishes":
            return (_("Wishes"), _("They go to Wishes as “Pending”, with “Download automatically” off"),
                    str(item.total))

        if key == "rooms":
            return (_("Chat rooms"), _("The rooms you join automatically"), str(item.total))

        if key == "profile":
            return (_("Profile and interests"), _("The text, the picture and what you like or dislike"), "")

        return (_("Options"), _("Speed limits, port, queue… Those that don't exist in Digsikah are left out"),
                str(item.total))

    def show_items(self):

        from pynicotine.sdimport import NicotineSource
        from pynicotine.sdimport import summarize_nicotine
        from pynicotine.sdimport import summarize_soulseekqt

        db = core.souldigger.db
        self.has_data = bool(config.sections["server"]["login"] or db.get_following())

        if isinstance(self.source, NicotineSource):
            self.items = summarize_nicotine(db, self.source, config.defaults)
        else:
            self.items = summarize_soulseekqt(db, self.source)

        if self.has_data and config.sections["server"]["login"]:
            # Your account stays the one you have
            self.items.pop("account", None)

        while child := self.items_box.get_first_child():
            self.items_box.remove(child)

        self.checks.clear()
        self.items_box.append(_label(_("What you import from %s") % self.source_name, "sd-wizard-field-title"))

        if self.has_data:
            self.items_box.append(_card(_label(
                _("You already have data in Digsikah. We only add what's missing: nothing is deleted and what "
                  "you have doesn't change."))))
        else:
            self.items_box.append(_label(_("We can import all this. Uncheck what you don't want.")))

        self.running_card = _card(
            _label(_("Close Nicotine+ first"), "sd-wizard-field-title"),
            _label(_("Nicotine+ is open. Close it before you continue: this way it saves its latest data and you "
                     "won't disconnect each other (Soulseek only lets you in once with the same username).")))
        check_again_button = Gtk.Button(label=_("Check again"), halign=Gtk.Align.START, margin_top=4)
        check_again_button.connect("clicked", lambda *_args: self.update_running())
        self.running_card.append(check_again_button)
        self.items_box.append(self.running_card)

        if not self.items:
            self.items_box.append(_label(_("There's nothing to import."), "dim-label"))

        for key, item in self.items.items():
            title, explanation, amount = self._item_texts(key, item)

            merges = key in {"following", "bans", "ignored", "unshared", "wishes"}

            if self.has_data and merges and item.new != item.total:
                amount = _("%(total)s · %(new)s new") % {"total": item.total, "new": item.new}

            # With data, options and folders you already chose start unchecked
            active = not (self.has_data and key in {"options", "download_folders"})
            check = Gtk.CheckButton(active=active, valign=Gtk.Align.START)
            check.connect("toggled", self.update_bring_button)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
            text.append(_label(title))
            text.append(_label(explanation, "dim-label", "sd-small"))
            row = Gtk.Box(spacing=8)
            row.append(check)
            row.append(text)
            row.append(_label(amount, "dim-label", wrap=False, valign=Gtk.Align.START))
            self.items_box.append(row)
            self.checks[key] = check

        if self.source_name == "SoulseekQt":
            self.items_box.append(_label(
                _("SoulseekQt doesn't put your folders, account or options in this file: you choose them in "
                  "Settings. Chats and user groups can't be read yet."), "dim-label"))

        self.set_page("items")
        self.update_running()

    def update_running(self):

        from pynicotine.sdimport import is_nicotine_running

        self.is_running = self.source_name == "Nicotine+" and is_nicotine_running()
        self.running_card.set_visible(self.is_running)
        self.update_bring_button()

    def get_chosen(self):
        return {key for key, check in self.checks.items() if check.get_active()}

    def update_bring_button(self, *_args):

        num_chosen = len(self.get_chosen())
        label = _("Add (%s)") if self.has_data else _("Import (%s)")
        self.bring_button.set_label(label % num_chosen)
        self.bring_button.set_sensitive(bool(num_chosen) and not self.is_running)

    def on_back(self, *_args):
        self.set_page("source")

    # Step 3: done #

    def on_bring(self, *_args):

        from pynicotine.sdimport import NicotineSource
        from pynicotine.sdimport import bring_nicotine
        from pynicotine.sdimport import import_soulseekqt

        keys = self.get_chosen()
        db = core.souldigger.db
        done = {}

        try:
            if isinstance(self.source, NicotineSource):
                result, done = bring_nicotine(db, config.sections, config.defaults, self.source, keys,
                                              downloads=core.downloads)
            else:
                result = import_soulseekqt(db, self.source, keys)
                config.sections["souldigger"]["last_import"] = f"{int(time.time())}|SoulseekQt"

        except Exception as error:  # pylint: disable=broad-except
            self.show_source_error(_("Nothing was imported, because something failed: %s") % error)
            self.set_page("source")
            return

        config.write_configuration()

        if done.get("shares"):
            core.shares.rescan_shares()

        self.show_done(result, done)

        if self.done_callback is not None:
            self.done_callback()

    def show_done(self, result, done):

        while child := self.done_box.get_first_child():
            self.done_box.remove(child)

        self.done_box.append(_label(_("Done!"), "sd-wizard-field-title"))
        self.done_box.append(_label(_("Digsikah now has what you used in %s.") % self.source_name))

        lines = []

        if done.get("account"):
            lines.append(_("Your account"))

        for amount, text in (
            (result.following, ngettext("%s person you follow", "%s people you follow", result.following)),
            (result.bans, ngettext("%s ban", "%s bans", result.bans)),
            (len(result.groups), ngettext("%s group", "%s groups", len(result.groups))),
            (result.wishes, ngettext("%s wish", "%s wishes", result.wishes)),
            (done.get("shares", 0), ngettext("%s folder you share", "%s folders you share", done.get("shares", 0))),
            (done.get("downloads", 0),
             ngettext("%s download in the queue", "%s downloads in the queue", done.get("downloads", 0))),
            (done.get("rooms", 0), ngettext("%s chat room", "%s chat rooms", done.get("rooms", 0))),
            (done.get("options", 0), ngettext("%s option", "%s options", done.get("options", 0)))
        ):
            if amount:
                lines.append(text % humanize(amount))

        if result.skipped:
            lines.append(_("%s things you already had, left as they were") % humanize(result.skipped))

        self.done_box.append(_label("\n".join(lines) or _("Nothing new: you already had everything.")))

        missing = self.items.get("shares").missing if "shares" in self.items and done.get("shares") else []

        if missing:
            self.done_box.append(_card(
                _label(_("Something to check:"), "sd-wizard-field-title"),
                _label(_("%s doesn't exist on this computer, so we didn't share it. If it's on a disk that isn't "
                         "connected, connect it and share it in My Shares.") % ", ".join(missing))))

        if self.source_name == "Nicotine+":
            self.done_box.append(_label(
                _("Nicotine+ stays as it was. Remember: don't use it at the same time with the same username, "
                  "because Soulseek would keep disconnecting one or the other."), "dim-label"))

        self.set_page("done")

    def set_page(self, page_name):

        self.stack.set_visible_child_name(page_name)
        step = {"source": 1, "items": 2, "done": 3}[page_name]
        for index, step_label in enumerate(self.step_labels, start=1):
            is_current = (index == step)
            (add_css_class if is_current else remove_css_class)(step_label, "sd-strong")
            (add_css_class if is_current else remove_css_class)(step_label, "sd-t00")
            (remove_css_class if is_current else add_css_class)(step_label, "dim-label")

        self.cancel_button.set_visible(page_name != "done")
        self.back_button.set_visible(page_name == "items")
        self.bring_button.set_visible(page_name == "items")
        self.continue_button.set_visible(page_name == "done")
