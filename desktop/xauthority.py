"""The X authority file of the session."""

import glob
import os


def newest_xauth_file(pattern='/tmp/xauth_*'):
    """The newest of these files that belongs to the user (anyone can put one into /tmp), or None.

    SDDM names the file anew at each login."""
    own = []
    for path in glob.glob(pattern):
        try:
            entry = os.lstat(path)
        except OSError:
            continue
        if entry.st_uid == os.getuid():
            own.append((entry.st_mtime, path))
    return max(own)[1] if own else None
