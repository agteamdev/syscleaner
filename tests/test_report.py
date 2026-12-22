import os
import subprocess
import sys
import unittest
from collections import namedtuple
from datetime import datetime, timezone

from tests import helpers
from syscleaner import history, report

Disk = namedtuple("Disk", "total used free")
GB = 2**30


class ReportTests(unittest.TestCase):
    def records(self):
        return [history._clean(history.make_record("gui", ["tmp", "thumbs"], 5 * 2**20, 12, True,
                                                    free_before=30 * GB, free_after=30 * GB + 5 * 2**20)),
                history._clean(history.make_record("schedule", ["tmp"], 0, 3725, False))]

    def build(self, **kw):
        info = {"SysCleaner": "9.9.9", "System": "Test OS 1", "Kernel": "6.0", "Python": "3.12.0",
                "Language": "ru", "Desktop": "X-Cinnamon (x11)"}
        return report.build(info, self.records(), Disk(100 * GB, 60 * GB, 40 * GB),
                            now=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc), **kw)

    def test_sections_and_values(self):
        text = self.build()
        for needle in ("SysCleaner report", "Created: 2026-12-12T10:00:00+00:00", "SysCleaner : 9.9.9", "System     : Test OS 1",
                       "Used 60.0 GB of 100.0 GB, free 40.0 GB", "2 runs", "tasks: tmp, thumbs", "tasks: tmp"):
            self.assertIn(needle, text)
        self.assertIn("free space: 30.0 GB -> 30.0 GB", text)       # before / after, when recorded
        self.assertIn("gui", text)
        self.assertIn("schedule", text)
        self.assertIn("01:02:05", text)                             # duration of the second run in HH:MM:SS
        self.assertIn("success", text)
        self.assertIn("failed", text)

    def test_newest_first_and_limit(self):
        recs = [history._clean(history.make_record("cli", [f"t{i}"], i, 1, True)) for i in range(30)]
        text = report.build({"SysCleaner": "1"}, recs, None, limit=5, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.assertIn("last 5 of 30 runs", text)
        self.assertLess(text.index("tasks: t29"), text.index("tasks: t25"))
        self.assertNotIn("tasks: t24", text)
        self.assertNotIn("Disk /", text)                              # no disk info given

    def test_log_only_when_asked(self):
        self.assertNotIn("Log of this session", self.build())
        text = self.build(log_text="▶ APT cache\nok\n")
        self.assertIn("Log of this session", text)
        self.assertIn("▶ APT cache", text)
        self.assertIn("(empty)", self.build(log_text=""))

    def test_empty_history(self):
        text = report.build({"SysCleaner": "1"}, [], None, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.assertIn("No runs recorded yet.", text)

    def test_always_english(self):
        # the report is for maintainers: units never follow the UI language
        self.assertIn("GB", self.build())
        self.assertNotIn("ГБ", self.build())

    def test_os_release_parser(self):
        with helpers.temp_dir() as d:
            p = os.path.join(d, "os-release")
            with open(p, "w", encoding="utf-8") as f:
                f.write('NAME="Linux Mint"\nPRETTY_NAME="Linux Mint 22"\n# comment\nID=linuxmint\nBROKEN\n')
            got = report.read_os_release(p)
            self.assertEqual((got["PRETTY_NAME"], got["ID"]), ("Linux Mint 22", "linuxmint"))
            self.assertEqual(report.read_os_release(os.path.join(d, "missing")), {})

    def test_system_info_has_the_essentials(self):
        info = report.system_info("1.2.3", "uk")
        for key in ("SysCleaner", "System", "Kernel", "Python", "Language", "Desktop"):
            self.assertTrue(info[key], key)
        self.assertEqual((info["SysCleaner"], info["Language"]), ("1.2.3", "uk"))


class CliReportTests(unittest.TestCase):
    def run_cli(self, *args, state):
        return subprocess.run([sys.executable, "-m", "syscleaner", "--report", *args], capture_output=True, text=True,
                              cwd=str(helpers.ROOT), env=helpers.clean_env({"XDG_STATE_HOME": state, "SYSCLEANER_LANG": "ru"}))

    def test_report_to_stdout_and_to_a_file(self):
        with helpers.temp_dir() as state, helpers.env(XDG_STATE_HOME=state):
            history.add(history.make_record("cli", ["tmp"], 4096, 3, True, free_before=10, free_after=4106))
            out = self.run_cli(state=state)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("SysCleaner report", out.stdout)
            self.assertIn("tasks: tmp", out.stdout)
            self.assertIn("Language   : ru", out.stdout)             # shows which language the program runs in
            target = os.path.join(state, "r.txt")
            out = self.run_cli(target, state=state)
            self.assertIn("report saved", out.stdout)
            with open(target, encoding="utf-8") as f:
                self.assertIn("History (last 1 of 1 runs", f.read())


if __name__ == "__main__":
    unittest.main()
