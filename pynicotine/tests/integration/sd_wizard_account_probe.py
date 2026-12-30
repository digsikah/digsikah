# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah for the first time and goes through the first step of the assistant with every answer of the
server. Nothing is sent: the answers are the events of the network thread. Writes what was seen as JSON. Run by
test_sd_wizard_account.py; also useful by hand: python3 sd_wizard_account_probe.py out.json [args]."""

import json
import os
import sys


def main():

    # pylint: disable=import-outside-toplevel,protected-access

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib
    from pynicotine.gtkgui import mainwindow

    results = {"errors": [], "connections": 0}
    original_init = mainwindow.MainWindow.__init__

    def steps(window):

        from pynicotine.config import config
        from pynicotine.core import core
        from pynicotine.events import events
        from pynicotine.slskmessages import LoginRejectReason
        from pynicotine.slskmessages import ServerDisconnect
        from pynicotine.slskmessages import UserStatus

        class Login:
            success = False
            rejection_reason = None
            rejection_detail = None

        def connect(_core):
            results["connections"] += 1

        type(core).connect = connect
        window.application.on_fast_configure()
        yield
        wizard = window.application.fast_configure

        def see(name):
            results[name] = {
                "step": wizard.step, "checking": wizard._account_timer_id is not None,
                "can go on": wizard.next_button.get_sensitive(), "error": wizard.account_error_label.get_visible(),
                "note": not wizard.footer_label.has_css_class("dim-label"), "connections": results["connections"]}

        def answer(reason):

            msg = Login()
            msg.rejection_reason = reason
            events.emit("server-login", msg)

        wizard.username_entry.set_text("someone")
        wizard.password_entry.set_text("x")
        wizard.on_next()
        see("asked")
        results["saved"] = config.sections["server"]["login"]
        wizard.on_next()
        see("asked twice")
        yield

        answer(LoginRejectReason.INVALID_PASSWORD)
        events.emit("server-disconnect", ServerDisconnect())
        see("wrong password")
        yield

        wizard.on_next()
        answer(LoginRejectReason.INVALID_USERNAME)
        see("wrong username")
        yield

        wizard.on_next()
        events.emit("server-connect-failed")
        see("no connection")
        yield

        # The connection comes back while choosing the folders, and the account was wrong
        answer(LoginRejectReason.INVALID_PASSWORD)
        see("wrong later")
        yield

        # Signed in: the same account isn't asked for again
        core.users.login_status = UserStatus.ONLINE
        wizard.on_next()
        see("signed in")
        core.users.login_status = UserStatus.OFFLINE

        # Closed while it checks: nothing moves behind
        wizard.set_step(0)
        wizard.on_next()
        wizard.close()
        events.emit("server-connect-failed")
        see("closed")
        yield

        # From now on there's an account: a small dialog asks for it, and not the assistant again
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        def get_sign_in_dialogs():
            return [window for window in Gtk.Window.list_toplevels()
                    if window.get_visible() and window.get_title() == _("Sign in to Soulseek")]

        core.users.log_out()
        results["signed out"] = [config.sections["server"]["login"], config.sections["server"]["passw"],
                                 config.need_config()]

        with open(config.config_file_path, encoding="utf-8") as file_handle:
            results["saved without password"] = "\npassw = \n" in file_handle.read()

        results["old configuration"] = os.path.exists(f"{config.config_file_path}.old")
        window.application.on_fast_configure()
        yield
        results["sign in"] = [len(get_sign_in_dialogs()), wizard.is_visible()]
        get_sign_in_dialogs()[0].close()
        yield

        window.application.on_fast_configure()
        yield
        window.application.on_fast_configure(invalid_password=True)  # instead of the first, not on top of it
        yield
        results["sign in again"] = [len(get_sign_in_dialogs()), wizard.is_visible()]

        # Another download folder: the first one, still empty, isn't shared any more, and the last page doesn't wait
        # for a count that nobody started
        wizard.present()
        wizard.set_step(1)
        folder_path = os.path.dirname(os.path.realpath(output_path))
        first_path, second_path = os.path.join(folder_path, "First"), os.path.join(folder_path, "Second")
        config.sections["transfers"]["shared"].clear()
        config.sections["transfers"]["downloaddir"] = first_path
        os.makedirs(first_path, exist_ok=True)
        os.makedirs(second_path, exist_ok=True)

        with open(os.path.join(second_path, "song.mp3"), "w", encoding="utf-8"):
            pass

        core.shares.set_share_downloads(True)
        wizard.on_download_folder_selected([second_path], None)
        yield
        shared_paths = [os.path.normpath(share[1]) for share in config.sections["transfers"]["shared"]]
        results["download folder"] = [
            first_path in shared_paths, second_path in shared_paths, len(wizard._get_own_shares()),
            wizard._get_num_files()]

        # After importing, the account isn't new: nothing to write down
        results["note"] = [wizard.password_note.get_visible()]
        wizard.on_imported()
        results["note"].append(wizard.password_note.get_visible())

    def run(window):

        iterator = steps(window)

        def advance():

            try:
                next(iterator)
                return True

            except StopIteration:
                pass

            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)

        GLib.timeout_add(400, advance)

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        GLib.timeout_add(1500, run, self)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run as run_program
    run_program()


if __name__ == "__main__":
    main()
