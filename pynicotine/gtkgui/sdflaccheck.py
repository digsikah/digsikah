# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Check the FLACs: the item in the right-click menus of Downloads and Shared folders, what it says when it ends, and
the line of the details pane of Shared folders. Only with the FLAC Detective add-on."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.widgets.sdnote import CHECK_ICON
from pynicotine.gtkgui.widgets.sdnote import ERROR_TIME
from pynicotine.gtkgui.widgets.sdnote import INFO_ICON
from pynicotine.gtkgui.widgets.sdnote import LONG_TIME
from pynicotine.gtkgui.widgets.sdnote import Note
from pynicotine.sdcheck import CHECK_BROKEN
from pynicotine.sdcheck import CHECK_NOT_CHECKED
from pynicotine.sdcheck import CHECK_OK
from pynicotine.sdcheck import CHECK_SUSPECT
from pynicotine.sdcheck import CHECK_UNCLEAR
from pynicotine.sdcheck import can_check_flacs
from pynicotine.sdcheck import is_flac
from pynicotine.utils import humanize

WARNING_ICON = "dialog-warning-symbolic"
PROBLEM_ICON = "sd-error-circle-symbolic"
UNCLEAR_ICON = "sd-question-symbolic"


def install():
    events.connect("souldigger-check-finished", show_finished_note)


def get_menu_label(results, is_waiting):
    """What the item does with the chosen FLACs, or None without FLACs or without the add-on. results: one for each
    FLAC, None if it hasn't been checked."""

    if is_waiting:
        return _("Stop checking")

    if not results or not can_check_flacs():
        return None

    if all(result not in {None, CHECK_NOT_CHECKED} for result in results):
        return _("Check the FLACs again")

    return _("Check the FLACs")


def choose_files(files, results):
    """Those that haven't been checked or, if they all have, all of them."""

    unchecked = [file for file, result in zip(files, results) if result in {None, CHECK_NOT_CHECKED}]
    return unchecked or files


def get_ok_tooltip():
    return _("Checked: no sign that it comes from an MP3. If the MP3 was a good one (256 or 320 kbps), it "
             "doesn't always show.")


def get_unclear_tooltip():
    return _("Checked, without a clear answer: it may come from an MP3, or be a real FLAC.")


def get_checked_mark(results):
    """(icon, what a screen reader says, tooltip) of the FLACs that have been checked: ✓ when they're all fine, ? when
    some have no clear answer. None with one left to check or with a problem, which has its own mark."""

    if not results or any(result not in {CHECK_OK, CHECK_UNCLEAR} for result in results):
        return None

    if CHECK_UNCLEAR not in results:
        return CHECK_ICON, _("Checked"), get_ok_tooltip()

    return (UNCLEAR_ICON, _("Checked, without a clear answer"),
            get_unclear_tooltip() if len(results) == 1 else get_finished_text(results))


def get_problem_text(problem, num_files):
    """"2 suspicious FLACs", for several files together."""

    text = (ngettext("%(num)s suspicious FLAC", "%(num)s suspicious FLACs", num_files) if problem == CHECK_SUSPECT
            else ngettext("%(num)s broken file", "%(num)s broken files", num_files))
    return text % {"num": humanize(num_files)}


def get_finished_text(results):
    """"21 FLACs checked · 2 suspicious FLACs"."""

    num_checked = len(results) - results.count(CHECK_NOT_CHECKED)
    parts = []

    if num_checked:
        parts.append(ngettext("%(num)s FLAC checked", "%(num)s FLACs checked", num_checked)
                     % {"num": humanize(num_checked)})

    if results.count(CHECK_OK) == len(results):
        parts.append(_("no sign of an MP3"))

    parts += [get_problem_text(problem, results.count(problem)) for problem in (CHECK_BROKEN, CHECK_SUSPECT)
              if problem in results]

    for result, text in ((CHECK_UNCLEAR, _("%(num)s without a clear answer")),
                         (CHECK_NOT_CHECKED, _("%(num)s couldn't be checked"))):
        if result in results:
            parts.append(text % {"num": humanize(results.count(result))})

    return " · ".join(parts)


def show_finished_note(results):

    if Note.current is None:
        return

    is_fine = results.count(CHECK_OK) == len(results)
    Note.current.show(get_finished_text(results), CHECK_ICON if is_fine else INFO_ICON,
                      show_time=LONG_TIME if is_fine else ERROR_TIME)


def get_problem_icon(file_path):
    """(icon, CSS class, text) of a file that has a problem, or None. What is fine says nothing in a list."""

    if core.filechecker is None or not is_flac(file_path):
        return None

    result = core.filechecker.get_file_result(file_path)

    if result == CHECK_SUSPECT:
        return WARNING_ICON, "sd-warn", _("Suspicious FLAC")

    if result == CHECK_BROKEN:
        return PROBLEM_ICON, "sd-red", _("Broken file")

    return None


class CheckLine(Gtk.Box):
    """What the check said of the chosen songs, in the details pane. It changes by itself while they're checked."""

    __gtype_name__ = "SdCheckLine"

    def __init__(self, song_paths):

        super().__init__(spacing=6, margin_top=2, visible=False)
        self.flac_paths = [path for path in song_paths if is_flac(path)]
        self.icon = Gtk.Image(valign=Gtk.Align.CENTER)
        self.label = Gtk.Label(ellipsize=Pango.EllipsizeMode.END)  # a long text never makes the pane wider
        self.append(self.icon)
        self.append(self.label)
        self.update()

    def _describe(self):
        """(icon, CSS class, text, tooltip), or None with nothing to say."""

        paths = self.flac_paths

        if not paths or core.filechecker is None:
            return None

        num_waiting = sum(core.filechecker.is_waiting(path) for path in paths)

        if num_waiting:
            if len(paths) == 1:
                return None, "sd-t2", _("Checking…"), None

            return (None, "sd-t2", _("%(finished)s of %(total)s checked") % {
                "finished": humanize(len(paths) - num_waiting), "total": humanize(len(paths))}, None)

        results = [core.filechecker.get_file_result(path) for path in paths]

        for problem, icon_name, css_class, text in (
            (CHECK_BROKEN, PROBLEM_ICON, "sd-red", _("Broken file")),
            (CHECK_SUSPECT, WARNING_ICON, "sd-warn", _("Suspicious FLAC"))
        ):
            if problem in results:
                return (icon_name, css_class,
                        text if len(paths) == 1 else get_problem_text(problem, results.count(problem)), None)

        mark = get_checked_mark(results)

        if mark is None:
            return None

        icon_name, text, tooltip = mark

        if icon_name == UNCLEAR_ICON and len(results) > 1:
            text = _("%(num)s of %(total)s without a clear answer") % {
                "num": humanize(results.count(CHECK_UNCLEAR)), "total": humanize(len(results))}

        return icon_name, "sd-t2", text, tooltip

    def update(self):

        description = self._describe()
        self.set_visible(description is not None)

        if description is None:
            return

        icon_name, css_class, text, tooltip = description
        self.set_css_classes([css_class])
        self.icon.set_visible(icon_name is not None)
        self.icon.set_from_icon_name(icon_name)
        # As in Downloads: what is fine or unclear is smaller than a problem
        self.icon.set_pixel_size(12 if icon_name in {CHECK_ICON, UNCLEAR_ICON} else 16)
        self.label.set_text(text)
        self.set_tooltip_text(tooltip)
