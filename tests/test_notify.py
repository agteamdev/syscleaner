import contextlib
import io
import os
import pwd
import unittest
from types import SimpleNamespace
from unittest import mock

from tests import helpers
from syscleaner import history, notify, runner
from syscleaner.tasks import Task


class ArgvTests(unittest.TestCase):
    def test_plain_user_runs_notify_send_directly(self):
        argv = notify.build_argv("T", "B")
        self.assertEqual(argv[0], "notify-send")
        self.assertIn("--app-name=SysCleaner", argv)
        self.assertEqual(argv[-2:], ["T", "B"])
        self.assertIn("--", argv)                                    # a title starting with "-" is not an option

    def test_root_reaches_the_users_session_bus_as_that_user(self):
        with mock.patch("os.geteuid", return_value=0):
            argv = notify.build_argv("T", "B", user="anna", uid=1000)
        self.assertEqual(argv[:4], ["runuser", "-u", "anna", "--"])
        self.assertIn("DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus", argv)
        self.assertIn("XDG_RUNTIME_DIR=/run/user/1000", argv)
        self.assertEqual(argv[-2:], ["T", "B"])

    def test_non_root_never_uses_runuser(self):
        with mock.patch("os.geteuid", return_value=1000):
            self.assertEqual(notify.build_argv("T", "B", user="anna", uid=1000)[0], "notify-send")


class SendTests(unittest.TestCase):
    def test_reason_codes(self):
        with mock.patch("shutil.which", return_value=None):
            self.assertEqual(notify.send("T", "B"), "no_notify_send")
        with mock.patch("shutil.which", return_value="/usr/bin/notify-send"), mock.patch("os.geteuid", return_value=0):
            with mock.patch("pwd.getpwnam", side_effect=KeyError):
                self.assertEqual(notify.send("T", "B", user="ghost"), "no_user")
            with mock.patch("pwd.getpwnam", return_value=SimpleNamespace(pw_uid=1000)), \
                    mock.patch("os.path.exists", return_value=False):
                self.assertEqual(notify.send("T", "B", user="anna"), "no_session")          # nobody logged in
            run = mock.Mock(return_value=SimpleNamespace(returncode=0))
            with mock.patch("pwd.getpwnam", return_value=SimpleNamespace(pw_uid=1000)), \
                    mock.patch("os.path.exists", return_value=True), mock.patch("subprocess.run", run):
                self.assertEqual(notify.send("T", "B", user="anna"), "")
                self.assertEqual(run.call_args[0][0][:4], ["runuser", "-u", "anna", "--"])
            with mock.patch("pwd.getpwnam", return_value=SimpleNamespace(pw_uid=1000)), \
                    mock.patch("os.path.exists", return_value=True), \
                    mock.patch("subprocess.run", return_value=SimpleNamespace(returncode=1)):
                self.assertEqual(notify.send("T", "B", user="anna"), "failed")
            with mock.patch("pwd.getpwnam", return_value=SimpleNamespace(pw_uid=1000)), \
                    mock.patch("os.path.exists", return_value=True), mock.patch("subprocess.run", side_effect=OSError):
                self.assertEqual(notify.send("T", "B", user="anna"), "failed")

    def test_messages(self):
        title, body = notify.scheduled_message(True, 5 * 2**20, 3, 65)
        self.assertEqual(title, "SysCleaner: scheduled cleanup finished")
        self.assertEqual(body, "Freed about 5.0 MB (3 tasks, 00:01:05).")
        title, body = notify.scheduled_message(False, 0, 3, 1)
        self.assertIn("problems", title)
        self.assertIn("journalctl -u syscleaner", body)
        for code in ("no_notify_send", "no_user", "no_session", "failed"):
            self.assertNotEqual(notify.reason_text(code), code)


ME = pwd.getpwuid(os.getuid()).pw_name   # a user that really exists (the tests may run as root or not)


class ScheduledRunTests(unittest.TestCase):
    """headless(): a scheduled run notifies exactly when it should."""

    def run_headless(self, cmd="true", **kw):
        task = Task(id="probe", group="clean", title="Probe", desc="", cmd=cmd)
        sent = []
        with helpers.temp_dir() as home:
            fake_pw = SimpleNamespace(pw_dir=home, pw_uid=os.getuid(), pw_gid=os.getgid())
            with helpers.env(HOME=home, XDG_STATE_HOME=os.path.join(home, ".local", "state")), \
                    mock.patch.object(runner.pwd, "getpwnam", return_value=fake_pw), \
                    mock.patch.object(notify, "send", side_effect=lambda t, b, user=None: sent.append((t, b, user)) or ""):
                rc = runner.headless(["probe"], ME, [task], **kw)
            recs = history.load(home=home)           # root writes into the user's home, others into XDG_STATE_HOME
        return rc, sent, recs

    def test_notifies_after_a_scheduled_run(self):
        rc, sent, recs = self.run_headless(source="schedule", notify_user=True)
        self.assertEqual(rc, 0)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][2], ME)
        self.assertIn("finished", sent[0][0])
        self.assertEqual(recs[-1]["source"], "schedule")
        self.assertIsNotNone(recs[-1]["free_before"])                # free space before / after is recorded
        self.assertIsNotNone(recs[-1]["free_after"])

    def test_failure_has_its_own_message(self):
        rc, sent, recs = self.run_headless(cmd="exit 3", source="schedule", notify_user=True)
        self.assertEqual(rc, 1)
        self.assertIn("problems", sent[0][0])
        self.assertFalse(recs[-1]["ok"])

    def test_silent_when_not_asked_or_not_scheduled_or_dry(self):
        self.assertEqual(self.run_headless(source="schedule", notify_user=False)[1], [])   # switched off in the dialog
        self.assertEqual(self.run_headless(source="cli", notify_user=True)[1], [])         # manual command line run
        self.assertEqual(self.run_headless(source="schedule", notify_user=True, dry=True)[1], [])

    def test_a_deleted_user_does_not_crash_the_service(self):
        task = Task(id="probe", group="clean", title="Probe", desc="", cmd="true")
        out = io.StringIO()
        with mock.patch("os.geteuid", return_value=0), mock.patch.object(runner.pwd, "getpwnam", side_effect=KeyError), \
                contextlib.redirect_stdout(out):
            rc = runner.headless(["probe"], "ghost", [task], source="schedule", notify_user=True)
        self.assertEqual(rc, 1)
        self.assertIn("not found", out.getvalue())


if __name__ == "__main__":
    unittest.main()
