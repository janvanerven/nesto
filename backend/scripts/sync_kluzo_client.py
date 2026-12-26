"""Copy Kluzo's client library into Nesto, unchanged.

    python -B scripts/sync_kluzo_client.py <path to a kluzo checkout>

The copy in ``app/vendor/kluzo_client/`` is never edited by hand:
``tests/test_kluzo.py`` compares it with the checksums in ``VERSION.json``.
"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "app" / "vendor" / "kluzo_client"


def _source(checkout: Path) -> Path:
    for candidate in (checkout / "client" / "kluzo_client", checkout / "client" / "src" / "kluzo_client"):
        if (candidate / "__init__.py").is_file():
            return candidate
    raise SystemExit(f"No kluzo_client under {checkout / 'client'}.")


def _git(checkout: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(checkout), *args], check=True, capture_output=True, text=True,
    ).stdout.strip()


def main(checkout: Path) -> None:
    source = _source(checkout)
    commit = _git(checkout, "rev-parse", "HEAD")
    # Said in VERSION.json: a commit alone would name other files than these.
    dirty = bool(_git(checkout, "status", "--porcelain", "--", str(source.relative_to(checkout))))
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)
    files = {}
    for path in sorted(source.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        name = path.relative_to(source).as_posix()
        (TARGET / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, TARGET / name)
        files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    version = {"commit": commit, "uncommitted_changes": dirty, "files": files}
    (TARGET / "VERSION.json").write_text(json.dumps(version, indent=2) + "\n", encoding="utf-8")
    print(f"Copied {len(files)} files from {commit[:12]}{' with uncommitted changes' if dirty else ''}.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]).resolve())
