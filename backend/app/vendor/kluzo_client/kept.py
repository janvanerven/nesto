"""The last answers Kluzo gave, for when it gives none: in memory, and over a restart when the
store can (`load_<name>` and `save_<name>`). Bounded, and tied to the Kluzo and client that
gave them."""

from __future__ import annotations

import copy
import logging
import threading
from collections.abc import Callable

log = logging.getLogger("kluzo_client")

# How often an unchanged answer is written again, to keep its time roughly right.
REWRITE_SECONDS = 600


class Kept:
    """One kind of answer: `asker -> {..., "seen_at"}`."""

    def __init__(self, store: object, name: str, *, size: int, value: str,
                 valid: Callable[[dict], bool], owner: Callable[[], list[str]],
                 lasting: Callable[[str], bool] = lambda asker: True):
        self.store = store  # None: memory only
        self._name, self._size, self._value = name, size, value
        self._valid, self._owner, self._lasting = valid, owner, lasting
        self._entries: dict[str, dict] | None = None
        self._written: dict[str, float] = {}  # asker -> when it was last saved
        self._lock = threading.Lock()

    def _read(self) -> dict[str, dict]:
        """Under the lock."""
        if self._entries is None:
            self._entries = {}
            load = getattr(self.store, f"load_{self._name}", None)
            try:
                data = load() if load else None
                if data and data.get("owner") == self._owner():
                    self._entries = {
                        k: v for k, v in data["entries"].items()
                        if isinstance(v, dict) and isinstance(v.get("seen_at"), (int, float))
                        and self._valid(v)
                    }
            except Exception as error:  # a damaged copy is only a copy
                log.warning("The kept %s could not be read: %s", self._name, type(error).__name__)
        return self._entries

    def get(self, asker: str) -> dict | None:
        with self._lock:
            return copy.deepcopy(self._read().get(asker))

    def put(self, asker: str, entry: dict | None, *, everything: bool = False) -> None:
        """Remember an answer, or with None forget it (`everything`: forget them all)."""
        with self._lock:
            entries = self._read()
            before = entries.pop(asker, None)
            if everything:
                entries.clear()
            if entry is not None:
                entries[asker] = entry
                while len(entries) > self._size:
                    del entries[next(iter(entries))]
            if not self._lasting(asker) and not everything:
                return
            if entry is None:
                changed = everything or before is not None
            else:
                changed = (before is None or before[self._value] != entry[self._value]
                           or entry["seen_at"] - self._written.get(asker, 0) >= REWRITE_SECONDS)
            save = getattr(self.store, f"save_{self._name}", None)
            if not changed or save is None:
                return
            try:
                save({"owner": self._owner(),
                      "entries": {k: v for k, v in entries.items() if self._lasting(k)}})
                if entry is not None:
                    self._written[asker] = entry["seen_at"]
            except Exception as error:
                log.warning("The %s could not be kept: %s", self._name, type(error).__name__)
