"""Desktop notifications (no GTK here).

A scheduled run happens as root, but notifications belong to the user's session: notify-send has to be started
AS that user with the address of the user's session bus (/run/user/<uid>/bus). Without a logged-in session
there is nobody to notify, so that case is skipped quietly.
"""
from __future__ import annotations

import os
import pwd
import shutil
import subprocess

from .i18n import _


def bus_path(uid: int) -> str:
    return f"/run/user/{uid}/bus"


def build_argv(title: str, body: str, user=None, uid=None) -> list:
    base = ["notify-send", "--app-name=SysCleaner", "--icon=syscleaner", "--urgency=low", "--", title, body]
    if user is None or os.geteuid() != 0:
        return base
    return ["runuser", "-u", user, "--", "env", f"DBUS_SESSION_BUS_ADDRESS=unix:path={bus_path(uid)}",
            f"XDG_RUNTIME_DIR=/run/user/{uid}"] + base


def send(title: str, body: str, user=None) -> str:
    """Show a notification. Returns "" on success, otherwise a short reason code:
    no_notify_send | no_user | no_session | failed."""
    if shutil.which("notify-send") is None:
        return "no_notify_send"
    uid = None
    if user is not None and os.geteuid() == 0:
        try:
            uid = pwd.getpwnam(user).pw_uid
        except KeyError:
            return "no_user"
        if not os.path.exists(bus_path(uid)):
            return "no_session"
    try:
        r = subprocess.run(build_argv(title, body, user, uid), capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "failed"
    return "" if r.returncode == 0 else "failed"


def scheduled_message(ok: bool, freed: int, count: int, seconds: float):
    """(title, body) for the end of a scheduled run, in the program's language."""
    from .runner import fmt_duration, fmt_size  # imported here: runner imports this module
    if ok:
        return (_("SysCleaner: scheduled cleanup finished"),
                _("Freed about {size} ({count} tasks, {elapsed}).").format(
                    size=fmt_size(freed), count=count, elapsed=fmt_duration(seconds)))
    return (_("SysCleaner: scheduled cleanup had problems"),
            _("Some tasks failed. Details: journalctl -u syscleaner"))


def reason_text(code: str) -> str:
    return {"no_notify_send": _("notify-send is not installed (package libnotify-bin)."),
            "no_user": _("The user was not found."),
            "no_session": _("There is no logged-in desktop session to notify."),
            "failed": _("The notification could not be shown.")}.get(code, code)
