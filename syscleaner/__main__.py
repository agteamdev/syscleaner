import argparse
import json
import os
import pwd
import signal
import sys

from . import __version__
from .tasks import load


def main():
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # `syscleaner --list | head` must not traceback
    ap = argparse.ArgumentParser(prog="syscleaner",
                                 description="GUI cleanup and diagnostics for Linux Mint / Debian")
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--list", action="store_true", help="list all tasks")
    ap.add_argument("--headless", action="store_true", help="run without a GUI")
    ap.add_argument("--dry-run", action="store_true", help="preview and size estimate only (with --headless)")
    ap.add_argument("--config", help="JSON {user, tasks[]} (used by the scheduler)")
    ap.add_argument("--tasks", help="comma-separated task ids (with --headless)")
    ap.add_argument("--user", help="user for user-level tasks when running as root")
    ap.add_argument("--report", nargs="?", const="-", metavar="FILE",
                    help="print a bug-report / records report (system, disk, run history); to FILE if given")
    a = ap.parse_args()

    groups, tasks, warns = load()
    for w in warns:
        print("warn:", w, file=sys.stderr)

    if a.list:
        for t in tasks:
            print(f"{t.id:16} {t.risk:8} {'root' if t.root else 'user':5} {'⏱' if t.schedule else ' '} {t.title}")
        return 0

    if a.report is not None:
        from . import history, report
        from .i18n import LANG
        text = report.build(report.system_info(__version__, LANG), history.load(), report.current_disk())
        if a.report == "-":
            print(text)
        else:
            with open(a.report, "w", encoding="utf-8") as f:
                f.write(text)
            print("report saved:", a.report)
        return 0

    if a.headless:
        from .runner import headless
        ids, user, notify_user = [], a.user, False
        if a.config:
            with open(a.config, encoding="utf-8") as f:
                c = json.load(f)
            ids, user, notify_user = c.get("tasks", []), user or c.get("user"), bool(c.get("notify"))
        if a.tasks:
            ids = [x for x in a.tasks.split(",") if x]
        user = user or os.environ.get("SUDO_USER") or pwd.getpwuid(os.getuid()).pw_name
        return headless(ids, user, tasks, dry=a.dry_run, source="schedule" if a.config else "cli",
                        notify_user=notify_user)

    from .gui import run
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
