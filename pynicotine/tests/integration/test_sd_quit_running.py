# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import shutil
import subprocess
import sys
import tempfile
import time

from unittest import skipIf
from unittest import TestCase

REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY")
        or not os.environ.get("DBUS_SESSION_BUS_ADDRESS") and not shutil.which("dbus-run-session"),
        reason="Needs a display (e.g. xvfb-run) and a session bus")
class QuitRunningTest(TestCase):
    """digsikah --quit, which the menu of the taskbar uses."""

    def setUp(self):

        self.home_path = tempfile.mkdtemp()
        config_path = os.path.join(self.home_path, "digsikah")
        os.makedirs(config_path)

        with open(os.path.join(config_path, "config"), "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'quittest'\npassw = 'x'\nauto_connect_startup = False\n")

        self.env = {**os.environ, "HOME": self.home_path, "XDG_CONFIG_HOME": self.home_path,
                    "XDG_DATA_HOME": self.home_path}

    def tearDown(self):
        shutil.rmtree(self.home_path, ignore_errors=True)

    def quit_running(self):
        return subprocess.run(
            [sys.executable, "-m", "pynicotine", "--quit"], cwd=REPO_PATH, env=self.env, timeout=30, check=False
        ).returncode

    def test_quit(self):

        # Nothing open: it ends, and doesn't open anything
        self.assertEqual(self.quit_running(), 1)
        self.assertEqual(os.listdir(os.path.join(self.home_path, "digsikah")), ["config"])

        # pylint: disable=consider-using-with
        program = subprocess.Popen([sys.executable, "-m", "pynicotine"], cwd=REPO_PATH, env=self.env)

        try:
            deadline = time.monotonic() + 40

            while self.quit_running() != 0:
                self.assertIsNone(program.poll())
                self.assertLess(time.monotonic(), deadline)

            self.assertEqual(program.wait(timeout=30), 0)

        finally:
            if program.poll() is None:
                program.kill()
                program.wait()
