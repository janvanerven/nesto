"""Where the app's credentials are kept. The default is one file: mode 0600, written atomically.

An app may bring its own store: any object with `load() -> dict | None` and `save(dict) -> None`.
The dict has the keys `issuer`, `client_id`, `client_secret` and `kluzo_url`, and for an app
whose sign-in client is public also `secret_for` (`"kluzo"`): keep every key you are given. Before the app is
enrolled, when it asks to enrol by itself, the dict holds `request_secret` instead: keep it, seal
it like the client secret, and give it back from `load`. A store that loses it only makes the app
ask again, with another fingerprint.

A store may also have `load_directory() -> dict | None` and `save_directory(dict) -> None`, to keep
the last directory over a restart, and `load_preferences()` / `save_preferences(dict)` for the
last preferences. Without them these are kept in memory only. The dicts are opaque and hold no
secret and no token; the first holds what people may do, the second what they chose.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol

FILENAME = "kluzo.json"
DIRECTORY_FILENAME = "kluzo-directory.json"
PREFERENCES_FILENAME = "kluzo-preferences.json"
REQUEST_KEY = "request_secret"


@dataclass(frozen=True)
class Credentials:
    issuer: str
    client_id: str
    client_secret: str = field(repr=False)
    kluzo_url: str = ""
    secret_for: str = "sign_in"  # or "kluzo": good towards Kluzo only, never for sign-in

    def as_dict(self) -> dict:
        """As it is stored. `secret_for` only where it is not the usual."""
        data = asdict(self)
        if self.secret_for == "sign_in":
            del data["secret_for"]
        return data


class Store(Protocol):
    def load(self) -> dict | None: ...

    def save(self, data: dict) -> None: ...


def parse(data: object) -> Credentials | None:
    if not isinstance(data, dict):
        return None
    values = [data.get(k) for k in ("issuer", "client_id", "client_secret")]
    if not all(isinstance(v, str) and v for v in values):
        return None
    url = data.get("kluzo_url")
    # A Kluzo from before says nothing. Anything it does not know here is not for sign-in.
    kind = "sign_in" if data.get("secret_for") in (None, "sign_in") else "kluzo"
    return Credentials(*values, kluzo_url=url if isinstance(url, str) else "", secret_for=kind)


def load(data_dir: Path) -> Credentials | None:
    """None when there is no file, or one with a request only. Raises ValueError or OSError
    when it cannot be used."""
    data = _read(data_dir)
    return None if data is None else parse(data)


def _read(data_dir: Path) -> dict | None:
    """The file as it is, once it is known to hold credentials or a request."""
    path = data_dir / FILENAME
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    asking = isinstance(data, dict) and set(data) == {REQUEST_KEY} and isinstance(data[REQUEST_KEY], str)
    if not asking and parse(data) is None:
        # Never chain the parse error: it can quote the file, which holds the secret.
        raise ValueError(f"{path} is not a valid Kluzo credentials file")
    return data


def ensure_writable(data_dir: Path) -> None:
    """Called before collecting: Kluzo hands the secret out once only."""
    data_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=data_dir):
        pass


def save(data_dir: Path, credentials: Credentials) -> None:
    _write(data_dir, FILENAME, credentials.as_dict())


def _write(data_dir: Path, name: str, data: dict) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=data_dir, prefix=".kluzo-", suffix=".tmp")  # 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            json.dump(data, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, data_dir / name)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class FileStore:
    """`<data_dir>/kluzo.json`."""

    def __init__(self, data_dir: str | os.PathLike):
        self.data_dir = Path(data_dir)

    def load(self) -> dict | None:
        data = _read(self.data_dir)
        if data is None or REQUEST_KEY in data and parse(data) is None:
            return data
        return parse(data).as_dict()

    def save(self, data: dict) -> None:
        if parse(data) is None:
            _write(self.data_dir, FILENAME, data)
        else:
            save(self.data_dir, parse(data))

    def ensure_writable(self) -> None:
        ensure_writable(self.data_dir)

    def load_directory(self) -> dict | None:
        return self._load_kept(DIRECTORY_FILENAME)

    def save_directory(self, data: dict) -> None:
        _write(self.data_dir, DIRECTORY_FILENAME, data)

    def load_preferences(self) -> dict | None:
        return self._load_kept(PREFERENCES_FILENAME)

    def save_preferences(self, data: dict) -> None:
        _write(self.data_dir, PREFERENCES_FILENAME, data)

    def _load_kept(self, name: str) -> dict | None:
        try:
            data = json.loads((self.data_dir / name).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        return data if isinstance(data, dict) else None
