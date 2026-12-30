# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The port Digsikah really listens on.

If another program (SoulseekQt, Nicotine+...) already uses the chosen port, the network thread tries the next free
ones (slskproto._bind_listen_port) and tells us with the "sd-listen-port" event, from the main thread. The port
check and Settings › Connection use the port it really got.

If the router already sends the port to another computer at home, it also moves to the next one, and keeps it: with the
same port on both, the files for one would reach the other."""

from pynicotine.config import config

_state = {"wanted": None, "actual": None, "failed": False, "is_taken_at_home": False}


def on_listen_port(wanted_port, actual_port, is_taken_at_home=False):

    _state["wanted"] = wanted_port
    _state["actual"] = actual_port
    _state["failed"] = actual_port is None
    _state["is_taken_at_home"] = is_taken_at_home

    if is_taken_at_home:
        # For good: each computer with its own port, without looking for it every time
        config.sections["server"]["portrange"] = (actual_port, actual_port)
        config.write_configuration()


def get_port():
    """The port to check and show: the one it listens on, or the chosen one."""
    return _state["actual"] or config.sections["server"]["portrange"][0]


def get_problem():
    """None if all is well; ("moved", wanted, actual) if another program has it, ("taken", wanted, actual) if another
    computer at home has it, or ("busy", wanted, None)."""

    if _state["failed"]:
        return ("busy", _state["wanted"], None)

    if _state["actual"] is not None and _state["actual"] != _state["wanted"]:
        return ("taken" if _state["is_taken_at_home"] else "moved", _state["wanted"], _state["actual"])

    return None
