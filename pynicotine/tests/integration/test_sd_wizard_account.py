# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_wizard_account_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class WizardAccountTest(TestCase):
    """The first step of the assistant checks the account, and without a connection you can go on."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nauto_connect_startup = False\n[souldigger]\nwhats_new_enabled = False\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "wizard.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_wizard_account_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def check(self, name, step, connections, checking=False, error=False, note=False):
        self.assertEqual(self.results[name], {
            "step": step, "checking": checking, "can go on": not checking, "error": error, "note": note,
            "connections": connections})

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_waits_for_the_answer(self):

        self.assertEqual(self.results["saved"], "someone")
        self.check("asked", step=0, connections=1, checking=True)
        self.check("asked twice", step=0, connections=1, checking=True)

    def test_wrong_account_stays_in_the_first_step(self):

        self.check("wrong password", step=0, connections=1, error=True)
        self.check("wrong username", step=0, connections=2, error=True)

    def test_without_a_connection_you_go_on(self):

        self.check("no connection", step=1, connections=3, note=True)
        self.check("wrong later", step=0, connections=3, error=True)

    def test_signed_in_it_does_not_ask_again(self):
        self.check("signed in", step=1, connections=3)

    def test_closed_while_it_checks(self):

        self.assertEqual(self.results["closed"]["step"], 0)
        self.assertFalse(self.results["closed"]["checking"])

    def test_signing_out_forgets_the_password(self):
        self.assertEqual(self.results["signed out"], ["someone", "", True])
        self.assertTrue(self.results["saved without password"])
        self.assertFalse(self.results["old configuration"])

    def test_with_an_account_the_assistant_does_not_come_back(self):

        self.check_sign_in("sign in", shown=True)

    def test_page_to_sign_in(self):

        self.check_sign_in("sign in connecting", shown=True, name="another", connecting=True)
        self.assertEqual(self.results["sign in account"], ["another", "secret"])
        self.check_sign_in("sign in failed", shown=True, name="another", error=True)
        self.check_sign_in("sign in refused", shown=True, name="another", error=True)
        self.check_sign_in("sign in accepted", shown=False, name="another")
        self.check_sign_in("sign in skipped", shown=False)

    def test_page_to_sign_in_keeps_the_shortcuts_out(self):
        self.assertEqual(self.results["sign in keys"], [True, True, True, False, False, False])

    def check_sign_in(self, step, shown, **expected):
        """The program is only in sight without the page, and the assistant never comes back."""

        self.assertEqual(self.results[step], {
            "shown": shown, "program": not shown, "wizard": False, "name": "", "error": False, "connecting": False,
            **expected})

    def test_another_download_folder(self):
        """The first one doesn't stay shared if it's empty, and the new one is shared and counted, out of the list."""
        self.assertEqual(self.results["download folder"], [False, True, 0, 1])

    def test_note_of_a_new_account(self):
        self.assertEqual(self.results["note"], [True, False])
