# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Whether a conversation waits for your answer."""

import re

from pynicotine.sdfind import fold

# "ok", "thanks a lot :)": words that end a conversation, in the languages of the program and a few more heard often in
# Soulseek. Without accents or capital letters. A message made only of them asks for nothing
CLOSING_WORDS = frozenset((
    # English
    "ok okay okey k kk thanks thank thx ty tysm tnx you so very much a lot man bro mate buddy friend cool great nice "
    "perfect awesome np no problem welcome youre re your cheers bye cya enjoy sure yes yeah yep lol haha hahaha "
    # Catalan, Spanish
    "gracies moltes merci adeu de res perfecte genial vale dacord d acord gracias muchas mil nada perfecto adios guay "
    "saludos salut jaja jajaja "
    # French, German, Italian, Basque, Portuguese
    "beaucoup rien parfait danke schon schoen vielen dank bitte super toll gerne tschuss grazie mille prego perfetto "
    "ciao eskerrik asko ados agur obrigado obrigada valeu").split())


def is_closing(message):
    """Whether it only says thanks, "ok" or an emoji."""

    if "?" in message:
        return False

    return all(word in CLOSING_WORDS for word in re.findall(r"[^\W_]+", fold(message)[0].replace("'", "")))


def get_unanswered(messages, own_username, automatic_prefix):
    """When they wrote what you haven't answered, or None. messages: [(moment, username, text)], from the newest. What
    the program sends or their program sends by itself isn't an answer, nor asks for one."""

    for moment, username, text in messages:
        if text.startswith(automatic_prefix):
            continue

        if username == own_username or is_closing(text):
            return None

        return moment

    return None
