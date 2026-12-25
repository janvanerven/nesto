"""Checks kajo.yaml against what it describes, so a broken manifest never reaches a release.

It parses; it names every ``${VAR}`` the Compose file reads; its icon and its Compose file exist;
and each variable is of a kind Kajo knows. Run from anywhere: ``python backend/scripts/check_manifest.py``.
"""
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KINDS = {"random": {"kind", "bytes", "encrypts"}, "given": {"kind", "from"}, "input": {"kind", "ask", "default", "optional", "secret", "encrypts"}}
GIVEN = {"address", "proxy", "machine", "stack"}
ICONS = {".svg", ".png", ".jpg", ".jpeg", ".webp"}


def problems(root: Path = ROOT) -> list[str]:
    found: list[str] = []
    try:
        manifest = yaml.safe_load((root / "kajo.yaml").read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        return [f"kajo.yaml cannot be read: {type(exc).__name__}"]
    if not isinstance(manifest, dict) or manifest.get("manifest") != 1 or not isinstance(manifest.get("name"), str):
        return ["kajo.yaml needs `manifest: 1` and a `name`"]

    compose = root / str(manifest.get("compose") or "docker-compose.yml")
    if not compose.is_file():
        return [f"the Compose file {compose.name} is not there"]
    text = compose.read_text(encoding="utf-8")
    try:
        yaml.safe_load(text)
    except yaml.YAMLError:
        found.append(f"{compose.name} is not YAML")
    # Comments can hold an example; only what Compose itself reads counts.
    read = "\n".join(line.split(" #", 1)[0] for line in text.splitlines() if not line.lstrip().startswith("#"))
    used = set(re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)", read)) | set(re.findall(r"(?<!\$)\$([A-Za-z_][A-Za-z0-9_]*)", read))

    environment = manifest.get("environment") or {}
    if not isinstance(environment, dict):
        return ["`environment` in kajo.yaml is not a list of variables"]
    for name in sorted(used - set(environment)):
        found.append(f"{compose.name} reads ${{{name}}}, and kajo.yaml does not name it")
    for name, about in environment.items():
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", str(name)) or re.match(r"COMPOSE_|DOCKER_|PATH$|HOME$", str(name)):
            found.append(f"{name} is not a name a variable can have")
        kind = about.get("kind") if isinstance(about, dict) else None
        if kind not in KINDS:
            found.append(f"{name} has no kind Kajo knows")
            continue
        for extra in sorted(set(about) - KINDS[kind]):
            found.append(f"{name}: `{extra}` does not go with kind {kind}")
        if kind == "given" and about.get("from") not in GIVEN:
            found.append(f"{name}: `from` must be one of {', '.join(sorted(GIVEN))}")
        if kind == "input" and not about.get("ask"):
            found.append(f"{name}: an input needs its question in `ask`")
        if kind == "input" and about.get("secret") and "default" in about:
            found.append(f"{name}: a secret has no default")
        if name not in used:
            found.append(f"kajo.yaml names {name}, and {compose.name} never reads it")

    icon = manifest.get("icon")
    if icon:
        path = root / str(icon)
        if not path.is_file():
            found.append(f"the icon {icon} is not there")
        elif path.suffix.lower() not in ICONS or path.stat().st_size > 200 * 1024:
            found.append(f"the icon {icon} must be an SVG or a picture of at most 200 kB")
    return found


if __name__ == "__main__":
    wrong = problems()
    for line in wrong:
        print(line, file=sys.stderr)
    if wrong:
        sys.exit(1)
    print("kajo.yaml fits docker-compose.yml.")
