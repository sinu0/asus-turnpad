"""The action thread: jobs that take too long for the input loop, in their order."""

import logging
import queue
import threading

from config.identity import SLUG
from driver.state import state

log = logging.getLogger(SLUG)


def enqueue_action(job, required=False):
    try:
        state.action_queue.put_nowait(job)
    except queue.Full:
        if required:
            threading.Thread(target=job, name="dialpad-actions-overflow", daemon=True).start()
        else:
            log.warning("DialPad action queue is full; dropping an action")


def action_worker():
    while not state.stop_threads:
        job = state.action_queue.get()
        if job is None:
            break
        try:
            job()
        except Exception:
            log.exception("DialPad action failed")
