# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Every private method or attribute used through self exists. One removed while something still called it (a merge, a
redesign) closed the program the day that code ran, and pylint can't tell: its no-member check is off because of GTK."""

import ast
import os

from unittest import TestCase

import pynicotine

FOLDER = os.path.dirname(pynicotine.__file__)


def is_private(name):
    return name.startswith("_") and not name.startswith("__")


class PrivateNamesTest(TestCase):

    def test_used_names_exist(self):

        defined = set()
        used = []

        for folder_path, folders, file_names in os.walk(FOLDER):
            if "tests" in folders:
                folders.remove("tests")

            for file_name in file_names:
                if not file_name.endswith(".py"):
                    continue

                with open(os.path.join(folder_path, file_name), encoding="utf-8") as file_handle:
                    tree = ast.parse(file_handle.read())

                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                        defined.add(node.name)

                    elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                        defined.add(node.id)

                    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                        # __slots__, setattr
                        defined.add(node.value)

                    elif isinstance(node, ast.Attribute):
                        if isinstance(node.ctx, ast.Store):
                            defined.add(node.attr)

                        elif isinstance(node.value, ast.Name) and node.value.id == "self" and is_private(node.attr):
                            used.append((node.attr, f"{file_name}:{node.lineno} self.{node.attr}"))

        self.assertGreater(len(used), 1000)
        self.assertEqual([place for name, place in used if name not in defined], [])
