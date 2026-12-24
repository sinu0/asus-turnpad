"""A headless mutter on a D-Bus session of its own, for the tests and the pictures: no
window shows up, and neither the desktop's settings nor its services are reached."""

import os
import shutil
import subprocess
import tempfile

AVAILABLE = all(shutil.which(tool) for tool in ("mutter", "dbus-run-session"))
# The defaults of GSettings, not the desktop's fonts and settings; no accessibility bus.
SETTINGS = {"GTK_A11Y": "none", "NO_AT_BRIDGE": "1", "GSETTINGS_BACKEND": "memory",
            # A mount in a folder that is about to be deleted.
            "GVFS_DISABLE_FUSE": "1"}
# Reading ends when the program that started the session is done with it, or is gone. The guard
# ends when no process is left, so that nothing writes to a folder that is being deleted.
GUARD = """read -r _
wait_until_gone() {
    for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
        kill -s 0 -- "-$1" || exit 0
        sleep 0.1
    done
}
kill -s TERM -- "-$1"
wait_until_gone "$1"
kill -s KILL -- "-$1"
wait_until_gone "$1"
"""


class PrivateSession:
    """Runs ``command`` in it. Services that D-Bus started outlive dbus-run-session when
    that is killed, so a guard ends the whole process group, also after a crash here."""

    def __init__(self, command, monitor):
        # Not the desktop's: a second document portal there ends the first one.
        self._runtime = tempfile.TemporaryDirectory(prefix="turnpad-run-", ignore_cleanup_errors=True)
        self._process = subprocess.Popen(
            ["dbus-run-session", "--", "mutter", "--headless", "--wayland", "--no-x11",
             "--virtual-monitor", monitor, "--wayland-display", "turnpad", "--", *map(str, command)],
            env={**os.environ, **SETTINGS, "XDG_RUNTIME_DIR": self._runtime.name},
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, start_new_session=True,
        )
        self._guard = subprocess.Popen(
            ["sh", "-c", GUARD, "sh", str(self._process.pid)],
            stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True,
        )

    def finish(self, timeout):
        """(exit status, stderr) once the command has ended; it is ended after ``timeout`` seconds."""
        try:
            _stdout, errors = self._process.communicate(timeout=timeout)
        finally:
            self._guard.stdin.close()
            self._process.wait()  # an unread exit status counts as a running process
            self._guard.wait()
            self._process.stderr.close()
            self._runtime.cleanup()
        return self._process.returncode, errors
