"""Screen a UTF-8 evidence directory and create or verify its SHA-256 manifest."""

import argparse
import base64
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import cast

type Json = dict[str, Json] | list[Json] | str | int | float | bool | None

SENSITIVE = {
    "local home path": re.compile(r"/(?:Users|home)/"),
    "API key": re.compile(r"\b(?:sk-[\w-]+|AIza[\w-]{8,})"),
    "credential field": re.compile(
        r"""(?:api[_-]?keys?|access[_-]?tokens?|refresh[_-]?tokens?|client[_-]?secrets?)["']?"""
        + r"""\s*[:=]\s*["']?[\w./+=-]{8,}""",
        re.IGNORECASE,
    ),
    "RPC key URL": re.compile(
        r"""(?:https?|wss?)://(?:[\w-]+\.)*(?:"""
        + r"""(?:alchemy\.com|alchemyapi\.io)/v2/|infura\.io/(?:ws/)?v3/"""
        + r"""|(?:quiknode\.pro|quicknode\.(?:com|pro)|tenderly\.co)/"""
        + r"""|ankr\.com/(?:[\w-]+/|(?=[\w-]{20,})))"""
        + r"""[^\s"'/?#]+""",
        re.IGNORECASE,
    ),
    "RPC query credential": re.compile(
        r"""(?:https?|wss?)://[^\s"'?#]+\?[^\s"'#]*?(?<![\w.-])"""
        + r"""(?:(?:x-)?api[_-]?key|key|token|access[_-]?token|auth(?:orization)?|"""
        + r"""project[_-]?(?:id|secret)|secret|password|auth[_-]?token)=[^\s"'&#]+""",
        re.IGNORECASE,
    ),
    "wallet recovery phrase": re.compile(
        r"""\b(?:mnemonic(?:[_-]?phrase)?|seed[_-]?phrase)["']?\s*[:=]""",
        re.IGNORECASE,
    ),
    "bearer credential": re.compile(r"\bBearer[ \t]+[\w.+/=-]+", re.IGNORECASE),
    "private key material": re.compile(r"-----BEGIN [\w ]*PRIVATE KEY-----"),
    "private key field": re.compile(
        r"""(?:private[_-]?keys?|signing[_-]?keys?|secret[_-]?keys?|seed)(?:[_-]?hex)?["']?"""
        + r"""\s*[:=]\s*["']?(?:0x)?[\da-f]{64}\b""",
        re.IGNORECASE,
    ),
}


def screen_text(value: str, label: str) -> None:
    for kind, pattern in SENSITIVE.items():
        if pattern.search(value):
            raise ValueError(f"{label} contains {kind}")


def screen_json(value: Json, label: str, field: str = "") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            screen_text(key, label)
            screen_json(item, label, key)
    elif isinstance(value, list):
        for item in value:
            screen_json(item, label, field)
    elif isinstance(value, str):
        screen_text(f"{field}={value}", label)
        if field.endswith("_base64"):
            decoded = base64.b64decode(value, validate=True)
            screen_text(decoded.decode("utf-8", errors="replace"), label)


def inventory(directory: Path) -> dict[str, str]:
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError("Expected an evidence directory")
    hashes: dict[str, str] = {}
    for path in sorted(directory.rglob("*")):
        name = path.relative_to(directory).as_posix()
        screen_text(name, "artifact name")
        if path.is_symlink():
            raise ValueError(f"Symbolic link in evidence directory: {name}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f"Expected a regular file: {name}")
        if name == "manifest.json":
            continue
        if path.name == ".env" or path.name.startswith(".env.") or ".secret" in path.name:
            raise ValueError(f"Private configuration file in evidence directory: {name}")
        data = path.read_bytes()
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError(f"Cannot screen non-UTF-8 artifact: {name}") from None
        screen_text(content, name)
        if path.suffix.lower() == ".json":
            try:
                screen_json(cast(Json, json.loads(content)), name)
            except json.JSONDecodeError:
                raise ValueError(f"Invalid JSON in {name}") from None
        hashes[name] = hashlib.sha256(data).hexdigest()
    if not hashes:
        raise ValueError("Empty evidence directory")
    return hashes


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate path in manifest")
        result[key] = value
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument("directory", type=Path)
    _ = parser.add_argument("--check", action="store_true", help="verify the existing manifest")
    args = parser.parse_args()
    directory = cast(Path, args.directory)
    manifest = directory / "manifest.json"
    hashes = inventory(directory)
    if cast(bool, args.check):
        expected = cast(object, json.loads(manifest.read_bytes(), object_pairs_hook=unique_object))
        if hashes != expected:
            raise ValueError("SHA-256 manifest mismatch: changed, missing or unlisted file")
        print(f"SHA-256 verified for {len(hashes)} files")
    else:
        with tempfile.TemporaryDirectory(dir=directory) as staging:
            tmp = Path(staging) / manifest.name
            _ = tmp.write_text(json.dumps(hashes, indent=2) + "\n", encoding="utf-8")
            _ = tmp.replace(manifest)
        print(f"Wrote manifest.json for {len(hashes)} screened files")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
