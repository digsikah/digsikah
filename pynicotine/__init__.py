# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

# Its own name, identity and data folder, so that it can live next to Nicotine+ on the same computer
__application_name__ = "Digsikah"
__application_id__ = "org.digsikah.Digsikah"
__version__ = "0.1.0b1"
__nicotine_version__ = "3.4.0.dev2"  # The Nicotine+ version Digsikah comes from
__author__ = "Digsikah Contributors"
__copyright__ = """© 2026 Digsikah Contributors
© 2004–2026 Nicotine+ Contributors
© 2003–2004 Nicotine Contributors
© 2001–2003 PySoulSeek Contributors"""
__website_url__ = "https://github.com/digsikah/digsikah"
__privileges_url__ = "https://www.slsknet.org/qtlogin.php?username=%s"
__port_checker_url__ = "https://www.slsknet.org/porttest.php?port=%s"
__issue_tracker_url__ = "https://github.com/digsikah/digsikah/issues"

import atexit
import multiprocessing
import os
import sys

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.i18n import apply_translations


def check_arguments():
    """Parse command line arguments specified by the user."""

    import argparse

    parser = argparse.ArgumentParser(
        prog="nicotine", description=_("Graphical client for the Soulseek peer-to-peer network"),
        epilog=_("Website: %s") % __website_url__, add_help=False
    )

    # Visible arguments
    parser.add_argument(
        "-h", "--help", action="help",
        help=_("show this help message and exit")
    )
    parser.add_argument(
        "-c", "--config", metavar=_("file"),
        help=_("use non-default configuration file")
    )
    parser.add_argument(
        "-u", "--user-data", metavar=_("folder"),
        help=_("alternative folder for user data and plugins")
    )
    parser.add_argument(
        "-s", "--hidden", action="store_true",
        help=_("start the program without showing window")
    )
    parser.add_argument(
        "-b", "--bindip", metavar=_("address"),
        help=_("bind connections to the given IP address")
    )
    parser.add_argument(
        "-l", "--port", metavar=_("port"), type=int,
        help=_("listen on the given port")
    )
    parser.add_argument(
        "-r", "--rescan", action="store_true",
        help=_("rescan shared files")
    )
    parser.add_argument(
        "-n", "--headless", action="store_true",
        help=_("start the program in headless mode (no GUI)")
    )
    parser.add_argument(
        "-v", "--version", action="version", version=f"{__application_name__} {__version__}",
        help=_("display version and exit")
    )

    # Quits the instance that is already open; used by the taskbar on Windows
    parser.add_argument("--quit", action="store_true", help=argparse.SUPPRESS)

    # Disables critical error dialog; used for integration tests
    parser.add_argument("--ci-mode", action="store_true", help=argparse.SUPPRESS)

    # Raw version used for CI builds
    parser.add_argument(
        "--ci-version", action="version", version=__version__,
        help=argparse.SUPPRESS
    )

    # Disables features that require external applications, useful for e.g. Docker containers
    parser.add_argument("--isolated", action="store_true", help=argparse.SUPPRESS)

    args, unhandled_args = parser.parse_known_args()

    if args.quit:
        from pynicotine.sdquit import quit_running
        sys.exit(0 if quit_running() else 1)

    gui_argv = None
    multi_instance = False

    if args.headless:
        # Show error about unrecognized arguments immediately
        args = parser.parse_args()
    else:
        # Pass unhandled arguments to GUI, e.g. --gapplication-service
        gui_argv = [sys.argv[0], *unhandled_args]

    if args.config:
        config.set_config_file(args.config)

        # Since a custom config was specified, allow another instance of the application to open
        multi_instance = True

    if args.user_data:
        config.set_data_folder(args.user_data)

    core.cli_interface_address = args.bindip
    core.cli_listen_port = args.port
    core.cli_rescanning = args.rescan

    return gui_argv, args.hidden, args.ci_mode, args.isolated, args.rescan, multi_instance


def check_python_version():

    # Require minimum Python version
    python_version = (3, 11)

    if sys.version_info < python_version:
        return _("""You are using an unsupported version of Python (%(old_version)s).
You should install Python %(min_version)s or newer.""") % {
            "old_version": ".".join(str(x) for x in sys.version_info[:3]),
            "min_version": ".".join(str(x) for x in python_version)
        }

    return None


def set_up_python() -> None:

    if sys.stdout is not None:
        # Always use UTF-8 and enable line buffering
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

    if sys.stderr is not None:
        # Always use UTF-8 and enable line buffering
        sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)

        # Dump tracebacks for C modules (in addition to pure Python code)
        import faulthandler
        faulthandler.enable()


def end_process(exit_code: int) -> None:
    """End without freeing the window piece by piece. Everything is saved and closed by now, and Python frees the
    widgets in any order: GTK then calls back into what's gone already, and the program crashed after closing."""

    for process in multiprocessing.active_children():
        # A scan of the shared folders
        process.terminate()

    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.flush()

        except (OSError, ValueError):
            # Nobody reads it any more
            pass

    os._exit(exit_code)


def rename_process(new_name: bytes, debug_info: bool = False) -> None:

    errors = []

    # Renaming ourselves for pkill et al.
    try:
        import ctypes
        # GNU/Linux style
        libc = ctypes.CDLL(None)
        libc.prctl(15, new_name, 0, 0, 0)

    except Exception as error:
        errors.append(error)
        errors.append("Failed GNU/Linux style")

        try:
            import ctypes
            # BSD style
            libc = ctypes.CDLL(None)
            libc.setproctitle(new_name)

        except Exception as second_error:
            errors.append(second_error)
            errors.append("Failed BSD style")

    if debug_info and errors:
        msg = ["Errors occurred while trying to change process name:"]
        for i in errors:
            msg.append(str(i))
        print("\n".join(msg))


def rescan_shares():

    exit_code = 0

    core.init_components(enabled_components={"signal_handler", "cli", "shares"})

    from pynicotine.sddb import is_from_newer_version

    if is_from_newer_version():
        print(_("Your data was saved by a newer version of Digsikah. Install the latest one to open it."))
        return 1

    core.start()

    if not core.shares.rescan_shares(use_thread=False):
        exit_code = 1

    core.quit()
    return exit_code


def run():
    """Run application and return its exit code."""

    set_up_python()
    rename_process(b"nicotine")

    gui_argv, hidden, ci_mode, isolated_mode, rescan, multi_instance = check_arguments()
    error = check_python_version()

    if error:
        print(error)
        return 1

    if rescan:
        return rescan_shares()

    exit_codes = [1]

    # Initialize GTK-based GUI
    if gui_argv:
        from pynicotine import gtkgui as application

        # Registered before anything else, so it's called last: after waiting for the threads that have something to
        # finish, and after what others leave for the end. An error that closes the program is still told as one
        atexit.register(lambda: end_process(exit_codes[-1]))

        exit_code = application.run(gui_argv, hidden, ci_mode, isolated_mode, multi_instance)

        if exit_code is not None:
            exit_codes.append(int(exit_code))

            # Restart Now, once everything is saved and the window is gone
            from pynicotine import sdrestart
            sdrestart.relaunch()
            return exit_code

    # Run without a GUI
    from pynicotine import headless as application
    exit_code = application.run(isolated_mode=isolated_mode, is_fallback=bool(gui_argv))
    exit_codes.append(int(exit_code or 0))
    return exit_code


apply_translations()
