"""Values and exceptions the library hands to apps. No secret appears in any repr."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class State(StrEnum):
    NOT_ENROLLED = "not_enrolled"
    PENDING = "pending"  # a manifest posted with an enrolment token waits
    # Asked to enrol by itself: waiting until a person has compared `Kluzo.fingerprint`.
    REQUESTED = "requested"
    REJECTED = "rejected"
    READY = "ready"
    MANIFEST_PENDING = "manifest_pending"
    # Kluzo would not take the manifest posted at enrolment. `rejected` is an administrator's no.
    REFUSED = "refused"
    # Kluzo answered, and would not listen to this app.
    APP_DISABLED = "app_disabled"
    INVALID_CLIENT = "invalid_client"


# Reasons that say Kluzo gave no decision, as against deciding no.
NO_ANSWER = ("kluzo_unavailable", "kluzo_error", "app_disabled", "invalid_client", "error")


@dataclass(frozen=True)
class Decision:
    allow: bool
    reason: str
    subject: str | None = None
    actor: str | None = None
    decision_id: str | None = None
    cached: bool = False

    def __bool__(self) -> bool:
        # Without this a denied Decision would be truthy in `if kluzo.check(...)`.
        return self.allow is True


@dataclass(frozen=True)
class OIDC:
    """What the app needs for its own login."""

    issuer: str
    client_id: str
    client_secret: str | None = field(repr=False)  # None: a public client, sign in without one


@dataclass(frozen=True)
class Device:
    id: str
    secret: str = field(repr=False)


@dataclass(frozen=True)
class Mismatch:
    """Shadow mode: the old logic and Kluzo disagreed."""

    permission: str
    resource: str
    legacy: bool
    kluzo: bool
    reason: str
    decision_id: str | None
    subject: str | None = None
    actor: str | None = None
    # What the caller passed to `guard(context=...)`, for the app's own log. Never sent to Kluzo.
    context: dict | None = field(default=None, hash=False)

    @property
    def could_not_ask(self) -> bool:
        """Kluzo gave no decision: not a difference of opinion."""
        return self.reason in NO_ANSWER


@dataclass(frozen=True)
class Directory:
    """The apps there are for someone: where each is, and what they hold there.

    Addresses to link to and call, never a permission to act on: ask `check` for that."""

    apps: list[dict]  # [{"app", "name", "addresses", "permissions"}]
    principal: str | None = None
    kept: bool = False  # Kluzo gave no answer: this is what it said at `seen_at`
    seen_at: float = 0.0  # seconds since 1970

    def address(self, app: str, purpose: str = "server") -> str | None:
        """`purpose`: "browser", "server" or "mcp". None when the app or address is unknown."""
        for entry in self.apps:
            if entry["app"] == app:
                return entry["addresses"].get(purpose)
        return None


# What Kluzo keeps a person's choice of (docs/api.md has the values).
PREFERENCE_KEYS = ("language", "time_zone", "date_format", "number_format", "first_day_of_week",
                   "colour_mode", "density")


@dataclass(frozen=True)
class Preferences:
    """What a person chose about how apps behave for them. Unset is None: not chosen, so use
    your own default. If your app has its own setting for the same thing, that one wins."""

    values: dict[str, str] = field(default_factory=dict)
    own: frozenset[str] = frozenset()  # for an agent: chosen for it, not inherited
    subject: str | None = None
    kept: bool = False  # Kluzo gave no answer: this is what it said at `seen_at`
    known: bool = True  # False: there is no answer and none kept, or Kluzo refused
    seen_at: float = 0.0  # seconds since 1970

    def get(self, key: str, default: str | None = None) -> str | None:
        return self.values.get(key, default)

    @property
    def language(self) -> str | None:
        return self.values.get("language")

    @property
    def time_zone(self) -> str | None:
        return self.values.get("time_zone")

    @property
    def date_format(self) -> str | None:
        return self.values.get("date_format")

    @property
    def number_format(self) -> str | None:
        return self.values.get("number_format")

    @property
    def first_day_of_week(self) -> str | None:
        return self.values.get("first_day_of_week")

    @property
    def colour_mode(self) -> str | None:
        return self.values.get("colour_mode")

    @property
    def density(self) -> str | None:
        return self.values.get("density")


class KluzoError(Exception):
    """A management call failed. `code` is Kluzo's stable error code."""

    def __init__(self, detail: str, *, code: str = "kluzo_error", status: int | None = None):
        super().__init__(f"{code}: {detail}" + (f" (HTTP {status})" if status else ""))
        self.detail = detail
        self.code = code
        self.status = status


class KluzoUnavailable(KluzoError):
    """Kluzo could not be reached, or answered with a server error."""


class NotEnrolled(KluzoError):
    """The app has no credentials yet."""


class Denied(Exception):
    """Raised by `require`."""

    def __init__(self, decision: Decision, permission: str, resource: str):
        super().__init__(f"denied: {permission} on {resource} ({decision.reason})")
        self.decision = decision
        self.reason = decision.reason
        self.permission = permission
        self.resource = resource


class FreshLoginRequired(Denied):
    """The person must sign in again; redirect them to the login."""
