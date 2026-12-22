"""Script building and streaming execution (shared by the GUI and headless mode)."""
from __future__ import annotations

import os
import pwd
import re
import shlex
import shutil
import subprocess
import time

from . import history, notify
from .i18n import _
from .tasks import Task, available

PRELUDE = r"""export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8
sz() { du -sbc "$@" 2>/dev/null | tail -1 | cut -f1; }
running() { for p in "$@"; do ps -C "$p" -o stat= 2>/dev/null | grep -qv "^Z" && return 0; done; return 1; }
"""
EST_RE = re.compile(r"^@@EST (\S+) (\d+|-)\s*$")
BEGIN_RE = re.compile(r"^@@BEGIN (\d+) (\d+) (\S+)\s*$")  # progress marker: index, total, task id


def fmt_size(n) -> str:
    units = (_("B"), _("KB"), _("MB"), _("GB"), _("TB"))
    n = float(n)
    for i, u in enumerate(units):
        if n < 1024 or i == len(units) - 1:
            return f"{n:.0f} {u}" if i == 0 else f"{n:.1f} {u}"
        n /= 1024
    return "?"


def fmt_duration(seconds) -> str:
    """Seconds -> HH:MM:SS."""
    s = max(0, int(seconds))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def build_script(tasks, dry: bool = False, offset: int = 0, total: int = 0) -> str:
    """Build one bash script for a batch of tasks (real run or dry-run).

    offset/total let several batches (root + user) report one continuous progress 1..total.
    """
    total = total or len(tasks)
    parts = [PRELUDE]
    for k, t in enumerate(tasks):
        parts.append(f"echo @@BEGIN {offset + k + 1} {total} {t.id}")
        parts.append(f"echo; echo {shlex.quote('▶ ' + t.title)}")
        if dry:
            if t.preview:
                parts.append(f"( {t.preview}\n) 2>&1 | head -60")
            if t.estimate:
                # A number is the estimate. No output at all and a clean exit means "nothing to free" (0).
                # Anything else (garbage, or a failed command) is "unknown" (-), never a misleading 0.
                parts.append(
                    f'out=$( ( {t.estimate}\n) 2>/dev/null ); rc=$?; e=$(printf "%s\\n" "$out" | tail -1)\n'
                    f'case "$e" in (""|*[!0-9]*) if [ -z "$e" ] && [ $rc -eq 0 ]; then e=0; else e=-; fi;; esac\n'
                    f'echo "@@EST {t.id} $e"')
            else:
                parts.append(f'echo "@@EST {t.id} -"')
        else:
            parts.append(t.cmd)
    return "\n".join(parts) + "\n"


class Runner:
    def __init__(self):
        self.proc = None
        self.stopped = False

    def stream(self, argv, on_line) -> int:
        self.proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, text=True, bufsize=1, errors="replace")
        for line in self.proc.stdout:
            on_line(line.rstrip("\n"))
        return self.proc.wait()

    def stop(self):
        self.stopped = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


def user_argv(script: str, user: str):
    """Run user-level tasks as `user` when we are root (systemd timer), directly otherwise."""
    if os.geteuid() != 0:
        return ["bash", "-c", script]
    home = pwd.getpwnam(user).pw_dir
    return ["runuser", "-u", user, "--", "env", f"HOME={home}", "bash", "-c", script]


def headless(ids, user: str, tasks, dry: bool = False, source: str = "cli", notify_user: bool = False) -> int:
    """Run without a GUI (systemd timer / CLI). Tasks with risk=danger are never executed."""
    by = {t.id: t for t in tasks}
    sel: list[Task] = []
    for i in ids:
        t = by.get(i)
        if not t:
            print(f"! unknown task: {i}")
        elif t.risk == "danger":
            print(f"! skipped (dangerous): {i}")
        elif not available(t):
            print(f"! skipped (not available on this system): {i}")
        else:
            sel.append(t)

    def out(line):
        if BEGIN_RE.match(line):
            return  # progress marker for the GUI, not for logs
        m = EST_RE.match(line)
        if m:
            print("  estimate: " + ("n/a" if m.group(2) == "-" else fmt_size(int(m.group(2)))), flush=True)
        else:
            print(line, flush=True)

    free0 = shutil.disk_usage("/").free
    t0 = time.monotonic()
    seconds = 0.0
    r = Runner()
    rc_all = 0
    root_t = [t for t in sel if t.root]
    user_t = [t for t in sel if not t.root]
    if root_t:
        if os.geteuid() == 0:
            rc_all |= r.stream(["bash", "-c", build_script(root_t, dry, 0, len(sel))], out)
        else:
            print("! root tasks skipped: run as root (sudo)")
    if user_t:
        try:
            argv = user_argv(build_script(user_t, dry, len(root_t), len(sel)), user)
        except KeyError:  # the user named in the schedule no longer exists: skip, do not crash the service
            print(f"! user {user!r} not found: user-level tasks skipped")
            rc_all |= 1
        else:
            rc_all |= r.stream(argv, out)
    if not dry:
        free1 = shutil.disk_usage("/").free
        freed, seconds = max(0, free1 - free0), time.monotonic() - t0
        print(f"\nTotal freed: {fmt_size(freed)}")
        if sel:
            _record_history(source, user, sel, freed, seconds, rc_all == 0, free0, free1)
            if notify_user and source == "schedule":
                title, body = notify.scheduled_message(rc_all == 0, freed, len(sel), seconds)
                why = notify.send(title, body, user)
                print("notification: " + ("sent" if not why else f"not shown ({why})"))
    return 1 if rc_all else 0


def _record_history(source, user, sel, freed, seconds, ok, free_before=None, free_after=None) -> None:
    """Append the run to the history of `user` (root hands the file over to that user)."""
    rec = history.make_record(source, [t.id for t in sel], freed, seconds, ok,
                              free_before=free_before, free_after=free_after)
    try:
        if os.geteuid() == 0:
            pw = pwd.getpwnam(user)
            history.add(rec, home=pw.pw_dir, owner=(pw.pw_uid, pw.pw_gid))
        else:
            history.add(rec)
    except KeyError:
        pass  # unknown user: nothing sensible to write
