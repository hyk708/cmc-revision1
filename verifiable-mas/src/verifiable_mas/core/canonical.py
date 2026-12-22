import json
from typing import Final, Never, cast

from pydantic import BaseModel, JsonValue

MAX_JSON_BYTES: Final = 8 * 1024 * 1024
MAX_INTEGER: Final = 2**63 - 1


class CanonicalJsonError(ValueError):
    pass


def _object(pairs: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise CanonicalJsonError("duplicate_json_key")
    return result


def _reject_number(token: str) -> Never:
    raise CanonicalJsonError(f"non_integer_number:{token[:24]}")


def _check(value: JsonValue, depth: int) -> None:
    if depth > 64:
        raise CanonicalJsonError("json_depth_limit")
    if isinstance(value, int) and abs(value) > MAX_INTEGER:
        raise CanonicalJsonError("integer_out_of_range")
    if isinstance(value, list):
        for item in value:
            _check(item, depth + 1)
    elif isinstance(value, dict):
        for item in value.values():
            _check(item, depth + 1)


def canonical_json(raw: bytes, *, max_bytes: int = MAX_JSON_BYTES) -> bytes:
    if len(raw) > max_bytes:
        raise CanonicalJsonError("json_size_limit")
    try:
        value = cast(
            JsonValue,
            json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_object,
                parse_float=_reject_number,
                parse_constant=_reject_number,
            ),
        )
        _check(value, 0)
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    except CanonicalJsonError:
        raise
    except (ValueError, RecursionError) as exc:
        raise CanonicalJsonError("invalid_canonical_json") from exc


def canonical_bytes(model: BaseModel) -> bytes:
    return canonical_json(model.model_dump_json(warnings="error").encode())
