import pytest

from verifiable_mas.core.canonical import CanonicalJsonError, canonical_json
from verifiable_mas.core.commitment import CommitmentError, commit_bytes, verify_opening


@pytest.mark.parametrize(
    "raw",
    [
        b'{"a":1.0}',
        b'{"a":-0.0}',
        b"NaN",
        b"Infinity",
        b'{"a":1,"\\u0061":2}',
        b"-9223372036854775808",
        b"9223372036854775808",
        b"[" * 65 + b"1" + b"]" * 65,
        b'"\xff"',
        b" " * (8 * 1024 * 1024) + b"1",
    ],
)
def test_invalid_json(raw: bytes) -> None:
    with pytest.raises(CanonicalJsonError):
        _ = canonical_json(raw)


def test_boundary_values() -> None:
    raw = ' { "한글": -9223372036854775807, "a": 9223372036854775807 } '.encode()
    assert canonical_json(raw) == '{"a":9223372036854775807,"한글":-9223372036854775807}'.encode()
    deep = b"[" * 64 + b"1" + b"]" * 64
    assert canonical_json(deep) == deep


def test_openings_bind_exact_bytes() -> None:
    value = commit_bytes(b"one")
    assert len(value.opening) == 32
    assert value.opening != commit_bytes(b"one").opening
    assert not verify_opening(value.commitment, b"two", value.opening)
    with pytest.raises(CommitmentError):
        _ = commit_bytes(b"one", opening=b"")
