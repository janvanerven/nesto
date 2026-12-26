"""FakeKluzo for apps' own tests: a real `Kluzo` talking to an in-memory server.

It is a sketch of the rules, not the real decision: instances need not be registered.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import tempfile
import time
from urllib.parse import unquote

import httpx

from .client import Kluzo
from .models import PREFERENCE_KEYS, State
from .store import Credentials


class _Memory:
    def __init__(self):
        self.data = None

    def load(self):
        return self.data

    def save(self, data):
        self.data = dict(data)

FRESH_LOGIN_SECONDS = 600
# The values of the preferences with a short list, as Kluzo has them.
PREFERENCE_CHOICES = {
    "date_format": ("dmy", "mdy", "ymd"),
    "number_format": ("comma_point", "point_comma", "space_comma", "apostrophe_point"),
    "first_day_of_week": ("monday", "sunday", "saturday"),
    "colour_mode": ("light", "dark", "system"),
    "density": ("comfortable", "compact"),
}


class FakeKluzo(Kluzo):
    """Set `grants` with `grant()`; set `down = True` to act out an outage, `disabled = True`
    for an app switched off in Kluzo, `invalid_client = True` for a wrong client secret.

    Allows are not cached here; `no_grant` denies are, as in the real client.

    With `public_client=True` the app's sign-in client is public (a browser app): the secret is
    Kluzo's own, `secret_for` is `kluzo` and `oidc.client_secret` is None.

    It is enrolled from the start. With `enrolled=False` it is not: `start()` asks to enrol,
    `fingerprint` and `state` are as in the app, and `approve()` or `reject()` play the
    administrator. All of it happens at once, without a background thread."""

    def __init__(self, app: str = "app", *, mode="enforce", on_mismatch=None, shadow_sync=True,
                 deny_cache_seconds: float = 5, enrolled: bool = True, manifest: dict | None = None,
                 public_client: bool = False):
        self.app = app
        self._secret_for = "kluzo" if public_client else "sign_in"
        self.profiles = {p["name"]: p for p in (manifest or {}).get("profiles") or ()}
        self.item_profiles = {(type_name, p["name"]): p
                              for type_name, body in ((manifest or {}).get("resource_types") or {}).items()
                              for p in body.get("profiles") or ()}
        self._owned: dict[str, str] = {}  # resource -> owner, as registered with `put_instance`
        self.down = False
        self.disabled = False
        self.invalid_client = False
        self.destructive: set[str] = set()  # these need a fresh login
        self._grants: dict[str, tuple[str, str, str]] = {}
        self._owners: dict[str, str] = {}  # agent or device -> owner
        self._members: dict[str, set[str]] = {}
        self._managed: dict[str, str] = {}  # group made by the app -> display name
        self._asked: dict | None = None  # the request to enrol, as the fake Kluzo holds it
        self.may_read_directory = False  # holds `kluzo:directory read`
        self._apps: dict[str, dict] = {}
        self._chosen: dict[str, dict[str, str]] = {}
        self._tokens: dict[str, tuple[str, str | None, float | None]] = {}
        self._devices: dict[str, str] = {}
        self._ids = itertools.count(1)
        super().__init__(
            "https://kluzo.fake", data_dir=None if not enrolled else tempfile.gettempdir(), mode=mode,
            store=None if enrolled else _Memory(),
            manifest=None if enrolled else manifest or {"app": app, "name": app.title()},
            cache_seconds=0, deny_cache_seconds=deny_cache_seconds, on_mismatch=on_mismatch, shadow_sync=shadow_sync,
            transport=httpx.MockTransport(self._handle),
        )
        if enrolled:
            self._credentials = Credentials("https://issuer.fake/", "fake", "fake-secret",
                                            secret_for=self._secret_for)
        # Keep them in memory, never in a shared folder.
        self._directories.store = self._preferences.store = None

    # -- setting up -------------------------------------------------------------

    def approve(self) -> None:
        """As the administrator: approve the waiting request, which the app then collects."""
        self._decide_request("approved")

    def reject(self, reason: str = "") -> None:
        self._decide_request("rejected", reason)

    def _decide_request(self, status: str, reason: str = "") -> None:
        if not self._asked or self._asked["status"] != "pending":
            raise RuntimeError("no request waits: call start() first")
        self._asked |= {"status": status, "reason": reason}
        self.start()

    def add_token(self, token: str, subject: str, actor: str | None = None,
                  auth_time: float | None = None) -> str:
        self._tokens[token] = (subject, actor, auth_time)
        self._cache.invalidate()  # as a higher epoch would
        return token

    def add_owned(self, principal: str, owner: str) -> None:
        self._owners[principal] = owner
        self._cache.invalidate()

    def add_member(self, group: str, member: str) -> None:
        self._members.setdefault(group, set()).add(member)
        self._cache.invalidate()

    def choose(self, principal: str, **values: str | None) -> None:
        """As the person in Kluzo: set (None unsets) a person's preferences, or an agent's own.
        `values` are not checked. The app reads them once the principal may open it:
        `grant(principal, "open", "kluzo:app/<app>")`."""
        chosen = self._chosen.setdefault(principal, {})
        for key, value in values.items():
            if value is None:
                chosen.pop(key, None)
            else:
                chosen[key] = value
        self._cache.invalidate()

    def apply_profile(self, principal: str, name: str) -> None:
        """As the administrator: give `principal` one of the profiles of `manifest=`, opening the
        app included. `own` covers the instances registered with `principal` as owner so far (and
        the fake gives an owner nothing else). What Kluzo refuses in a manifest is not checked."""
        self.grant(principal, "open", f"kluzo:app/{self.app}")
        for entry in self.profiles[name]["grants"]:
            prefix = f"{self.app}:{entry['type']}/"
            if entry["instances"] == "all":
                resources = [prefix + "*"]
            else:
                resources = [r for r, owner in self._owned.items()
                             if owner == principal and r.startswith(prefix)]
            for resource in resources:
                self.grant(principal, entry["permission"], resource)

    def apply_item_profile(self, principal: str, type_name: str, name: str, instance: str) -> None:
        """As the administrator: give `principal` the profile `name` that `manifest=` declares for
        one item of `type_name`, on `instance` (or `*`). Only those grants: to open the app is a
        grant of its own. What Kluzo refuses, in the manifest or here, is not checked."""
        for permission in self.item_profiles[type_name, name]["permissions"]:
            self.grant(principal, permission, f"{self.app}:{type_name}/{instance}")

    def add_app(self, slug: str, *, name: str | None = None, addresses: dict | None = None) -> None:
        self._apps[slug] = {"name": name or slug.title(), "addresses": dict(addresses or {})}

    # -- the in-memory server ---------------------------------------------------

    def _holds(self, principal: str, permission: str, resource: str) -> bool:
        names = {principal} | {g for g, m in self._members.items() if principal in m}
        wild = resource.rsplit("/", 1)[0] + "/*"
        return any(p in names and perm == permission and res in (resource, wild)
                   for p, perm, res in self._grants.values())

    def _decide(self, who: dict, permission: str, resource: str) -> dict:
        def answer(allow, reason, subject=None, actor=None):
            return {"allow": allow, "reason": reason, "subject": subject, "actor": actor,
                    "decision_id": f"d_{next(self._ids)}", "epoch": 1}

        actor, auth_time = None, who.get("auth_time")
        if "token" in who:
            if who["token"] not in self._tokens:
                return answer(False, "invalid_token")
            subject, actor, auth_time = self._tokens[who["token"]]
            if "actor_token" in who:
                if who["actor_token"] not in self._tokens:
                    return answer(False, "invalid_token")
                actor = self._tokens[who["actor_token"]][0]
        elif "device" in who:
            actor = who["device"]["id"]
            if self._devices.get(actor) != who["device"]["secret"]:
                return answer(False, "unknown_principal")
            subject = self._owners[actor]
        else:
            subject = who["subject"]
            if not isinstance(subject, str):
                subject = f"user:{subject['external_id']}"

        def result(allow, reason):
            return answer(allow, reason, subject, actor)

        if actor and actor.startswith("agent:") and self._owners.get(actor) != subject:
            return result(False, "actor_not_owned")
        if actor and not self._holds(actor, permission, resource):
            return result(False, "actor_no_grant")
        owner = self._owners.get(subject)
        if not self._holds(subject, permission, resource):
            return result(False, "no_grant")
        if owner and not self._holds(owner, permission, resource):
            return result(False, "owner_no_grant")
        if (permission in self.destructive and subject.startswith("user:")
                and (auth_time is None or time.time() - auth_time > FRESH_LOGIN_SECONDS)):
            return result(False, "fresh_login_required")
        return result(True, "granted")

    def _directory(self, principal: str, actor: str | None) -> dict:
        """Narrowed by the owner and the actor, as the check is."""
        parties = [principal] + ([actor] if actor else [])
        parties += [self._owners[p] for p in parties if p in self._owners]
        if actor and actor.startswith("agent:") and self._owners.get(actor) != principal:
            parties = []
        resources: dict[str, set[str]] = {}
        for _, permission, resource in self._grants.values():
            if parties and all(self._holds(p, permission, resource) for p in parties):
                resources.setdefault(resource, set()).add(permission)
        held: dict[str, list[dict]] = {}
        for resource, permissions in resources.items():
            slug = resource.split(":")[0]
            if resource.startswith("kluzo:app/"):
                slug = resource.removeprefix("kluzo:app/")
            elif slug == "kluzo":
                continue
            for one in (list(self._apps) if slug == "*" else [slug]):
                held.setdefault(one, []).append({"resource": resource, "permissions": sorted(permissions)})
        apps = []
        for slug, entries in sorted(held.items()):
            known = self._apps.get(slug, {"name": slug.title(), "addresses": {}})
            apps.append({"app": slug, "name": known["name"], "addresses": known["addresses"],
                         "permissions": entries})
        return {"principal": principal, "epoch": 1, "apps": apps}

    def _may_open(self, principal: str) -> bool:
        parties = [principal] + ([self._owners[principal]] if principal in self._owners else [])
        return all(self._holds(p, "open", f"kluzo:app/{self.app}") for p in parties)

    def _preferences_of(self, principal: str) -> dict:
        own = self._chosen.get(principal, {})
        inherited = self._chosen.get(self._owners.get(principal), {}) if principal.startswith("agent:") else {}
        values = {**inherited, **own}
        return {"subject": principal, "epoch": 1,
                "preferences": {k: values[k] for k in PREFERENCE_KEYS if k in values},
                "own": [k for k in PREFERENCE_KEYS if k in own]}

    def _enrolment(self, request: httpx.Request, path: str) -> httpx.Response:
        """The three routes of enrolment by request."""
        bearer = request.headers.get("Authorization", "").removeprefix("Bearer ")

        def hashed(value):
            return hashlib.sha256(value.encode()).hexdigest()

        if request.method == "POST" and path == "/v1/enrol/requests":
            hashes = (request.headers["Kluzo-Secret-Hash"], request.headers["Kluzo-Poll-Hash"])
            if not self._asked or (self._asked["hashes"], self._asked["body"]) != (hashes, request.content):
                self._asked = {"hashes": hashes, "body": request.content, "status": "pending", "reason": ""}
            return httpx.Response(202, json={"status": "pending"})
        asked = self._asked or {"hashes": (None, None), "status": None}
        if request.method == "GET" and hashed(bearer) == asked["hashes"][1] and asked["status"] != "collected":
            return httpx.Response(200, json={"status": asked["status"], "reason": asked["reason"]})
        if path.endswith("/collect") and hashed(bearer) == asked["hashes"][0] and asked["status"] == "approved":
            asked["status"] = "collected"
            return httpx.Response(200, json={"issuer": "https://issuer.fake/", "client_id": "fake",
                                             "client_secret": "fake-secret", "secret_for": self._secret_for,
                                             "kluzo_url": "https://kluzo.fake"})
        return httpx.Response(404, json={"detail": "There is nothing to collect.", "code": "nothing_to_collect"})

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("FakeKluzo is down", request=request)
        method, path = request.method, request.url.path
        if path.startswith("/v1/enrol/requests"):
            return self._enrolment(request, path)
        if path == "/v1/manifest":
            return httpx.Response(200, json={"status": "active"})
        query = dict(request.url.params)
        body = json.loads(request.content) if request.content else {}

        def ok(data=None, status=200):
            if status == 204:
                return httpx.Response(204, headers={"Kluzo-Epoch": "1"})
            return httpx.Response(status, json=data, headers={"Kluzo-Epoch": "1"})

        if self.invalid_client:
            return ok({"detail": "The client id or secret is wrong.", "code": "invalid_client"}, 401)
        if self.disabled:
            return ok({"detail": "This app is not enabled.", "code": "app_disabled"}, 403)

        def missing():
            return ok({"detail": "Not found.", "code": "not_found"}, 404)

        if path == "/v1/preferences":
            if method == "GET":
                principal = query.get("subject") or f"user:{query.get('subject_external_id')}"
            else:
                principal = body["subject"]
                if not isinstance(principal, str):
                    principal = f"user:{principal['external_id']}"
            if not principal.startswith(("user:", "agent:")) or not self._may_open(principal):
                return ok({"detail": "There is no such principal.", "code": "unknown_principal"}, 404)
            if method == "PATCH":
                if not principal.startswith("user:"):
                    return ok({"detail": "An agent's own are set by its owner.", "code": "not_a_user"}, 403)
                for key, value in body["preferences"].items():
                    choices = PREFERENCE_CHOICES.get(key)
                    if key not in PREFERENCE_KEYS or not (
                            value is None or isinstance(value, str) and (choices is None or value in choices)):
                        return ok({"detail": f"`{key}`: not accepted.", "code": "invalid_preference"}, 422)
                self.choose(principal, **body["preferences"])
            return ok(self._preferences_of(principal))
        if path == "/v1/directory":
            own = f"app:{self.app}"
            if "token" in body:
                if body["token"] not in self._tokens:
                    return ok({"detail": "The token cannot be used.", "code": "invalid_token"}, 400)
                subject, actor, _ = self._tokens[body["token"]]
                if "actor_token" in body:
                    actor = self._tokens[body["actor_token"]][0]
                return ok(self._directory(subject, actor))
            external = query.get("principal_external_id")
            principal = f"user:{external}" if external else query.get("principal", own)
            if principal != own and not self.may_read_directory:
                return ok({"detail": "This needs `kluzo:directory read`.", "code": "no_directory"}, 403)
            return ok(self._directory(principal, None))
        if path == "/v1/check":
            return ok(self._decide(body, body["permission"], body["resource"]))
        if path == "/v1/check/batch":
            results = [self._decide(body, c["permission"], c["resource"]) for c in body["checks"]]
            return ok({"results": results, "epoch": 1})
        if path == "/v1/groups":
            items = [{"id": g, "display_name": n, "members": sorted(self._members.get(g, ()))}
                     for g, n in sorted(self._managed.items())]
            return ok({"items": items, "total": len(items)})
        if path.startswith("/v1/groups/"):
            name = unquote(path.removeprefix("/v1/groups/"))
            group, prefix = f"group:{name}", f"{self.app}-"
            if not name.startswith(prefix) or name == prefix:
                return ok({"detail": f"The name starts with `{prefix}`.",
                           "code": "invalid_group_name"}, 400)
            if group not in self._managed and group in self._members:  # made by `add_member`
                return ok({"detail": "Not managed by this app.", "code": "group_not_managed"}, 409)
            if method == "DELETE":
                if self._managed.pop(group, None) is None:
                    return missing()
                self._members.pop(group, None)
                for key, grant in list(self._grants.items()):
                    if grant[0] == group:
                        del self._grants[key]
                return ok(status=204)
            members = {m if isinstance(m, str) else f"user:{m['external_id']}"
                       for m in body["members"]}
            if not all(m.startswith("user:") for m in members):
                return ok({"detail": "Members are users.", "code": "not_a_user"}, 400)
            created = group not in self._managed
            self._managed[group] = body.get("display_name") or self._managed.get(group, name)
            self._members[group] = members
            return ok({"id": group, "members": sorted(members), "created": created})
        if path.startswith("/v1/instances/"):
            type_, instance = unquote(path.removeprefix("/v1/instances/")).split("/")
            resource = f"{self.app}:{type_}/{instance}"
            if method == "DELETE":
                for key, grant in list(self._grants.items()):
                    if grant[2] == resource:
                        del self._grants[key]
                self._owned.pop(resource, None)
                return ok(status=204)
            # The real Kluzo also grants the owner every permission in the manifest;
            # a test states the ones it needs with `grant`.
            owner = body.get("owner") or (
                f"user:{body['owner_external_id']}" if body.get("owner_external_id") else None)
            if owner:
                self._owned[resource] = owner
            return ok({"resource": resource, "owner": body.get("owner")})
        if path == "/v1/grants" and method == "POST":
            principal = body.get("principal") or f"user:{body['principal_external_id']}"
            grant = (principal, body["permission"], body["resource"])
            found = next((k for k, v in self._grants.items() if v == grant), None)
            key = found or f"g_{next(self._ids)}"
            self._grants[key] = grant
            return ok({"id": key, **body}, 200 if found else 201)
        if path == "/v1/grants":
            rows = [{"id": k, "principal": p, "permission": perm, "resource": res}
                    for k, (p, perm, res) in self._grants.items()]
            return ok([r for r in rows if all(r[f] == v for f, v in query.items())])
        if path.startswith("/v1/grants/"):
            return ok(status=204) if self._grants.pop(path.rsplit("/", 1)[1], None) else missing()
        if path == "/v1/devices":
            device = f"device:{body['name']}"
            self._devices[device] = f"fake-device-secret-{next(self._ids)}"
            self._owners[device] = body["owner"]
            return ok({"id": device, "secret": self._devices[device]}, 201)
        if path.startswith("/v1/devices/"):
            device = f"device:{unquote(path.rsplit('/', 1)[1])}"
            return ok(status=204) if self._devices.pop(device, None) else missing()
        if path == "/v1/permissions":
            principal = (self._tokens.get(body.get("token"), ("",))[0]
                         or query.get("principal")
                         or f"user:{query.get('principal_external_id')}")
            found: dict[str, list[str]] = {}
            for _, permission, resource in self._grants.values():
                if (self._holds(principal, permission, resource)
                        and (principal not in self._owners
                             or self._holds(self._owners[principal], permission, resource))):
                    if permission not in found.setdefault(resource, []):
                        found[resource].append(permission)
            rows = [{"resource": r, "permissions": p} for r, p in found.items()]
            return ok({"principal": principal, "epoch": 1, "permissions": rows})
        if path == "/v1/apps":
            principal = query["principal"]
            return ok([{"app": r.split("/")[1], "name": r.split("/")[1], "url": None}
                       for p, perm, r in self._grants.values()
                       if p == principal and perm == "open" and r.startswith("kluzo:app/")])
        return missing()

    def start(self):
        """One round of enrolment, at once; nothing to do when enrolled."""
        if not self._load_credentials():
            self._posted = False
            if not self._round() and self._asked and self._asked["status"] == "approved":
                self._round()
        return self.state

    def wait_until_ready(self, timeout: float | None = None) -> bool:
        return self.start() is State.READY
