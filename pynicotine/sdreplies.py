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


AUTOMATIC_SECONDS = 10  # the lines of one automatic message go out together


def is_only_automatic(messages, own_username, automatic_prefix, was_asked_to_share, share_message=""):
    """Whether there's nothing but what the program sent by itself: they haven't answered and you haven't written.
    messages: [(moment, username, text)], from the oldest. The message for people who don't share has no prefix: it's
    known by its text (share_message, from the settings), also once they share, or, if you've changed the text since,
    because was_asked_to_share and all of it went out at once."""

    if not messages or any(username != own_username for _moment, username, _text in messages):
        return False

    share_lines = [re.compile(r"\d+".join(re.escape(part) for part in line.strip().split("%files%")))
                   for line in share_message.splitlines() if line.strip()]
    moments = [moment for moment, _username, text in messages
               if not text.startswith(automatic_prefix)
               and not any(line.fullmatch(text.strip()) for line in share_lines)]

    return not moments or (was_asked_to_share and max(moments) - min(moments) <= AUTOMATIC_SECONDS)
