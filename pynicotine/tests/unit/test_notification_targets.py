# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Every Windows notification takes you somewhere when clicked (D-388). «X is downloading from
you» went nowhere (PC test, 12-12)."""

import ast
import os

from unittest import TestCase

import pynicotine
from pynicotine.events import events
from pynicotine.notifications import NOTIFICATION_PLACES
from pynicotine.notifications import Notifications
from pynicotine.notifications import make_target
from pynicotine.notifications import parse_target

# Found through the package, not this file: packaging (e.g. Debian) runs the tests from a copy of them
PACKAGE_FOLDER = os.path.dirname(pynicotine.__file__)
# The kind of notification, and what its call must say for a click to lead somewhere
REQUIRED_KEYWORDS = {"show_notification": "target", "show_upload_notification": "username"}


def _get_notification_calls():
    """(file, line, method, keywords) of every core.notifications.show_…() call outside the tests."""

    calls = []

    for folder_path, folder_names, file_names in os.walk(PACKAGE_FOLDER):
        folder_names[:] = [name for name in folder_names if name not in {"tests", "plugins", "__pycache__"}]

        for file_name in file_names:
            if not file_name.endswith(".py"):
                continue

            file_path = os.path.join(folder_path, file_name)

            with open(file_path, encoding="utf-8") as file_handle:
                tree = ast.parse(file_handle.read())

            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                    continue

                owner = node.func.value

                if not (isinstance(owner, ast.Attribute) and owner.attr == "notifications"):
                    continue

                calls.append((os.path.relpath(file_path, PACKAGE_FOLDER), node.lineno, node.func.attr,
                              {keyword.arg for keyword in node.keywords}))

    return calls


class NotificationTargetsTest(TestCase):

    def test_targets(self):

        for place in NOTIFICATION_PLACES:
            self.assertEqual(parse_target(make_target(place, "marta_vinils")), (place, "marta_vinils"))

        # A name with «:» stays whole
        self.assertEqual(parse_target(make_target("person", "dj:ghost")), ("person", "dj:ghost"))
        self.assertEqual(parse_target("somewhere:else"), (None, ""))
        self.assertEqual(parse_target(None), (None, ""))

    def test_every_notification_leads_somewhere(self):

        calls = _get_notification_calls()
        self.assertTrue(calls)

        for file_path, line, method, keywords in calls:
            required = REQUIRED_KEYWORDS.get(method)

            if required is not None:
                self.assertIn(required, keywords, f"{file_path}:{line}: {method}() without {required}=")

    def test_one_notice_per_wish(self):
        """«Wish found» (sdactivity) is the only pop-up for a wish: the search page's own «Wishlist Results
        Found» came on top of it, without its switch, and again with each batch of new results."""

        methods = {method for _file_path, _line, method, _keywords in _get_notification_calls()}
        self.assertNotIn("show_search_notification", methods)

    def test_window_opens_every_place(self):

        with open(os.path.join(PACKAGE_FOLDER, "gtkgui", "application.py"), encoding="utf-8") as file_handle:
            tree = ast.parse(file_handle.read())

        method = next(node for node in ast.walk(tree)
                      if isinstance(node, ast.FunctionDef) and node.name == "_open_notification_target")
        handled = {node.value for node in ast.walk(method)
                   if isinstance(node, ast.Constant) and isinstance(node.value, str)}

        for place in NOTIFICATION_PLACES:
            self.assertIn(place, handled, f"_open_notification_target() doesn't open «{place}»")

    def test_upload_notification_names_the_person(self):

        received = []

        def on_upload_notification(message, title=None, username=None):
            received.append((message, title, username))

        events.connect("show-upload-notification", on_upload_notification)

        try:
            Notifications().show_upload_notification("marta_vinils is downloading", title="Queued Uploads",
                                                     username="marta_vinils")
            events.process_thread_events()
        finally:
            events.disconnect("show-upload-notification", on_upload_notification)

        self.assertEqual(received, [("marta_vinils is downloading", "Queued Uploads", "marta_vinils")])
