"""Writes the value of the image's `io.kajo.app` label: the files Kajo needs to add and update this
app, so that it never has to read the repository. The format: Kajo's README, "What the image carries".

Standard library only. In the build: ``python backend/scripts/kajo_label.py >> "$GITHUB_OUTPUT"``.
"""
import base64
import gzip
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV_EXAMPLE = re.compile(r"(?i)^(\.?env[._-]?(example|sample|template|dist)|(example|sample)[._-]?env)$")
LIMIT = 100_000  # Kajo takes 200 000, and one argument of a command line holds 131 072


def label(root: Path = ROOT) -> str:
    manifest = (root / "kajo.yaml").read_text(encoding="utf-8")

    def named(key: str) -> str | None:
        found = re.search(rf"^{key}:[ \t]*([A-Za-z0-9._/-]+)[ \t]*(#.*)?$", manifest, re.MULTILINE)
        return found.group(1) if found else None

    compose = named("compose") or "docker-compose.yml"
    folder = (root / compose).parent
    paths = ["kajo.yaml", compose, *([named("icon")] if named("icon") else []),
             *sorted((folder / p.name).relative_to(root).as_posix()
                     for p in folder.iterdir() if p.is_file() and ENV_EXAMPLE.match(p.name))]
    files = {}
    for path in paths:
        data = (root / path).read_bytes()
        if not path.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            data = data.replace(b"\r\n", b"\n")
        files[path] = base64.b64encode(data).decode()
    document = json.dumps({"v": 1, "compose": compose, "files": files}, sort_keys=True).encode()
    value = base64.b64encode(gzip.compress(document, mtime=0)).decode()
    if len(value) > LIMIT:
        sys.exit(f"The io.kajo.app label is {len(value)} characters; at most {LIMIT}. Is the icon large?")
    return value


if __name__ == "__main__":
    print(f"label={label()}")
