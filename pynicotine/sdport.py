# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Souldigger (D-612): the port Souldigger really listens on.

If another program (SoulseekQt, Nicotine+…) already uses the chosen port, the network thread tries
the next free ones (slskproto._bind_listen_port) and tells us with the «sd-listen-port» event, from
the main thread. The port check and Settings › Connection use the port it really got.
"""

from pynicotine.config import config

_state = {"wanted": None, "actual": None, "failed": False}


def on_listen_port(wanted_port, actual_port):

    _state["wanted"] = wanted_port
    _state["actual"] = actual_port
    _state["failed"] = actual_port is None


def get_port():
    """The port to check and show: the one it listens on, or the chosen one."""
    return _state["actual"] or config.sections["server"]["portrange"][0]


def get_problem():
    """None if all is well; ("moved", wanted, actual) or ("busy", wanted, None)."""

    if _state["failed"]:
        return ("busy", _state["wanted"], None)

    if _state["actual"] is not None and _state["actual"] != _state["wanted"]:
        return ("moved", _state["wanted"], _state["actual"])

    return None
