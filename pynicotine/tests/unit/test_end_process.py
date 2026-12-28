# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""How the program ends: whatever has something left to do does it, and the exit code is the one it should be."""

import os
import subprocess
import sys
import tempfile

from unittest import TestCase

import pynicotine

SCRIPT = """
import atexit, sys, threading, time, types

import pynicotine

def run(*_args):

    def finish():
        time.sleep(0.2)
        print("thread")

    atexit.register(lambda: print("left for the end"))
    threading.Thread(target=finish).start()

    if sys.argv[1:] == ["--hidden"]:
        raise RuntimeError

    return 3

class NeverFreed:
    def __del__(self):
        print("freed")

sys.modules["pynicotine.gtkgui"] = pynicotine.gtkgui = types.SimpleNamespace(run=run)
window = NeverFreed()
window.itself = window
sys.exit(pynicotine.run())
"""


class EndProcessTest(TestCase):

    @staticmethod
    def _run(*arguments):

        with tempfile.TemporaryDirectory() as folder_path:
            environment = {**os.environ, "HOME": folder_path, "APPDATA": folder_path,
                           "PYTHONPATH": os.path.dirname(os.path.dirname(pynicotine.__file__))}
            result = subprocess.run([sys.executable, "-c", SCRIPT, *arguments], env=environment, cwd=folder_path,
                                    capture_output=True, text=True, timeout=60, check=False)

        return result.returncode, result.stdout.split("\n")

    def test_everything_is_finished_first(self):

        exit_code, lines = self._run()
        self.assertEqual(exit_code, 3)
        self.assertEqual(lines[-3:], ["thread", "left for the end", ""])

    def test_an_error_is_still_one(self):

        exit_code, lines = self._run("--hidden")
        self.assertEqual(exit_code, 1)
        self.assertEqual(lines[-3:], ["thread", "left for the end", ""])
