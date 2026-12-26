"""Shadow checks off the caller's thread: a bounded queue and one daemon worker."""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable

log = logging.getLogger("kluzo_client")


class ShadowQueue:
    """Never blocks and never raises on `put`. What does not fit is dropped and counted."""

    def __init__(self, size: int):
        self.dropped = 0
        self._queue: queue.Queue[Callable[[], None]] = queue.Queue(max(1, size))
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._closed = False
        self.stopped = threading.Event()

    def put(self, job: Callable[[], None]) -> None:
        with self._lock:
            try:
                if self._closed:
                    raise queue.Full
                if self._thread is None or not self._thread.is_alive():
                    thread = threading.Thread(target=self._run, name="kluzo-shadow", daemon=True)
                    thread.start()
                    self._thread = thread
                self._queue.put_nowait(job)
            except queue.Full:
                self.dropped += 1
            except Exception as error:  # such as no thread to be had
                self.dropped += 1
                log.warning("Kluzo shadow check dropped: %s", type(error).__name__)

    def flush(self, timeout: float | None = None) -> bool:
        """True once everything queued has been dealt with."""
        done = self._queue.all_tasks_done
        with done:
            return done.wait_for(lambda: not self._queue.unfinished_tasks, timeout)

    def close(self, drain: float = 1.0) -> None:
        """Take nothing new, give what waits `drain` seconds, drop the rest."""
        with self._lock:
            self._closed = True
        if self._thread is None:
            return
        self.flush(drain)
        self.stopped.set()
        self._thread.join(timeout=1)
        with self._lock:
            while True:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
                self._queue.task_done()
                self.dropped += 1

    def _run(self) -> None:
        while not self.stopped.is_set():
            try:
                job = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                job()
            except Exception as error:  # the thread must survive a bad job
                log.warning("Kluzo shadow check failed: %s", type(error).__name__)
            finally:
                self._queue.task_done()
