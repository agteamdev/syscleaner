"""Plain-text report for bug reports and for your own records (no GTK here).

It is always written in English: its main reader is a maintainer, not the person who runs the program.
"""
from __future__ import annotations

import os
import platform
import shutil
from datetime import datetime


def _size(n) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return "?"


def _duration(seconds: int) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def read_os_release(path: str = "/etc/os-release") -> dict:
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                key, sep, value = line.strip().partition("=")
                if sep and key:
                    out[key] = value.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def system_info(version: str, language: str = "", extra=None) -> dict:
    osr = read_os_release()
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "")
    session = os.environ.get("XDG_SESSION_TYPE", "")
    info = {
        "SysCleaner": version,
        "System": osr.get("PRETTY_NAME") or platform.platform(),
        "Kernel": platform.release(),
        "Python": platform.python_version(),
        "Language": language or "en",
        "Desktop": (desktop + (f" ({session})" if session else "")).strip() or "n/a",
    }
    info.update(extra or {})
    return info


def build(info: dict, records: list, disk=None, log_text=None, now=None, limit: int = 20) -> str:
    """info: system_info(); records: history.load(); disk: shutil.disk_usage('/') or None;
    log_text: the session log (only when the user chose to include it)."""
    now = now or datetime.now().astimezone()
    lines = ["SysCleaner report", "=================", f"Created: {now.isoformat(timespec='seconds')}", ""]

    lines += ["System", "------"]
    width = max(len(k) for k in info)
    lines += [f"{k:<{width}} : {v}" for k, v in info.items()]
    lines.append("")

    if disk is not None:
        lines += ["Disk /", "------",
                  f"Used {_size(disk.used)} of {_size(disk.total)}, free {_size(disk.free)}", ""]

    total = sum(r["freed"] for r in records)
    shown = records[-limit:]
    lines += [f"History (last {len(shown)} of {len(records)} runs; about {_size(total)} freed in total)",
              "-" * 7]
    if not records:
        lines.append("No runs recorded yet.")
    for r in reversed(shown):
        when = r["ts"].replace("T", " ")[:16]
        result = "stopped" if r["stopped"] else ("success" if r["ok"] else "failed")
        row = (f"{when}  {r['source']:<9} {len(r['tasks'])} task(s)  {_duration(r['seconds'])}  "
               f"freed {_size(r['freed'])}  {result}")
        lines.append(row)
        if r.get("free_before") is not None and r.get("free_after") is not None:
            lines.append(f"    free space: {_size(r['free_before'])} -> {_size(r['free_after'])}")
        if r["tasks"]:
            lines.append("    tasks: " + ", ".join(r["tasks"]))
    lines.append("")

    if log_text is not None:
        lines += ["Log of this session", "-------------------", log_text.rstrip("\n") or "(empty)", ""]
    return "\n".join(lines)


def current_disk():
    try:
        return shutil.disk_usage("/")
    except OSError:
        return None
